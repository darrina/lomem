import os
from pathlib import Path

import pytest
from sqlalchemy.engine.url import make_url

from lomem import create_app


def _post_run(client, scenario_id="alpha-stability", **overrides):
    inputs = {
        "memory_load": 40,
        "signal_strength": 70,
        "noise_level": 20,
        "adaptation_bias": 0.1,
    }
    inputs.update(overrides)
    response = client.post(
        "/api/runs",
        json={
            "dataset_id": "minimal-baseline",
            "scenario_id": scenario_id,
            "inputs": inputs,
        },
    )
    assert response.status_code == 201, response.get_json()
    return response.get_json()


@pytest.fixture(params=["sqlite", "iris"], ids=["backend-sqlite", "backend-iris"])
def client(tmp_path, request):
    backend = request.param
    app_config = {
        "TESTING": True,
        "LOMEM_DB_BACKEND": backend,
        "LOMEM_DATA_PATH": str(
            Path(__file__).resolve().parents[1] / "src" / "lomem" / "data" / "scenarios.json"
        ),
    }
    if backend == "sqlite":
        app_config["LOMEM_DB_PATH"] = str(tmp_path / "lomem-test.db")
        app_config["LOMEM_DB_URL"] = None
    else:
        # CI's iris job installs sqlalchemy-iris and sets LOMEM_DB_URL, so these
        # cases still run there. A local `uv run --extra dev` has neither.
        pytest.importorskip(
            "sqlalchemy_iris",
            reason=(
                "sqlalchemy.dialects:iris is unavailable; install the iris extra "
                "(sqlalchemy-iris) and set LOMEM_DB_URL to an iris:// URL"
            ),
        )
        iris_url = os.environ.get("LOMEM_DB_URL", "").strip()
        if not iris_url.startswith("iris:"):
            pytest.skip("IRIS backend tests require LOMEM_DB_URL to be set to an iris:// URL")
        app_config["LOMEM_DB_PATH"] = str(tmp_path / "unused-iris-path.db")
        app_config["LOMEM_DB_URL"] = iris_url

    app = create_app(app_config)
    test_client = app.test_client()
    reset_response = test_client.post(
        "/api/persistence/import",
        json={
            "mode": "replace",
            "bundle": {
                "format": "lomem-persistence-bundle",
                "version": 1,
                "data": {"runs": [], "events": [], "feedback": []},
            },
        },
    )
    assert reset_response.status_code == 201
    return test_client


def test_run_validation_error_missing_inputs(client):
    response = client.post(
        "/api/runs",
        json={"dataset_id": "minimal-baseline", "scenario_id": "alpha-stability"},
    )
    body = response.get_json()

    assert response.status_code == 400
    assert body["error"] == "Input validation failed."
    assert "inputs" in body["errors"]


def test_run_success_and_feedback_capture(client):
    run_response = client.post(
        "/api/runs",
        json={
            "dataset_id": "minimal-baseline",
            "scenario_id": "alpha-stability",
            "inputs": {
                "memory_load": 42,
                "signal_strength": 77,
                "noise_level": 18,
                "adaptation_bias": 0.2,
            },
        },
    )
    run_body = run_response.get_json()

    assert run_response.status_code == 201
    assert run_body["dataset_id"] == "minimal-baseline"
    assert run_body["output"]["primary_score"] >= 0
    assert run_body["output"]["primary_score"] <= 1

    get_response = client.get(f"/api/runs/{run_body['run_id']}")
    assert get_response.status_code == 200

    feedback_response = client.post(
        "/api/feedback",
        json={
            "run_id": run_body["run_id"],
            "rating": 4,
            "comment": "Clear enough for phase 2.",
            "tester_id": "pilot-user-1",
            "task_completed": True,
        },
    )
    feedback_body = feedback_response.get_json()

    assert feedback_response.status_code == 201
    assert feedback_body["status"] == "recorded"

    summary_response = client.get("/api/feedback/summary")
    summary_body = summary_response.get_json()
    assert summary_response.status_code == 200
    assert summary_body["feedback_count"] == 1
    assert summary_body["average_rating"] == 4.0
    assert summary_body["task_success_rate"] == 1.0
    assert summary_body["by_tester"][0]["tester_id"] == "pilot-user-1"


