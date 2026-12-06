"""PostgreSQL storage: search history and the jobs found for each search.

The connection string comes from DATABASE_URL, e.g.
postgresql://jobagent:password@db:5432/jobagent  (host "db" = container name).
"""
import logging
import os
import time

import psycopg
from psycopg.rows import dict_row

from models import Job, SearchRequest

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS searches (
    id          SERIAL PRIMARY KEY,
    query       TEXT NOT NULL,
    city        TEXT NOT NULL DEFAULT '',
    remote      BOOLEAN NOT NULL DEFAULT FALSE,
    job_type    TEXT NOT NULL DEFAULT '',
    source      TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS jobs (
    id            SERIAL PRIMARY KEY,
    search_id     INTEGER NOT NULL REFERENCES searches(id) ON DELETE CASCADE,
    company       TEXT NOT NULL,
    title         TEXT NOT NULL,
    location      TEXT NOT NULL DEFAULT '',
    salary        TEXT,
    url           TEXT NOT NULL,
    description   TEXT NOT NULL DEFAULT '',
    score         INTEGER,
    score_reason  TEXT NOT NULL DEFAULT ''
);
"""


def connect():
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)


def init_db(retries: int = 30, delay: float = 2.0):
    """Create tables. The database container may still be starting,
    so we retry for about a minute before giving up."""
    for attempt in range(1, retries + 1):
        try:
            with connect() as conn:
                # Several gunicorn workers start at the same time. The lock makes
                # them create the tables one by one instead of racing each other.
                conn.execute("SELECT pg_advisory_xact_lock(424242)")
                conn.execute(SCHEMA)
            log.info("Database ready")
            return
        except psycopg.OperationalError as err:
            log.warning("Database not ready (attempt %d/%d): %s",
                        attempt, retries, str(err).strip())
            time.sleep(delay)
    raise RuntimeError("Database is not reachable")


def ping():
    with connect() as conn:
        conn.execute("SELECT 1")


def save_search(req: SearchRequest, source: str, jobs: list[Job]) -> int:
    with connect() as conn:
        search_id = conn.execute(
            "INSERT INTO searches (query, city, remote, job_type, source) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (req.query, req.city, req.remote, req.job_type, source),
        ).fetchone()["id"]
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO jobs (search_id, company, title, location, salary, url, "
                "description, score, score_reason) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [(search_id, j.company, j.title, j.location, j.salary, j.url,
                  j.description, j.score, j.score_reason) for j in jobs],
            )
    return search_id


def list_searches(limit: int = 20) -> list[dict]:
    with connect() as conn:
        return conn.execute(
            "SELECT s.*, COUNT(j.id) AS job_count FROM searches s "
            "LEFT JOIN jobs j ON j.search_id = s.id "
            "GROUP BY s.id ORDER BY s.id DESC LIMIT %s", (limit,),
        ).fetchall()


def get_search(search_id: int) -> tuple[dict | None, list[dict]]:
    with connect() as conn:
        search = conn.execute("SELECT * FROM searches WHERE id = %s",
                              (search_id,)).fetchone()
        jobs = conn.execute(
            "SELECT * FROM jobs WHERE search_id = %s "
            "ORDER BY score DESC NULLS LAST, id", (search_id,),
        ).fetchall()
    return search, jobs
