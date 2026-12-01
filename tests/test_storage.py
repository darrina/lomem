import json

import pytest

from lomem.storage import PersistenceConfig, Storage


class _EmptyQuery:
    def order_by(self, *args, **kwargs):
        return self

    def all(self):
        return []


class _EmptySession:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def query(self, *args, **kwargs):
        return _EmptyQuery()


def _install_disconnected_engine(monkeypatch):
    """Exercise URL handling without opening SQLite userinfo or a live IRIS server."""
    seen = {}

    def fake_create_engine(url, **kwargs):
        seen["url"] = url
        return object()

    monkeypatch.setattr("lomem.storage.create_engine", fake_create_engine)
    monkeypatch.setattr(Storage, "init_schema", lambda self: None)
    return seen


@pytest.mark.parametrize(
    ("backend", "database_url", "username", "password", "host", "port", "database"),
    [
        (
            "sqlite",
            "sqlite://sqliteuser:sqlitepass@db.example:5432/lomemdb",
            "sqliteuser",
            "sqlitepass",
            "db.example",
            5432,
            "lomemdb",
        ),
        (
            "iris",
            "iris://_SYSTEM:SYS@localhost:1972/USER?password=query-secret",
            "_SYSTEM",
            "SYS",
            "localhost",
            1972,
            "USER",
        ),
    ],
    ids=["sqlite-url", "iris-url"],
)
def test_backend_info_and_export_omit_credentials(
    monkeypatch, backend, database_url, username, password, host, port, database
):
    seen = _install_disconnected_engine(monkeypatch)
    storage = Storage(
        PersistenceConfig(backend=backend, db_path="/tmp/unused-lomem.db", db_url=database_url)
    )

    info = storage.backend_info()
    rendered = json.dumps(info)

    assert seen["url"] == database_url
    assert info == {
        "backend": backend,
        "host": host,
        "port": port,
        "database": database,
    }
    assert username not in rendered
    assert password not in rendered
    assert "query-secret" not in rendered
    assert database_url not in rendered

    storage.session_factory = lambda: _EmptySession()
    bundle = storage.export_bundle()
    bundle_rendered = json.dumps(bundle)

    assert bundle["database"] == info
    assert username not in bundle_rendered
    assert password not in bundle_rendered
    assert "query-secret" not in bundle_rendered
    assert database_url not in bundle_rendered
