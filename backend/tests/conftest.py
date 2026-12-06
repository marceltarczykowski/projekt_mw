from contextlib import contextmanager
import os

import psycopg
from psycopg.rows import dict_row
import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("REDIS_HOST", "localhost")

import main


class FakeRedis:
    "Lekki cache w pamięci używany podczas testów zamiast sieciowego Redisa."

    def __init__(self):
        self.store = {}

    def get(self, key):
        return self.store.get(key)

    def set(self, key, value, ex=None):
        self.store[key] = value

    def scan_iter(self, pattern):
        prefix = pattern.rstrip("*")
        return [key for key in list(self.store) if key.startswith(prefix)]

    def delete(self, key):
        self.store.pop(key, None)


@pytest.fixture()
def client(monkeypatch):
    conn = psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)
    try:
        conn.execute("DELETE FROM reservations")
        conn.execute("DELETE FROM reservation_history")
        conn.execute("DELETE FROM alerts")

        @contextmanager
        def _get_test_conn():
            with conn.transaction():
                yield conn

        monkeypatch.setattr(main, "get_conn", _get_test_conn)
        monkeypatch.setattr(main, "cache", FakeRedis())
        with TestClient(main.app) as test_client:
            yield test_client
    finally:
        conn.rollback()
        conn.close()