def test_compare_runs(client):
    baseline = client.post(
        "/api/runs",
        json={
            "dataset_id": "minimal-baseline",
            "scenario_id": "alpha-stability",
            "inputs": {
                "memory_load": 30,
                "signal_strength": 80,
                "noise_level": 15,
                "adaptation_bias": 0.2,
            },
        },
    ).get_json()
    candidate = client.post(
        "/api/runs",
        json={
            "dataset_id": "minimal-baseline",
            "scenario_id": "beta-stress",
            "inputs": {
                "memory_load": 85,
                "signal_strength": 60,
                "noise_level": 35,
                "adaptation_bias": -0.1,
            },
        },
    ).get_json()

    compare_response = client.post(
        "/api/runs/compare",
        json={"run_ids": [baseline["run_id"], candidate["run_id"]]},
    )
    compare_body = compare_response.get_json()

    assert compare_response.status_code == 200
    assert compare_body["baseline_run_id"] == baseline["run_id"]
    assert len(compare_body["comparisons"]) == 1
    assert compare_body["comparisons"][0]["run_id"] == candidate["run_id"]
    assert compare_body["comparisons"][0]["scenario_changed"] is True


def test_batch_runs_and_stability_analytics(client):
    batch_response = client.post(
        "/api/runs/batch",
        json={
            "label": "test-sweep",
            "dataset_id": "minimal-baseline",
            "scenario_id": "alpha-stability",
            "variants": [
                {
                    "memory_load": 15,
                    "signal_strength": 80,
                    "noise_level": 10,
                    "adaptation_bias": 0.2,
                },
                {
                    "memory_load": 45,
                    "signal_strength": 80,
                    "noise_level": 10,
                    "adaptation_bias": 0.2,
                },
                {
                    "memory_load": 75,
                    "signal_strength": 80,
                    "noise_level": 10,
                    "adaptation_bias": 0.2,
                },
            ],
        },
    )
    batch_body = batch_response.get_json()

    assert batch_response.status_code == 201
    assert batch_body["summary"]["label"] == "test-sweep"
    assert batch_body["summary"]["run_count"] == 3
    assert len(batch_body["runs"]) == 3

    detailed_runs_response = client.get("/api/runs/detailed?limit=10")
    detailed_runs_body = detailed_runs_response.get_json()
    assert detailed_runs_response.status_code == 200
    assert len(detailed_runs_body["runs"]) == 3
    assert "output" in detailed_runs_body["runs"][0]

    stability_response = client.get("/api/analytics/stability?limit=10")
    stability_body = stability_response.get_json()
    assert stability_response.status_code == 200
    assert stability_body["run_count"] == 3
    assert len(stability_body["scenario_metrics"]) == 1
    assert stability_body["scenario_metrics"][0]["scenario_id"] == "alpha-stability"


def test_ui_smoke(client):
    response = client.get("/")

    assert response.status_code == 200
    assert b"LoMem Phase 3 Near-Functional Prototype" in response.data


