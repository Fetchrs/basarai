"""The database's Platform Preset enum must accept every Platform Preset the backend offers."""

import re
from pathlib import Path

from app.models.generation import PlatformPresetEnum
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


def test_migrations_define_the_platform_preset_enum():
    assert "instagram_post" in database_platform_presets()


def test_every_offered_platform_preset_can_be_stored():
    missing = set(PLATFORM_PRESETS) - database_platform_presets()
    assert not missing, f"Platform Presets missing from the database enum: {sorted(missing)}"


def test_every_accepted_platform_preset_can_be_stored():
    accepted = {preset.value for preset in PlatformPresetEnum}
    missing = accepted - database_platform_presets()
    assert not missing, f"Platform Presets missing from the database enum: {sorted(missing)}"
