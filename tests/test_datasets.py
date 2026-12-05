from pathlib import Path

import pytest

from lomem.datasets import build_index, load_catalog


def test_load_catalog_and_index_scenarios(tmp_path):
    path = tmp_path / "catalog.json"
    path.write_text(
        '{"datasets": [{"id": "demo", "scenarios": [{"id": "one", "name": "One"}]}]}',
        encoding="utf-8",
    )

    catalog = load_catalog(str(path))
    index = build_index(catalog)

    assert index["demo"]["scenarios"]["one"]["name"] == "One"
    assert index["demo"]["dataset"]["id"] == "demo"


@pytest.mark.parametrize("payload", ["{}", '{"datasets": "nope"}', '{"datasets": {}}'])
def test_load_catalog_rejects_a_missing_dataset_list(tmp_path, payload):
    path = tmp_path / "catalog.json"
    path.write_text(payload, encoding="utf-8")

    with pytest.raises(ValueError, match="Invalid dataset catalog: expected a datasets list"):
        load_catalog(str(path))


def test_packaged_scenario_catalog_indexes_both_scenarios():
    catalog_path = Path(__file__).resolve().parents[1] / "src" / "lomem" / "data" / "scenarios.json"
    index = build_index(load_catalog(str(catalog_path)))

    scenarios = index["minimal-baseline"]["scenarios"]
    assert set(scenarios) == {"alpha-stability", "beta-stress"}
    assert scenarios["alpha-stability"]["baseline_score"] == 0.62
    assert scenarios["beta-stress"]["sensitivity"] == 1.35
