"""Persisted-состояние релизов (M1: манифесты; state machine подключается в M2)."""

import psycopg
from psycopg.types.json import Jsonb

SCHEMA = """
CREATE TABLE IF NOT EXISTS release (
    id BIGSERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    status TEXT NOT NULL,
    manifest JSONB NOT NULL
);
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
"""


def ensure_schema(database_url: str) -> None:
    with psycopg.connect(database_url) as conn:
        conn.execute(SCHEMA)
        conn.commit()


def save_manifest(database_url: str, manifest_json: str, items: list[dict]) -> int:
    with psycopg.connect(database_url) as conn:
        row = conn.execute(
            "INSERT INTO release (status, manifest) VALUES (%s, %s::jsonb) RETURNING id",
            ("composed", manifest_json),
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
