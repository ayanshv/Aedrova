"""New database migrations must not silently escape the release RLS harness."""

import re
from pathlib import Path


def test_every_migration_is_included_in_database_runner():
    root = Path(__file__).resolve().parents[1]
    runner = (root / "scripts/test_database.py").read_text(encoding="utf-8")
    included = set(re.findall(r"'supabase/migrations/([^']+\.sql)'", runner))
    migrations = {path.name for path in (root / "supabase/migrations").glob("*.sql")}
    assert migrations
    assert migrations <= included, f"Untested migrations: {sorted(migrations - included)}"


def test_grants_to_the_website_role_are_guarded_for_databases_without_it():
    """Local and CI databases have no aedrova_website role; an unguarded grant fails there."""
    root = Path(__file__).resolve().parents[1]
    # PostgreSQL permits an empty SELECT list inside EXISTS.
    guard = re.compile(
        r"if exists\(select (?:1 )?from pg_roles where rolname='aedrova_website'\) then"
    )
    unguarded = []
    for path in sorted((root / "supabase/migrations").glob("*.sql")):
        sql = path.read_text(encoding="utf-8").lower()
        for match in re.finditer(r"\bto\s+aedrova_website\b", sql):
            block = sql[: match.start()].rsplit("do $$", 1)
            if len(block) < 2 or not guard.search(block[1]) or "end $$" in block[1]:
                unguarded.append(path.name)
    # Already applied before this check existed; left as shipped.
    assert unguarded == ["202611250001_push_sender_access.sql"]