def test_persistence_export_and_replace_import(client):
    run_response = client.post(
        "/api/runs",
        json={
            "dataset_id": "minimal-baseline",
            "scenario_id": "alpha-stability",
            "inputs": {
                "memory_load": 50,
                "signal_strength": 70,
                "noise_level": 20,
                "adaptation_bias": 0.1,
            },
        },
    )
    run_id = run_response.get_json()["run_id"]
    client.post(
        "/api/feedback",
        json={
            "run_id": run_id,
            "rating": 5,
            "comment": "Good run.",
            "tester_id": "phase3-user",
            "task_completed": True,
        },
    )

    info_response = client.get("/api/persistence/info")
    info_body = info_response.get_json()
    assert info_response.status_code == 200
    assert info_body["backend"] in {"sqlite", "iris"}
    assert "database_url" not in info_body
    if info_body["backend"] == "iris":
        configured = make_url(os.environ["LOMEM_DB_URL"])
        assert info_body["host"] == configured.host
        assert info_body["port"] == configured.port
        assert info_body["database"] == configured.database
    else:
        assert info_body["host"] is None
        assert info_body["port"] is None
        assert str(info_body["database"]).endswith("lomem-test.db")
    info_text = info_response.get_data(as_text=True)
    assert "_SYSTEM" not in info_text
    assert "SYS@" not in info_text
    assert ":SYS" not in info_text

    export_response = client.get("/api/persistence/export")
    export_body = export_response.get_json()
    assert export_response.status_code == 200
    assert export_body["format"] == "lomem-persistence-bundle"
    assert export_body["counts"]["runs"] == 1
    assert export_body["counts"]["feedback"] == 1
    assert export_body["database"] == info_body
    export_text = export_response.get_data(as_text=True)
    assert "database_url" not in export_text
    assert "_SYSTEM" not in export_text
    assert "SYS@" not in export_text
    assert ":SYS" not in export_text

    client.post(
        "/api/runs",
        json={
            "dataset_id": "minimal-baseline",
            "scenario_id": "beta-stress",
            "inputs": {
                "memory_load": 40,
                "signal_strength": 70,
                "noise_level": 10,
                "adaptation_bias": 0.0,
            },
        },
    )
    runs_before_import = client.get("/api/runs?limit=10").get_json()["runs"]
    assert len(runs_before_import) == 2

    import_response = client.post(
        "/api/persistence/import",
        json={"mode": "replace", "bundle": export_body},
    )
    import_body = import_response.get_json()
    assert import_response.status_code == 201
    assert import_body["status"] == "imported"
    assert import_body["counts"]["runs"] == 1

    runs_after_import = client.get("/api/runs?limit=10").get_json()["runs"]
    assert len(runs_after_import) == 1


def test_placeholder_v1_scores_compare_and_stability(client):
    baseline = _post_run(client)
    candidate = _post_run(
        client,
        scenario_id="beta-stress",
        memory_load=90,
        signal_strength=20,
        noise_level=80,
        adaptation_bias=-0.9,
    )

    assert baseline["mechanism_version"] == "placeholder-v1"
    assert baseline["output"]["primary_score"] == 0.673425
    assert baseline["output"]["confidence"] == 0.85
    assert baseline["output"]["delta_from_baseline"] == 0.053425
    assert baseline["output"]["flags"] == ["No risk flags triggered."]
    assert candidate["output"]["primary_score"] == 0.083758
    assert candidate["output"]["flags"] == [
        "Noise dominates signal.",
        "High memory load dampens system responsiveness.",
        "Adaptation bias is near boundary conditions.",
    ]

    compare_body = client.post(
        "/api/runs/compare",
        json={"run_ids": [baseline["run_id"], candidate["run_id"]]},
    ).get_json()
    assert compare_body["baseline_primary_score"] == 0.673425
    assert compare_body["comparisons"][0]["delta_primary_score"] == -0.589667
    assert compare_body["comparisons"][0]["delta_confidence"] == -0.22
    assert compare_body["comparisons"][0]["dataset_changed"] is False
    assert compare_body["comparisons"][0]["scenario_changed"] is True

    stability = client.get("/api/analytics/stability").get_json()
    assert stability["run_count"] == 2
    assert stability["overall_primary_score_mean"] == 0.378592
    assert stability["overall_primary_score_stddev"] == 0.294834
    metrics = {item["scenario_id"]: item for item in stability["scenario_metrics"]}
    assert metrics["alpha-stability"]["primary_score_mean"] == 0.673425
    assert metrics["alpha-stability"]["primary_score_stddev"] == 0.0
    assert metrics["alpha-stability"]["confidence_mean"] == 0.85
    assert metrics["beta-stress"]["primary_score_mean"] == 0.083758
    assert metrics["beta-stress"]["confidence_mean"] == 0.63


