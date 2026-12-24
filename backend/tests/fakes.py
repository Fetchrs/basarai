"""In-memory stand-ins for the Supabase client, for service-layer tests.

Only the query-builder calls the services use are implemented. Behaviour follows
supabase-py 2.x: `maybe_single().execute()` returns None when no row matches,
writes return the affected rows, and a unique violation raises postgrest's
APIError with the constraint name in its message.
"""

import asyncio
import io
import re
import subprocess
import threading
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
from PIL import Image
from postgrest.exceptions import APIError
from storage3.exceptions import StorageException

from app.config import settings
from app.services.providers.base import ProviderError, ProviderResult
from app.services.providers.gemini_omni import Interaction


def _now() -> str:
    return datetime.now(UTC).isoformat()


def ago(**delta) -> str:
    """An ISO timestamp `delta` before now, such as ago(minutes=10)."""
    return (datetime.now(UTC) - timedelta(**delta)).isoformat()


def png(width: int = 64, height: int = 64, color: str = "red") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), color).save(out, format="PNG")
    return out.getvalue()


@lru_cache
def mp4(width: int = 64, height: int = 114, *, sound: bool = False) -> bytes:
    """A real one-second red clip, made by ffmpeg; with `sound`, it has an AAC track."""
    tone = ["-f", "lavfi", "-i", "sine=440:d=1", "-c:a", "aac"] if sound else []
    # Fragmented, because a plain MP4 can't be written to a pipe.
    return subprocess.run(
        [
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=red:s={width}x{height}:d=1", *tone,
            "-c:v", "mpeg4", "-movflags", "frag_keyframe+empty_moov", "-f", "mp4", "pipe:1",
        ],
        check=True,
        capture_output=True,
    ).stdout


class FakeClock:
    """A clock that stands still until something sleeps on it, which takes no real time."""

    def __init__(self):
        self._now = datetime.now(UTC)
        self._deadlines: list[datetime] = []

    def now(self) -> datetime:
        return self._now

    async def sleep(self, seconds: float) -> None:
        wakes_at = self._now + timedelta(seconds=seconds)
        # Like asyncio.timeout, the first deadline to pass cuts the sleep short.
        if self._deadlines and min(self._deadlines) < wakes_at:
            self._now = min(self._deadlines)
            raise TimeoutError
        self._now = wakes_at

    @asynccontextmanager
    async def timeout(self, seconds: float):
        deadline = self._now + timedelta(seconds=seconds)
        self._deadlines.append(deadline)
        try:
            yield
        finally:
            self._deadlines.remove(deadline)


class FakeOmni:
    """Stands in for GeminiOmni: each `create` plays the next script, in order.

    A script is what `get` answers on each poll, the last answer repeating; an
    exception in it is raised. `create_error` makes `create` fail instead, and
    `logo_error` only when it is shown a Logo. As at Google, only the key that
    created an interaction can use it.
    """

    def __init__(
        self,
        *scripts: list[Interaction | ProviderError],
        clip: bytes = b"",
        create_error: ProviderError | None = None,
        logo_error: ProviderError | None = None,
    ):
        self.clip = clip
        self.create_error = create_error
        self.logo_error = logo_error
        self.cancel_error: ProviderError | None = None
        self.requests: list[dict] = []
        self._waiting = list(scripts)
        self._running: dict[str, list[Interaction | ProviderError]] = {}
        self._keys: dict[str, str] = {}
        # Called with the interaction id on every poll, so a test can look in between.
        self.on_get = lambda _interaction_id: None
        # Awaited while `create` runs, so a test can make it slow or act meanwhile.
        self.on_create = AsyncMock()
        # Called with the interaction id on every download, and may raise to fail it.
        self.on_download = lambda _interaction_id: None
        # Called with the interaction id on every cancel, failed ones included.
        self.on_cancel = lambda _interaction_id: None
        self.cancel_requests: list[str] = []

    async def create(self, **request) -> str:
        self.requests.append(request)
        await self.on_create()
        if self.logo_error is not None and request["logo"] is not None:
            raise self.logo_error
        if self.create_error is not None:
            raise self.create_error
        interaction_id = f"int_{len(self.requests)}"
        self._running[interaction_id] = list(self._waiting.pop(0))
        self._keys[interaction_id] = request["api_key"]
        return interaction_id

    def _check_key(self, api_key: str, interaction_id: str) -> None:
        if api_key != self._keys[interaction_id]:
            raise ProviderError("INVALID_KEY", "Your provider key was rejected.")

    async def get(self, *, api_key: str, interaction_id: str) -> Interaction:
        self._check_key(api_key, interaction_id)
        self.on_get(interaction_id)
        script = self._running[interaction_id]
        answer = script.pop(0) if len(script) > 1 else script[0]
        if isinstance(answer, ProviderError):
            raise answer
        return answer

    async def cancel(self, *, api_key: str, interaction_id: str) -> None:
        self._check_key(api_key, interaction_id)
        self.cancel_requests.append(interaction_id)
        self.on_cancel(interaction_id)
        if self.cancel_error is not None:
            raise self.cancel_error
        cancelled = ProviderError("PROVIDER_SERVER_ERROR", "The interaction was cancelled.")
        self._running[interaction_id] = [Interaction("failed", cancelled)]

    async def download(self, *, api_key: str, interaction_id: str) -> bytes:
        self._check_key(api_key, interaction_id)
        self.on_download(interaction_id)
        return self.clip


