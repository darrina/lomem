import json
from pathlib import Path

import pytest

from lomem import create_app
from lomem.storage import PersistenceConfig, Storage, build_database_url


DATA_PATH = Path(__file__).resolve().parents[1] / "src" / "lomem" / "data" / "scenarios.json"


def test_explicit_database_url_is_used_verbatim(tmp_path):
    ignored = tmp_path / "missing" / "lomem.db"
    url = build_database_url("iris", str(ignored), "iris://example/USER")

    assert url == "iris://example/USER"
    assert not ignored.parent.exists()


def test_empty_database_url_falls_through_to_sqlite(tmp_path):
    db_path = tmp_path / "nested" / "lomem.db"
    url = build_database_url("SQLite", str(db_path), "")

    assert url == f"sqlite:///{db_path.as_posix()}"
    assert db_path.parent.is_dir()
    assert not db_path.exists()


def test_sqlite_backend_creates_parent_directory(tmp_path):
    db_path = tmp_path / "a" / "b" / "lomem.db"
    url = build_database_url("sqlite", str(db_path), None)

    assert url == f"sqlite:///{db_path.as_posix()}"
    assert db_path.parent.is_dir()


def test_iris_backend_requires_a_url():
    with pytest.raises(
        ValueError,
        match="LOMEM_DB_URL is required when LOMEM_DB_BACKEND is set to iris",
    ):
        build_database_url("IRIS", "ignored.db", None)


@pytest.mark.parametrize("backend", ["postgres", "SQLite ", "", "iris-cloud"])
def test_unsupported_backend_names_the_requested_value(backend):
    with pytest.raises(ValueError, match=f"Unsupported LOMEM_DB_BACKEND: {backend}"):
        build_database_url(backend, "ignored.db", None)


def test_storage_reports_lowercased_backend_for_an_explicit_url(tmp_path):
    db_path = tmp_path / "explicit.db"
    url = f"sqlite:///{db_path.as_posix()}"
    storage = Storage(
        PersistenceConfig(backend="SQLite", db_path=str(tmp_path / "ignored.db"), db_url=url)
    )

    info = storage.backend_info()
    assert info["backend"] == "sqlite"
    assert info["host"] is None
    assert info["port"] is None
    assert info["database"] == db_path.as_posix()
    assert "database_url" not in info
    assert db_path.exists()
    assert not (tmp_path / "ignored.db").exists()


def test_create_app_rejects_iris_without_a_url(tmp_path):
    with pytest.raises(
        ValueError,
        match="LOMEM_DB_URL is required when LOMEM_DB_BACKEND is set to iris",
    ):
        create_app(
            {
                "LOMEM_DATA_PATH": str(DATA_PATH),
                "LOMEM_DB_BACKEND": "iris",
                "LOMEM_DB_PATH": str(tmp_path / "unused.db"),
                "LOMEM_DB_URL": None,
            }
        )


def test_create_app_rejects_an_unsupported_backend(tmp_path):
    with pytest.raises(ValueError, match="Unsupported LOMEM_DB_BACKEND: postgres"):
        create_app(
            {
                "LOMEM_DATA_PATH": str(DATA_PATH),
                "LOMEM_DB_BACKEND": "postgres",
                "LOMEM_DB_PATH": str(tmp_path / "unused.db"),
                "LOMEM_DB_URL": None,
            }
        )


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