def test_persistence_merge_import_upserts_and_keeps_other_rows(client):
    first = _post_run(client)
    original_feedback = client.post(
        "/api/feedback",
        json={
            "run_id": first["run_id"],
            "rating": 5,
            "comment": "original",
            "tester_id": "merge-user",
            "task_completed": True,
        },
    )
    assert original_feedback.status_code == 201
    bundle = client.get("/api/persistence/export").get_json()

    second = _post_run(client, scenario_id="beta-stress", memory_load=30)
    kept_feedback = client.post(
        "/api/feedback",
        json={
            "run_id": second["run_id"],
            "rating": 2,
            "comment": "kept-on-merge",
            "tester_id": "other-user",
            "task_completed": False,
        },
    )
    assert kept_feedback.status_code == 201

    bundled_run = bundle["data"]["runs"][0]
    bundled_run["status"] = "archived"
    bundled_run["input_json"] = {
        "memory_load": 1,
        "signal_strength": 2,
        "noise_level": 3,
        "adaptation_bias": 0.0,
    }
    bundle["data"]["feedback"][0]["comment"] = "rewritten"
    bundle["data"]["runs"].append(
        {
            "run_id": "merge-inserted-run",
            "created_at": "2024-01-01T00:00:00+00:00",
            "mechanism_version": "placeholder-v1",
            "dataset_id": "minimal-baseline",
            "scenario_id": "alpha-stability",
            "input_json": {
                "memory_load": 10,
                "signal_strength": 10,
                "noise_level": 10,
                "adaptation_bias": 0,
            },
            "output_json": {
                "primary_score": 0.5,
                "confidence": 0.5,
                "delta_from_baseline": 0,
                "summary": "imported",
                "flags": [],
                "explainability": {},
            },
            "status": "imported",
        }
    )

    merge_response = client.post(
        "/api/persistence/import",
        json={"mode": "merge", "bundle": bundle},
    )
    merge_body = merge_response.get_json()
    assert merge_response.status_code == 201
    assert merge_body["status"] == "imported"
    assert merge_body["mode"] == "merge"
    assert merge_body["counts"] == {
        "runs": 2,
        "events": len(bundle["data"]["events"]),
        "feedback": 1,
    }

    archived = client.get(f"/api/runs/{first['run_id']}").get_json()
    assert archived["status"] == "archived"
    assert archived["inputs"]["memory_load"] == 1

    kept = client.get(f"/api/runs/{second['run_id']}").get_json()
    assert kept["status"] == "completed"
    assert kept["scenario_id"] == "beta-stress"

    inserted = client.get("/api/runs/merge-inserted-run").get_json()
    assert inserted["status"] == "imported"
    assert inserted["inputs"]["signal_strength"] == 10

    exported = client.get("/api/persistence/export").get_json()
    assert exported["counts"]["runs"] == 3
    assert exported["counts"]["events"] == 4
    assert exported["counts"]["feedback"] == 2
    feedback_by_run = {row["run_id"]: row for row in exported["data"]["feedback"]}
    assert feedback_by_run[first["run_id"]]["comment"] == "rewritten"
    assert feedback_by_run[second["run_id"]]["comment"] == "kept-on-merge"

    snapshot = client.get("/api/persistence/export").get_json()
    fourth = _post_run(client, memory_load=12)
    omitted_mode = client.post("/api/persistence/import", json={"bundle": snapshot})
    omitted_body = omitted_mode.get_json()
    assert omitted_mode.status_code == 201
    assert omitted_body["mode"] == "merge"
    run_ids = {row["run_id"] for row in client.get("/api/runs?limit=10").get_json()["runs"]}
    assert fourth["run_id"] in run_ids
    assert len(run_ids) == 4


