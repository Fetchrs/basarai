"""Brand Kit: read it, and replace its answers under the web app's validation rules.

Each function takes a Brand row from `brands.get_owned_brand`.
"""

from datetime import datetime, timezone

from supabase import Client

from app.models.kit import KitAnswers, KitResponse, KitStatusEnum
from app.services.errors import parse_input
from app.services.kit_summary import derive_status, derive_summary


def get_brand_kit(client: Client, brand: dict) -> KitResponse:
    result = (
        client.table("brand_kits")
        .select("*")
        .eq("brand_id", brand["id"])
        .maybe_single()
        .execute()
    )
    row = result.data if result is not None else None
    return _kit_response(brand, row)


def update_brand_kit(client: Client, brand: dict, answers: KitAnswers | dict) -> KitResponse:
    """Replace all Brand Kit answers, then refresh the status and summary from them."""
    checked = parse_input(KitAnswers, answers)
    tone = checked.tone.value if checked.tone else None

    existing_result = (
        client.table("brand_kits")
        .select("status, completed_at")
        .eq("brand_id", brand["id"])
        .maybe_single()
        .execute()
    )
    existing = existing_result.data if existing_result is not None else None

    new_status = derive_status(
        tagline=checked.tagline,
        tone=tone,
        audience=checked.audience,
        colors=checked.colors,
        avoid_words=checked.avoid_words,
    )
    summary = derive_summary(
        brand_name=brand["name"],
        tagline=checked.tagline,
        tone=tone,
        audience=checked.audience,
        colors=checked.colors,
        avoid_words=checked.avoid_words,
    )
    if new_status == KitStatusEnum.complete:
        if (
            existing
            and existing.get("status") == KitStatusEnum.complete.value
            and existing.get("completed_at") is not None
        ):
            completed_at = existing["completed_at"]
        else:
            completed_at = datetime.now(timezone.utc).isoformat()
    else:
        completed_at = None

    payload = {
        "brand_id": brand["id"],
        "tagline": checked.tagline,
        "tone": tone,
        "audience": checked.audience,
        "colors": checked.colors,
        "avoid_words": checked.avoid_words,
        "summary": summary,
        "status": new_status.value,
        "completed_at": completed_at,
    }
    result = client.table("brand_kits").upsert(payload, on_conflict="brand_id").execute()
    row = result.data[0] if result.data else None
    return _kit_response(brand, row)


def _kit_response(brand: dict, row: dict | None) -> KitResponse:
    if row is None:
        return KitResponse(
            brand_id=brand["id"],
            brand_name=brand["name"],
            answers=KitAnswers(tagline=None, tone=None, audience=None, colors=[], avoid_words=None),
            summary=None,
            status=KitStatusEnum.not_started,
            completed_at=None,
            updated_at=None,
        )
    return KitResponse(
        brand_id=brand["id"],
        brand_name=brand["name"],
        answers=KitAnswers(
            tagline=row.get("tagline"),
            tone=row.get("tone"),
            audience=row.get("audience"),
            colors=row.get("colors") or [],
            avoid_words=row.get("avoid_words"),
        ),
        summary=row.get("summary"),
        status=row.get("status", KitStatusEnum.not_started),
        completed_at=row.get("completed_at"),
        updated_at=row.get("updated_at"),
    )