class Restart(BaseException):
    """The process ends here: no `except Exception` gets to clean up."""


def fail_next_call(db: "FakeSupabase", op: str, name: str) -> None:
    """Fail the next such database or storage call, like one on a dropped connection."""

    def refuse(called_op, called_name):
        if (called_op, called_name) == (op, name):
            db.on_call = lambda _op, _name: None
            raise httpx.ReadError("Connection reset by peer")

    db.on_call = refuse


def provider_returning(image: bytes):
    """A Provider call that answers with `image`."""

    async def call(_provider, **_kwargs):
        return ProviderResult(image_bytes=image, request_id="req_123")

    return call


def provider_raising(error: Exception):
    """A Provider call that fails with `error`."""

    async def call(_provider, **_kwargs):
        raise error

    return call


# Columns a real insert fills with their default when the payload leaves them out.
_COLUMN_DEFAULTS = {
    "generations": {
        **dict.fromkeys(
            (
                "provider_request_id",
                "image_path",
                "error_code",
                "error_message",
                "completed_at",
                "length_seconds",
                "start_image_generation_id",
                "cost_estimate_usd",
                "video_path",
                "poster_path",
                "sent_at",
            )
        ),
        "kind": "image",
        "warnings": [],
    },
    "provider_keys": {"last_used_at": None, "no_video_access_at": None},
}


def _earlier(left: str, right: str) -> bool:
    """Compare timestamps the way Postgres would, not as strings."""
    return datetime.fromisoformat(left) < datetime.fromisoformat(right)


def _same_instant(left: str, right: str) -> bool:
    return datetime.fromisoformat(left) == datetime.fromisoformat(right)


# The one `or_` filter the services use: the history keyset after a cursor.
_AFTER_CURSOR = re.compile(
    r"^created_at\.lt\.(?P<created_at>[^,]+),"
    r"and\(created_at\.eq\.(?P=created_at),id\.lt\.(?P<id>[^)]+)\)$"
)


class FakeBackground:
    """Holds background work until a test runs it, so a test can look in between."""

    def __init__(self):
        self.queued: list = []

    def __call__(self, work) -> None:
        self.queued.append(work)

    async def run_all(self) -> None:
        while self.queued:
            await self.queued.pop(0)


def finish_during_delete(db: "FakeSupabase", background: FakeBackground) -> None:
    """Run `background` when a Generation is about to go, itself or with its Brand."""

    def finish(op, name):
        if op == "delete" and name in ("generations", "brands"):
            db.on_call = lambda _op, _name: None
            asyncio.run(background.run_all())

    db.on_call = finish