def test_non_object_json_is_rejected(client):
    for payload in ([1, 2], "text", 3, True):
        response = client.post("/api/runs", json=payload)
        assert response.status_code == 400
        assert response.get_json() == {"error": "Request body must be a JSON object."}

    empty_object = client.post("/api/runs", json={})
    assert empty_object.status_code == 400
    assert empty_object.get_json() == {"error": "Request body must be a JSON object."}

    invalid_json = client.post("/api/runs", data="{", content_type="application/json")
    assert invalid_json.status_code == 400
    assert invalid_json.get_json()["error"] == "Request body must be a JSON object."

    compare = client.post("/api/runs/compare", json={"run_ids": [{}, {}]})
    assert compare.status_code == 400
    compare_body = compare.get_json()
    assert compare_body["error"] == "Run comparison validation failed."
    assert "non-empty string" in compare_body["errors"]["run_ids[0]"]
    assert "non-empty string" in compare_body["errors"]["run_ids[1]"]


def test_run_compare_batch_and_import_validation_errors(client):
    out_of_range = client.post(
        "/api/runs",
        json={
            "dataset_id": "missing-dataset",
            "scenario_id": "alpha-stability",
            "inputs": {
                "memory_load": 140,
                "signal_strength": 10,
                "noise_level": 10,
                "adaptation_bias": 0,
            },
        },
    )
    out_of_range_body = out_of_range.get_json()
    assert out_of_range.status_code == 400
    assert out_of_range_body["errors"]["dataset_id"] == "Unknown dataset_id."

    ranged = client.post(
        "/api/runs",
        json={
            "dataset_id": "minimal-baseline",
            "scenario_id": "alpha-stability",
            "inputs": {
                "memory_load": 140,
                "signal_strength": 10,
                "noise_level": 10,
                "adaptation_bias": 0,
            },
        },
    )
    assert ranged.status_code == 400
    assert ranged.get_json()["errors"]["memory_load"] == "Must be between 0 and 100."

    run = _post_run(client)
    duplicate = client.post(
        "/api/runs/compare",
        json={"run_ids": [run["run_id"], run["run_id"]]},
    )
    assert duplicate.status_code == 400
    assert duplicate.get_json()["errors"]["run_ids_unique"] == "run_ids must be unique."

    missing = client.post(
        "/api/runs/compare",
        json={"run_ids": [run["run_id"], "missing-run"]},
    )
    assert missing.status_code == 404
    assert missing.get_json()["error"] == "Run not found: missing-run"

    batch = client.post(
        "/api/runs/batch",
        json={
            "dataset_id": "minimal-baseline",
            "scenario_id": "alpha-stability",
            "variants": [{"memory_load": 10}, {"memory_load": "high"}],
        },
    )
    assert batch.status_code == 400
    assert batch.get_json()["errors"]["variants[0].signal_strength"] == "This field is required."

    bad_mode = client.post(
        "/api/persistence/import",
        json={"mode": "upsert", "bundle": {"format": "nope"}},
    )
    assert bad_mode.status_code == 400
    assert bad_mode.get_json()["error"] == "Persistence import validation failed."
    assert "mode" in bad_mode.get_json()["errors"]

    broken_row = client.post(
        "/api/persistence/import",
        json={
            "mode": "merge",
            "bundle": {
                "format": "lomem-persistence-bundle",
                "data": {"runs": [{"run_id": "incomplete"}], "events": [], "feedback": []},
            },
        },
    )
    assert broken_row.status_code == 400
    assert "run_id" in broken_row.get_json()["error"] or "created_at" in broken_row.get_json()["error"]


