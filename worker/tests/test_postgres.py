"""Run against a disposable Postgres database using LIVE_TEST_DATABASE_URL."""

import os
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql

from live_worker.config import Settings
from live_worker.db import Database


@pytest.fixture
def database():
    dsn = os.environ.get("LIVE_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("LIVE_TEST_DATABASE_URL is not configured")
    schema = "worker_test_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        parts = urlsplit(dsn)
        query = dict(parse_qsl(parts.query))
        query["options"] = f"-c search_path={schema}"
        settings = Settings(database_url=urlunsplit(parts._replace(query=urlencode(query))))
        db = Database(settings)
        try:
            db.execute("""
                CREATE TABLE jobs (
                    id bigserial PRIMARY KEY, kind text NOT NULL,
                    payload_json text DEFAULT '{}', attempts integer DEFAULT 0,
                    status text DEFAULT 'queued', started_at timestamptz,
                    finished_at timestamptz, error text DEFAULT '',
                    run_after timestamptz DEFAULT now()
                )
            """)
            yield db
        finally:
            db.release_job()
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def test_claim_holds_lock_until_completion_and_recovery(database: Database) -> None:
    database.execute("INSERT INTO jobs(kind) VALUES ('ingest')")
    job = database.claim_job()
    assert job is not None and job["attempts"] == 1
    other = Database(database.settings)
    assert other.claim_job() is None
    assert other.recover_jobs() == 0
    database.release_job()  # Simulate a worker process losing its connection.
    assert other.recover_jobs() == 1
    try:
        retried = other.claim_job()
        assert retried is not None and retried["id"] == job["id"]
        assert retried["attempts"] == 2
        other.finish_job(retried["id"], outcome="done")
    finally:
        other.release_job()
    assert database.claim_job() is None


def test_retry_has_a_deadline_without_new_jobs(database: Database) -> None:
    assert database.next_job_delay() is None
    database.execute("INSERT INTO jobs(kind) VALUES ('ingest')")
    job = database.claim_job()
    assert job is not None
    database.retry_job(job["id"], attempts=1, error="temporary source failure")
    database.release_job()
    assert database.claim_job() is None
    delay = database.next_job_delay()
    assert delay is not None and 0 < delay <= 30
