from pathlib import Path

import pytest

from lomem import create_app
from lomem.storage import PersistenceConfig, Storage, build_database_url


DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "scenarios.json"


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


def test_storage_reports_lowercased_backend_and_explicit_url(tmp_path):
    db_path = tmp_path / "explicit.db"
    url = f"sqlite:///{db_path.as_posix()}"
    storage = Storage(
        PersistenceConfig(backend="SQLite", db_path=str(tmp_path / "ignored.db"), db_url=url)
    )

    assert storage.backend_info() == {"backend": "sqlite", "database_url": url}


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