def test_feedback_endpoint_uses_v2_rules(client):
    empty_summary = client.get("/api/feedback/summary").get_json()
    assert empty_summary == {
        "feedback_count": 0,
        "average_rating": 0.0,
        "task_success_rate": 0.0,
        "by_tester": [],
    }

    run = _post_run(client)
    legacy_shape = client.post(
        "/api/feedback",
        json={"run_id": run["run_id"], "rating": 4, "comment": "missing v2 fields"},
    )
    assert legacy_shape.status_code == 400
    assert legacy_shape.get_json()["errors"]["task_completed"] == "task_completed must be a boolean."

    boolean_rating = client.post(
        "/api/feedback",
        json={
            "run_id": run["run_id"],
            "rating": True,
            "comment": "bool is not an integer",
            "task_completed": False,
        },
    )
    assert boolean_rating.status_code == 400
    assert boolean_rating.get_json()["errors"]["rating"] == "rating must be an integer between 1 and 5."

    unknown = client.post(
        "/api/feedback",
        json={
            "run_id": "missing-run",
            "rating": 3,
            "task_completed": True,
        },
    )
    assert unknown.status_code == 404
    assert unknown.get_json()["error"] == "Run not found for provided run_id."

    anonymous = client.post(
        "/api/feedback",
        json={"run_id": run["run_id"], "rating": 5, "task_completed": True},
    )
    assert anonymous.status_code == 201

    second = _post_run(client, scenario_id="beta-stress")
    named = client.post(
        "/api/feedback",
        json={
            "run_id": second["run_id"],
            "rating": 1,
            "comment": "hard",
            "tester_id": "  pilot  ",
            "task_completed": False,
        },
    )
    assert named.status_code == 201
    named_again = client.post(
        "/api/feedback",
        json={
            "run_id": second["run_id"],
            "rating": 3,
            "tester_id": "pilot",
            "task_completed": True,
        },
    )
    assert named_again.status_code == 201

    summary = client.get("/api/feedback/summary").get_json()
    assert summary["feedback_count"] == 3
    assert summary["average_rating"] == 3.0
    assert summary["task_success_rate"] == 0.667
    assert [row["tester_id"] for row in summary["by_tester"]] == ["pilot", "anonymous"]
    assert summary["by_tester"][0]["submissions"] == 2
    assert summary["by_tester"][0]["average_rating"] == 2.0
    assert summary["by_tester"][0]["task_success_rate"] == 0.5
    assert summary["by_tester"][1]["submissions"] == 1
    assert summary["by_tester"][1]["average_rating"] == 5.0
    assert summary["by_tester"][1]["task_success_rate"] == 1.0


def test_limits_missing_runs_and_empty_stability(client):
    missing = client.get("/api/runs/does-not-exist")
    assert missing.status_code == 404
    assert missing.get_json() == {"error": "Run not found."}

    assert client.get("/api/runs").get_json() == {"runs": []}
    assert client.get("/api/runs/detailed").get_json() == {"runs": []}

    catalog = client.get("/api/datasets")
    assert catalog.status_code == 200
    assert catalog.get_json()["datasets"][0]["id"] == "minimal-baseline"

    empty_stability = client.get("/api/analytics/stability").get_json()
    assert empty_stability == {
        "run_count": 0,
        "scenario_metrics": [],
        "overall_primary_score_mean": 0.0,
        "overall_primary_score_stddev": 0.0,
    }

    cases = (
        ("/api/runs?limit=0", "limit must be between 1 and 100."),
        ("/api/runs?limit=101", "limit must be between 1 and 100."),
        ("/api/runs/detailed?limit=0", "limit must be between 1 and 500."),
        ("/api/runs/detailed?limit=501", "limit must be between 1 and 500."),
        ("/api/analytics/stability?limit=0", "limit must be between 1 and 1000."),
        ("/api/analytics/stability?limit=1001", "limit must be between 1 and 1000."),
    )
    for path, message in cases:
        response = client.get(path)
        assert response.status_code == 400
        assert response.get_json() == {"error": message}

    # Flask returns the default when int conversion fails, so these are not 400s.
    assert client.get("/api/runs?limit=abc").status_code == 200
    assert client.get("/api/runs/detailed?limit=abc").status_code == 200
    assert client.get("/api/analytics/stability?limit=abc").status_code == 200

    assert client.get("/api/runs?limit=1").status_code == 200
    assert client.get("/api/runs?limit=100").status_code == 200
    assert client.get("/api/runs/detailed?limit=500").status_code == 200
    assert client.get("/api/analytics/stability?limit=1000").status_code == 200
