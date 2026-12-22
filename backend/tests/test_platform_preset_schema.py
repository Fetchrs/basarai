"""The database must accept every Platform Preset the backend offers, with the same kind."""

import re
from pathlib import Path

from app.models.generation import ImagePresetEnum, VideoPresetEnum
from app.services.presets import PLATFORM_PRESETS

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "supabase" / "migrations"

_CREATE_ENUM = re.compile(
    r"CREATE\s+TYPE\s+platform_preset_t\s+AS\s+ENUM\s*\((?P<values>[^)]*)\)",
    re.IGNORECASE,
)
_ADD_VALUE = re.compile(
    r"ALTER\s+TYPE\s+platform_preset_t\s+ADD\s+VALUE\s+(?:IF\s+NOT\s+EXISTS\s+)?'(?P<value>[^']+)'",
    re.IGNORECASE,
)
_VIDEO_PRESETS_CHECK = re.compile(
    r"CONSTRAINT\s+chk_generations_preset_kind\s+CHECK\s*\(\s*"
    r"\(kind\s*=\s*'video'\)\s*=\s*\(platform_preset::text\s+IN\s*\((?P<values>[^)]*)\)\)\s*\)",
    re.IGNORECASE,
)


def _strip_sql_comments(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql)


def database_platform_presets() -> set[str]:
    values: set[str] = set()
    for migration in sorted(MIGRATIONS_DIR.glob("*.sql")):
        sql = _strip_sql_comments(migration.read_text())
        for match in _CREATE_ENUM.finditer(sql):
            values.update(re.findall(r"'([^']+)'", match.group("values")))
        values.update(m.group("value") for m in _ADD_VALUE.finditer(sql))
    return values


def database_video_presets() -> set[str]:
    """The Platform Presets the database ties to video Generations; it ties the rest to images."""
    latest: set[str] = set()
    for migration in sorted(MIGRATIONS_DIR.glob("*.sql")):
        for match in _VIDEO_PRESETS_CHECK.finditer(_strip_sql_comments(migration.read_text())):
            latest = set(re.findall(r"'([^']+)'", match.group("values")))
    return latest


def test_migrations_define_the_platform_preset_enum():
    assert "instagram_post" in database_platform_presets()


def test_every_offered_platform_preset_can_be_stored():
    missing = set(PLATFORM_PRESETS) - database_platform_presets()
    assert not missing, f"Platform Presets missing from the database enum: {sorted(missing)}"


def test_every_accepted_platform_preset_can_be_stored():
    accepted = {preset.value for preset in (*ImagePresetEnum, *VideoPresetEnum)}
    missing = accepted - database_platform_presets()
    assert not missing, f"Platform Presets missing from the database enum: {sorted(missing)}"


def test_database_and_backend_agree_on_which_platform_presets_are_for_videos():
    offered_for_videos = {
        preset_id for preset_id, preset in PLATFORM_PRESETS.items() if preset.kind == "video"
    }
    assert database_video_presets() == offered_for_videos
