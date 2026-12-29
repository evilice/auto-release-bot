"""Persisted-состояние релизов: манифесты, команды бота, события, аудит."""

import psycopg
from psycopg.types.json import Jsonb

from auto_release.core.state import ReleaseState, can_transition

SCHEMA = """
CREATE TABLE IF NOT EXISTS release (
    id BIGSERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    status TEXT NOT NULL,
    manifest JSONB NOT NULL
);
ALTER TABLE release ADD COLUMN IF NOT EXISTS simulation BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE release ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT now();
ALTER TABLE release ADD COLUMN IF NOT EXISTS chat_message_id BIGINT;

CREATE TABLE IF NOT EXISTS release_item (
    id BIGSERIAL PRIMARY KEY,
    release_id BIGINT NOT NULL REFERENCES release(id),
    repo TEXT NOT NULL,
    role TEXT NOT NULL,
    contour TEXT NOT NULL,
    has_changes BOOLEAN NOT NULL,
    version_candidate TEXT NOT NULL DEFAULT '',
    head_sha TEXT NOT NULL DEFAULT '',
    data JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS command (
    id BIGSERIAL PRIMARY KEY,
    release_id BIGINT,
    kind TEXT NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    author_id BIGINT,
    author_name TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    processed_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS event (
    id BIGSERIAL PRIMARY KEY,
    release_id BIGINT,
    kind TEXT NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    delivered_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS audit (
    id BIGSERIAL PRIMARY KEY,
    release_id BIGINT,
    action TEXT NOT NULL,
    author_id BIGINT,
    author_name TEXT NOT NULL DEFAULT '',
    details TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


def ensure_schema(database_url: str) -> None:
    with psycopg.connect(database_url) as conn:
        conn.execute(SCHEMA)
        conn.commit()


def save_manifest(database_url: str, manifest_json: str, items: list[dict]) -> int:
    with psycopg.connect(database_url) as conn:
        row = conn.execute(
            "INSERT INTO release (status, manifest) VALUES (%s, %s::jsonb) RETURNING id",
            (ReleaseState.COMPOSING, manifest_json),
        ).fetchone()
        release_id = row[0]
        for item in items:
            conn.execute(
                "INSERT INTO release_item "
                "(release_id, repo, role, contour, has_changes, version_candidate, head_sha, data) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb)",
                (
                    release_id,
                    item["repo"],
                    item["role"],
                    item["contour"],
                    item["has_changes"],
                    item["version_candidate"],
                    item["head_sha"],
                    Jsonb(item),
                ),
            )
        conn.commit()
    return release_id


def set_status(database_url: str, release_id: int, target: ReleaseState) -> None:
    with psycopg.connect(database_url) as conn:
        current = conn.execute(
            "SELECT status FROM release WHERE id = %s", (release_id,)
        ).fetchone()[0]
        if not can_transition(ReleaseState(current), target):
            raise ValueError(f"недопустимый переход {current} → {target} (release {release_id})")
        conn.execute(
            "UPDATE release SET status = %s, updated_at = now() WHERE id = %s",
            (target, release_id),
        )
        conn.commit()


def mark_simulation(database_url: str, release_id: int) -> None:
    with psycopg.connect(database_url) as conn:
        conn.execute("UPDATE release SET simulation = TRUE WHERE id = %s", (release_id,))
        conn.commit()


def get_release(database_url: str, release_id: int) -> dict | None:
    with psycopg.connect(database_url) as conn:
        row = conn.execute(
            "SELECT id, status, simulation, manifest, created_at FROM release WHERE id = %s",
            (release_id,),
        ).fetchone()
    if row is None:
        return None
    return {
        "id": row[0], "status": row[1], "simulation": row[2],
        "manifest": row[3], "created_at": str(row[4]),
    }


def latest_release(database_url: str) -> dict | None:
    with psycopg.connect(database_url) as conn:
        row = conn.execute(
            "SELECT id FROM release ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return get_release(database_url, row[0]) if row else None


def active_release(database_url: str) -> dict | None:
    """Релиз в нетерминальном состоянии (lock контура — один активный цикл)."""
    with psycopg.connect(database_url) as conn:
        row = conn.execute(
            "SELECT id FROM release WHERE status NOT IN "
            "('released', 'postponed', 'cancelled', 'aborted', 'blocked') "
            "ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return get_release(database_url, row[0]) if row else None


def history(database_url: str, limit: int = 5) -> list[dict]:
    with psycopg.connect(database_url) as conn:
        rows = conn.execute(
            "SELECT id, status, simulation, created_at FROM release ORDER BY id DESC LIMIT %s",
            (limit,),
        ).fetchall()
    return [
        {"id": r[0], "status": r[1], "simulation": r[2], "created_at": str(r[3])} for r in rows
    ]


def enqueue_command(
    database_url: str,
    kind: str,
    release_id: int | None = None,
    author_id: int | None = None,
    author_name: str = "",
    payload: dict | None = None,
) -> int:
    with psycopg.connect(database_url) as conn:
        row = conn.execute(
            "INSERT INTO command (release_id, kind, payload, author_id, author_name) "
            "VALUES (%s, %s, %s::jsonb, %s, %s) RETURNING id",
            (release_id, kind, Jsonb(payload or {}), author_id, author_name),
        ).fetchone()
        conn.commit()
    return row[0]


def pending_commands(database_url: str) -> list[dict]:
    with psycopg.connect(database_url) as conn:
        rows = conn.execute(
            "SELECT id, release_id, kind, payload, author_id, author_name "
            "FROM command WHERE status = 'pending' ORDER BY id"
        ).fetchall()
    return [
        {"id": r[0], "release_id": r[1], "kind": r[2], "payload": r[3],
         "author_id": r[4], "author_name": r[5]}
        for r in rows
    ]


def finish_command(database_url: str, command_id: int, status: str = "done") -> None:
    with psycopg.connect(database_url) as conn:
        conn.execute(
            "UPDATE command SET status = %s, processed_at = now() WHERE id = %s",
            (status, command_id),
        )
        conn.commit()


def emit_event(
    database_url: str, kind: str, release_id: int | None = None, payload: dict | None = None
) -> int:
    with psycopg.connect(database_url) as conn:
        row = conn.execute(
            "INSERT INTO event (release_id, kind, payload) VALUES (%s, %s, %s::jsonb) RETURNING id",
            (release_id, kind, Jsonb(payload or {})),
        ).fetchone()
        conn.commit()
    return row[0]


def undelivered_events(database_url: str) -> list[dict]:
    with psycopg.connect(database_url) as conn:
        rows = conn.execute(
            "SELECT id, release_id, kind, payload FROM event "
            "WHERE delivered_at IS NULL ORDER BY id"
        ).fetchall()
    return [{"id": r[0], "release_id": r[1], "kind": r[2], "payload": r[3]} for r in rows]


def mark_delivered(database_url: str, event_id: int) -> None:
    with psycopg.connect(database_url) as conn:
        conn.execute("UPDATE event SET delivered_at = now() WHERE id = %s", (event_id,))
        conn.commit()


def add_audit(
    database_url: str,
    action: str,
    release_id: int | None = None,
    author_id: int | None = None,
    author_name: str = "",
    details: str = "",
) -> None:
    with psycopg.connect(database_url) as conn:
        conn.execute(
            "INSERT INTO audit (release_id, action, author_id, author_name, details) "
            "VALUES (%s, %s, %s, %s, %s)",
            (release_id, action, author_id, author_name, details),
        )
        conn.commit()