class FakeStorageError(StorageException):
    def __init__(self, message: str, status: int = 500, code: str = "StorageError"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


class _Bucket:
    def __init__(self, store: "FakeSupabase", name: str):
        self.store = store
        self.files = store.buckets[name]

    def upload(self, path, data, options=None):
        self.store.note_call()
        self.store.on_call("upload", path)
        if self.store.refused_upload and path.endswith(self.store.refused_upload):
            raise self.store.upload_error
        if path in self.files and (options or {}).get("upsert") != "true":
            raise FakeStorageError("The resource already exists", status=409, code="Duplicate")
        self.files[path] = data
        return SimpleNamespace(path=path)

    def download(self, path):
        self.store.note_call()
        self.store.on_call("download", path)
        if path not in self.files:
            raise FakeStorageError("Object not found", status=404, code="NotFound")
        return self.files[path]

    def list(self, path=None, options=None):
        self.store.note_call()
        self.store.on_call("list", path)
        options = {"limit": 100, "offset": 0, "search": "", **(options or {})}
        prefix = f"{path}/{options['search']}"
        names = sorted(
            name.removeprefix(f"{path}/") for name in self.files if name.startswith(prefix)
        )
        start = options["offset"]
        return [{"name": name} for name in names[start : start + options["limit"]]]

    def remove(self, paths):
        self.store.note_call()
        self.store.on_call("remove", paths)
        if self.store.storage_error is not None:
            raise self.store.storage_error
        removed = [p for p in paths if p in self.files]
        for path in removed:
            del self.files[path]
        return [{"name": p} for p in removed]


class _Storage:
    def __init__(self, store: "FakeSupabase"):
        self.store = store

    def from_(self, bucket):
        return _Bucket(self.store, bucket)


class _Query:
    def __init__(self, store: "FakeSupabase", table: str):
        self.store = store
        self.table = table
        self.op = "select"
        self.payload = None
        self.on_conflict = None
        self.filters = []
        self.orders = []
        self.limit_n = None
        self.single_mode = None
        self.counted = False
        self.head = False

    def select(self, _columns="*", count=None, head=False):
        if count not in (None, "exact"):
            raise NotImplementedError(count)
        self.op, self.counted, self.head = "select", count == "exact", head
        return self

    def insert(self, payload):
        self.op, self.payload = "insert", payload
        return self

    def update(self, payload):
        self.op, self.payload = "update", payload
        return self

    def upsert(self, payload, on_conflict=None):
        self.op, self.payload, self.on_conflict = "upsert", payload, on_conflict
        return self

    def delete(self):
        self.op = "delete"
        return self

    def eq(self, key, value):
        self.filters.append(lambda row: row.get(key) == value)
        return self

    def in_(self, key, values):
        allowed = list(values)
        self.filters.append(lambda row: row.get(key) in allowed)
        return self

    def is_(self, key, value):
        if value != "null":
            raise NotImplementedError(value)
        self.filters.append(lambda row: row.get(key) is None)
        return self

    def lt(self, key, value):
        self.filters.append(lambda row: _earlier(row.get(key), value))
        return self

    def or_(self, filters):
        match = _AFTER_CURSOR.match(filters)
        if match is None:
            raise NotImplementedError(filters)
        created_at, row_id = match["created_at"], match["id"]
        self.filters.append(
            lambda row: _earlier(row["created_at"], created_at)
            or (_same_instant(row["created_at"], created_at) and row["id"] < row_id)
        )
        return self

    def order(self, key, desc=False):
        self.orders.append((key, desc))
        return self

    def limit(self, n):
        self.limit_n = n
        return self

    def maybe_single(self):
        self.single_mode = "maybe"
        return self

    def single(self):
        self.single_mode = "single"
        return self

    def _matching(self):
        return [r for r in self.store.rows(self.table) if all(f(r) for f in self.filters)]

    def execute(self):
        self.store.on_call(self.op, self.table)
        rows = getattr(self, f"_{self.op}")()
        if self.single_mode == "maybe":
            return SimpleNamespace(data=rows[0]) if rows else None
        if self.single_mode == "single":
            if len(rows) != 1:
                raise APIError({"message": "JSON object requested, multiple (or no) rows returned", "code": "PGRST116"})
            return SimpleNamespace(data=rows[0])
        # The count is of every matching row, whatever the limit.
        count = len(self._matching()) if self.counted else None
        return SimpleNamespace(data=[] if self.head else rows, count=count)

    def _select(self):
        rows = [dict(r) for r in self._matching()]
        for key, desc in reversed(self.orders):
            rows.sort(key=lambda r: r.get(key), reverse=desc)
        return rows[: self.limit_n] if self.limit_n is not None else rows

    def _insert(self):
        row = {
            "id": str(uuid4()),
            "created_at": _now(),
            "updated_at": _now(),
            **_COLUMN_DEFAULTS.get(self.table, {}),
            **self.payload,
        }
        self.store.check_unique(self.table, row)
        self.store.rows(self.table).append(row)
        return [dict(row)]

    def _update(self):
        updated = []
        for row in self._matching():
            candidate = {**row, **self.payload, "updated_at": _now()}
            self.store.check_unique(self.table, candidate, ignore=row)
            row.update(candidate)
            updated.append(dict(row))
        return updated

    def _upsert(self):
        existing = [
            r for r in self.store.rows(self.table)
            if r.get(self.on_conflict) == self.payload.get(self.on_conflict)
        ]
        if existing:
            existing[0].update({**self.payload, "updated_at": _now()})
            return [dict(existing[0])]
        return self._insert()

    def _delete(self):
        doomed = self._matching()
        self.store.tables[self.table] = [r for r in self.store.rows(self.table) if r not in doomed]
        if self.table == "brands":
            # Every table with a brand_id has a foreign key that cascades.
            brand_ids = {row["id"] for row in doomed}
            for name, rows in self.store.tables.items():
                self.store.tables[name] = [r for r in rows if r.get("brand_id") not in brand_ids]
        return [dict(r) for r in doomed]


class _Rpc:
    def __init__(self, store: "FakeSupabase", fn: str, params: dict):
        self.store, self.fn, self.params = store, fn, params

    def execute(self):
        self.store.on_call("rpc", self.fn)
        if self.fn == "read_vault_secret":
            return SimpleNamespace(data=self.store.secrets.get(self.params["secret_id"]))
        if self.fn == "insert_vault_secret":
            secret_id = str(uuid4())
            self.store.secrets[secret_id] = self.params["secret"]
            return SimpleNamespace(data=secret_id)
        if self.fn == "delete_vault_secret":
            self.store.secrets.pop(self.params["secret_id"], None)
            return SimpleNamespace(data=None)
        if self.fn == "insert_pending_generation":
            return SimpleNamespace(data=self._insert_pending_generation())
        raise NotImplementedError(self.fn)

    def _insert_pending_generation(self) -> list[dict]:
        """Mirrors supabase/migrations/00021: count and insert under a per-owner lock."""
        p = self.params
        brand = next((b for b in self.store.rows("brands") if b["id"] == p["p_brand_id"]), None)
        if brand is None:
            raise APIError({"message": f"brand {p['p_brand_id']} not found", "code": "P0002"})
        owner = brand["owner_user_id"]
        with self.store.owner_lock(owner):
            owned = {b["id"] for b in self.store.rows("brands") if b["owner_user_id"] == owner}
            in_progress = [
                g for g in self.store.rows("generations")
                if g["brand_id"] in owned
                and g["status"] in ("pending", "processing")
                and not (
                    _earlier(g["sent_at"] or g["created_at"], p["p_video_expired_before"])
                    if g["kind"] == "video"
                    else _earlier(g["created_at"], p["p_stuck_before"])
                )
            ]
            if len(in_progress) >= p["p_limit"]:
                return []
            row = {
                **_COLUMN_DEFAULTS["generations"],
                "id": p["p_id"],
                "kind": p["p_kind"],
                "length_seconds": p["p_length_seconds"],
                "cost_estimate_usd": p["p_cost_estimate_usd"],
                "start_image_generation_id": p["p_start_image_generation_id"],
                "warnings": p["p_warnings"],
                "brand_id": p["p_brand_id"],
                "prompt": p["p_prompt"],
                "provider": p["p_provider"],
                "model": p["p_model"],
                "platform_preset": p["p_platform_preset"],
                "width": p["p_width"],
                "height": p["p_height"],
                "logo_mode": p["p_logo_mode"],
                "status": "pending",
                "created_at": _now(),
                "updated_at": _now(),
            }
            self.store.rows("generations").append(row)
            return [dict(row)]


class FakeSupabase:
    def __init__(self):
        self.tables: dict[str, list[dict]] = {}
        self.objects: dict[str, bytes] = {}
        self.videos: dict[str, bytes] = {}
        self.buckets = {
            settings.STORAGE_BUCKET: self.objects,
            settings.VIDEO_STORAGE_BUCKET: self.videos,
        }
        self.secrets: dict[str, str] = {}
        self.storage_error: Exception | None = None
        # Uploads to a path with this ending raise `upload_error`.
        self.refused_upload: str | None = None
        self.upload_error: BaseException = FakeStorageError("Storage unavailable")
        self.storage = _Storage(self)
        self._owner_locks: dict[str, threading.Lock] = {}
        self._owner_locks_guard = threading.Lock()
        # Called before every database and storage call with what it does ("select", "rpc",
        # "download", ...) and the table, function or path it is for. It may raise to fail it.
        self.on_call = lambda _op, _name: None
        # Threads that made database or storage calls; the event loop's must never be one.
        self.calling_threads: set[int] = set()

    def note_call(self) -> None:
        self.calling_threads.add(threading.get_ident())

    def owner_lock(self, owner_user_id: str) -> threading.Lock:
        """Stands in for the database's per-owner advisory lock."""
        with self._owner_locks_guard:
            return self._owner_locks.setdefault(owner_user_id, threading.Lock())

    def rows(self, table: str) -> list[dict]:
        return self.tables.setdefault(table, [])

    def table(self, name: str) -> _Query:
        self.note_call()
        return _Query(self, name)

    def rpc(self, fn: str, params: dict) -> _Rpc:
        self.note_call()
        return _Rpc(self, fn, params)

    def check_unique(self, table: str, row: dict, ignore: dict | None = None) -> None:
        if table != "brands":
            return
        for other in self.rows(table):
            if other is ignore:
                continue
            if (
                other["owner_user_id"] == row["owner_user_id"]
                and other["name"].lower() == row["name"].lower()
            ):
                raise APIError({
                    "message": 'duplicate key value violates unique constraint "uq_brands_owner_name_ci"',
                    "code": "23505",
                })

    # Seeding helpers

    def add_brand(self, owner_user_id: str, name: str = "Acme", logo_path: str | None = None) -> dict:
        row = {
            "id": str(uuid4()),
            "owner_user_id": owner_user_id,
            "name": name,
            "logo_path": logo_path,
            "created_at": _now(),
            "updated_at": _now(),
        }
        self.rows("brands").append(row)
        return dict(row)

    def add_generation(self, brand_id: str, **overrides) -> dict:
        gen_id = overrides.pop("id", str(uuid4()))
        row = {
            **_COLUMN_DEFAULTS["generations"],
            "id": gen_id,
            "brand_id": brand_id,
            "prompt": "A cosy café at dawn",
            "provider": "openai",
            "model": "gpt-image-2",
            "platform_preset": "instagram_post",
            "width": 1080,
            "height": 1080,
            "logo_mode": "none",
            "status": "succeeded",
            "image_path": f"brands/{brand_id}/generations/{gen_id}.png",
            "provider_request_id": None,
            "error_code": None,
            "error_message": None,
            "created_at": _now(),
            "completed_at": _now(),
            **overrides,
        }
        self.rows("generations").append(row)
        if row["image_path"]:
            self.objects[row["image_path"]] = b"png-bytes"
        return dict(row)

    def add_active_key(self, brand_id: str, provider: str, secret: str = "sk-test") -> dict:
        secret_id = str(uuid4())
        self.secrets[secret_id] = secret
        row = {
            **_COLUMN_DEFAULTS["provider_keys"],
            "id": str(uuid4()),
            "brand_id": brand_id,
            "provider": provider,
            "is_active": True,
            "vault_secret_id": secret_id,
            "created_at": _now(),
        }
        self.rows("provider_keys").append(row)
        return dict(row)
