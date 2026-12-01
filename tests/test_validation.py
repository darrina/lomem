import pytest

from lomem.validation import (
    RunInputs,
    ValidationError,
    validate_batch_payload,
    validate_compare_payload,
    validate_feedback_payload,
    validate_feedback_v2_payload,
    validate_persistence_import_payload,
    validate_run_inputs,
    validate_run_payload,
)


INDEX = {
    "minimal-baseline": {
        "scenarios": {
            "alpha-stability": {},
            "beta-stress": {},
        }
    }
}

VALID_INPUTS = {
    "memory_load": 42,
    "signal_strength": 77,
    "noise_level": 18,
    "adaptation_bias": 0.2,
}


def _bundle(**overrides):
    bundle = {
        "format": "lomem-persistence-bundle",
        "version": 1,
        "data": {"runs": [], "events": [], "feedback": []},
    }
    bundle.update(overrides)
    return bundle


def _errors(func, *args):
    with pytest.raises(ValidationError) as caught:
        func(*args)
    return caught.value


def test_run_inputs_accept_boundaries_and_coerce_to_float():
    result = validate_run_inputs(
        {
            "memory_load": 0,
            "signal_strength": 100,
            "noise_level": 50.5,
            "adaptation_bias": -1,
        }
    )

    assert result == RunInputs(
        memory_load=0.0,
        signal_strength=100.0,
        noise_level=50.5,
        adaptation_bias=-1.0,
    )
    assert validate_run_inputs(
        {
            "memory_load": 100,
            "signal_strength": 0,
            "noise_level": 100.0,
            "adaptation_bias": 1.0,
        }
    ) == RunInputs(100.0, 0.0, 100.0, 1.0)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("memory_load", -0.1, "Must be between 0 and 100."),
        ("memory_load", 100.1, "Must be between 0 and 100."),
        ("signal_strength", -1, "Must be between 0 and 100."),
        ("signal_strength", 101, "Must be between 0 and 100."),
        ("noise_level", -0.01, "Must be between 0 and 100."),
        ("noise_level", 100.01, "Must be between 0 and 100."),
        ("adaptation_bias", -1.01, "Must be between -1.0 and 1.0."),
        ("adaptation_bias", 1.01, "Must be between -1.0 and 1.0."),
    ],
)
def test_run_inputs_reject_out_of_range_values(field, value, message):
    payload = dict(VALID_INPUTS)
    payload[field] = value
    err = _errors(validate_run_inputs, payload)

    assert err.message == "Input validation failed."
    assert err.errors == {field: message}


@pytest.mark.parametrize("field", ["memory_load", "signal_strength", "noise_level", "adaptation_bias"])
@pytest.mark.parametrize("value", ["10", None, [10], {"value": 10}])
def test_run_inputs_reject_non_numbers(field, value):
    payload = dict(VALID_INPUTS)
    payload[field] = value
    err = _errors(validate_run_inputs, payload)

    assert err.errors == {field: "Must be a number."}


def test_run_inputs_reject_booleans():
    payload = dict(VALID_INPUTS)
    payload["memory_load"] = True
    payload["adaptation_bias"] = False
    err = _errors(validate_run_inputs, payload)

    assert err.errors == {"memory_load": "Must be a number."}


def test_run_inputs_report_the_first_missing_field_only():
    err = _errors(validate_run_inputs, {"signal_strength": 1})

    assert err.errors == {"memory_load": "This field is required."}

    err = _errors(
        validate_run_inputs,
        {"memory_load": 1, "signal_strength": 1, "noise_level": 1},
    )
    assert err.errors == {"adaptation_bias": "This field is required."}


def test_run_payload_rejects_missing_or_non_object_bodies():
    for payload in (None, {}, [], "", 0):
        err = _errors(validate_run_payload, payload, INDEX)
        assert err.message == "Request body must be a JSON object."
        assert err.errors == {}

    for payload in ([1], "run", 4, True):
        err = _errors(validate_run_payload, payload, INDEX)
        assert err.message == "Request body must be a JSON object."
        assert err.errors == {}


def test_run_payload_collects_independent_field_errors():
    err = _errors(
        validate_run_payload,
        {
            "dataset_id": "  ",
            "scenario_id": "",
            "inputs": ["not", "an", "object"],
        },
        INDEX,
    )

    assert err.message == "Input validation failed."
    assert err.errors == {
        "dataset_id": "dataset_id is required.",
        "scenario_id": "scenario_id is required.",
        "inputs": "inputs must be an object.",
    }


def test_run_payload_unknown_ids_and_wrong_types():
    unknown_dataset = _errors(
        validate_run_payload,
        {"dataset_id": "nope", "scenario_id": "also-nope", "inputs": {}},
        INDEX,
    )
    assert unknown_dataset.errors == {"dataset_id": "Unknown dataset_id."}

    wrong_types = _errors(
        validate_run_payload,
        {"dataset_id": 12, "scenario_id": None, "inputs": "10,20"},
        INDEX,
    )
    assert wrong_types.errors == {
        "dataset_id": "dataset_id is required.",
        "scenario_id": "scenario_id is required.",
        "inputs": "inputs must be an object.",
    }

    unknown_scenario = _errors(
        validate_run_payload,
        {
            "dataset_id": "minimal-baseline",
            "scenario_id": "gamma",
            "inputs": VALID_INPUTS,
        },
        INDEX,
    )
    assert unknown_scenario.errors == {"scenario_id": "Unknown scenario_id for dataset."}


def test_run_payload_normalizes_a_valid_request():
    dataset_id, scenario_id, inputs = validate_run_payload(
        {
            "dataset_id": "minimal-baseline",
            "scenario_id": "beta-stress",
            "inputs": VALID_INPUTS,
            "ignored": True,
        },
        INDEX,
    )

    assert dataset_id == "minimal-baseline"
    assert scenario_id == "beta-stress"
    assert inputs == RunInputs(42.0, 77.0, 18.0, 0.2)


def test_run_payload_delegates_numeric_checks():
    err = _errors(
        validate_run_payload,
        {
            "dataset_id": "minimal-baseline",
            "scenario_id": "alpha-stability",
            "inputs": {"signal_strength": 10, "noise_level": 10, "adaptation_bias": 0},
        },
        INDEX,
    )

    assert err.errors == {"memory_load": "This field is required."}


def test_legacy_feedback_payload_does_not_require_v2_fields():
    # The live feedback route uses validate_feedback_v2_payload. This older
    # helper remains callable and still accepts a rating without tester fields.
    assert validate_feedback_payload(
        {"run_id": "run-1", "rating": 5, "comment": "ok"}
    ) == ("run-1", 5, "ok")
    assert validate_feedback_payload({"run_id": "run-1", "rating": 1}) == ("run-1", 1, "")

    err = _errors(validate_feedback_payload, {"run_id": "  ", "rating": True, "comment": 3})
    assert err.message == "Feedback validation failed."
    assert err.errors["run_id"] == "run_id is required."
    assert err.errors["rating"] == "rating must be an integer between 1 and 5."
    assert err.errors["comment"] == "comment must be a string."


def test_feedback_v2_accepts_bounds_and_defaults():
    assert validate_feedback_v2_payload(
        {
            "run_id": "run-1",
            "rating": 1,
            "tester_id": "  pilot  ",
            "task_completed": False,
        }
    ) == ("run-1", 1, "", "pilot", False)

    long_comment = "x" * 1000
    assert validate_feedback_v2_payload(
        {
            "run_id": "  run-1  ",
            "rating": 5,
            "comment": long_comment,
            "tester_id": "t" * 128,
            "task_completed": True,
        }
    ) == ("  run-1  ", 5, long_comment, "t" * 128, True)


def test_feedback_v2_collects_field_errors():
    err = _errors(
        validate_feedback_v2_payload,
        {
            "rating": 0,
            "comment": None,
            "tester_id": "   ",
            "task_completed": "yes",
        },
    )

    assert err.message == "Feedback validation failed."
    assert err.errors == {
        "run_id": "run_id is required.",
        "rating": "rating must be an integer between 1 and 5.",
        "comment": "comment must be a string.",
        "tester_id": "tester_id must be a non-empty string.",
        "task_completed": "task_completed must be a boolean.",
    }


@pytest.mark.parametrize(
    ("payload", "field", "message"),
    [
        ({"run_id": 7, "rating": 3, "task_completed": True}, "run_id", "run_id is required."),
        (
            {"run_id": "run-1", "rating": 6, "task_completed": True},
            "rating",
            "rating must be an integer between 1 and 5.",
        ),
        (
            {"run_id": "run-1", "rating": True, "task_completed": True},
            "rating",
            "rating must be an integer between 1 and 5.",
        ),
        (
            {"run_id": "run-1", "rating": 1.5, "task_completed": False},
            "rating",
            "rating must be an integer between 1 and 5.",
        ),
        (
            {"run_id": "run-1", "rating": "4", "task_completed": False},
            "rating",
            "rating must be an integer between 1 and 5.",
        ),
        (
            {"run_id": "run-1", "rating": 4, "comment": "x" * 1001, "task_completed": False},
            "comment",
            "comment must be at most 1000 characters.",
        ),
        (
            {"run_id": "run-1", "rating": 4, "tester_id": "t" * 129, "task_completed": False},
            "tester_id",
            "tester_id must be at most 128 characters.",
        ),
        (
            {"run_id": "run-1", "rating": 4, "tester_id": 5, "task_completed": False},
            "tester_id",
            "tester_id must be a non-empty string.",
        ),
        (
            {"run_id": "run-1", "rating": 4, "task_completed": 1},
            "task_completed",
            "task_completed must be a boolean.",
        ),
        (
            {"run_id": "run-1", "rating": 4, "task_completed": "true"},
            "task_completed",
            "task_completed must be a boolean.",
        ),
    ],
)
def test_feedback_v2_rejects_bad_fields(payload, field, message):
    err = _errors(validate_feedback_v2_payload, payload)
    assert err.errors[field] == message


def test_feedback_payloads_reject_non_objects():
    for func in (validate_feedback_payload, validate_feedback_v2_payload):
        for payload in (None, {}, [1], "feedback"):
            err = _errors(func, payload)
            assert err.message == "Request body must be a JSON object."
            assert err.errors == {}


def test_compare_payload_accepts_two_to_five_unique_ids_and_strips_them():
    assert validate_compare_payload({"run_ids": [" a ", "b"]}) == ["a", "b"]
    assert validate_compare_payload({"run_ids": ["a", "b", "c", "d", "e"]}) == [
        "a",
        "b",
        "c",
        "d",
        "e",
    ]


def test_compare_payload_rejects_bad_collections():
    missing = _errors(validate_compare_payload, {"other": 1})
    assert missing.errors == {"run_ids": "run_ids must be an array."}

    too_few = _errors(validate_compare_payload, {"run_ids": ["only-one"]})
    assert too_few.errors == {"run_ids": "run_ids must include at least two run identifiers."}

    too_many = _errors(validate_compare_payload, {"run_ids": ["a", "b", "c", "d", "e", "f"]})
    assert too_many.errors == {"run_ids": "run_ids must include at most five run identifiers."}

    blank = _errors(validate_compare_payload, {"run_ids": ["ok", "   "]})
    assert blank.errors == {"run_ids[1]": "Each run_id must be a non-empty string."}

    numbers = _errors(validate_compare_payload, {"run_ids": [1, 1]})
    assert numbers.errors == {
        "run_ids[0]": "Each run_id must be a non-empty string.",
        "run_ids[1]": "Each run_id must be a non-empty string.",
        "run_ids_unique": "run_ids must be unique.",
    }

    duplicates_and_length = _errors(
        validate_compare_payload,
        {"run_ids": ["same", "same", "same", "same", "same", "same"]},
    )
    assert duplicates_and_length.errors["run_ids"] == "run_ids must include at most five run identifiers."
    assert duplicates_and_length.errors["run_ids_unique"] == "run_ids must be unique."


def test_compare_payload_rejects_unhashable_ids_without_raising():
    one_object = _errors(validate_compare_payload, {"run_ids": [{}]})
    assert one_object.errors == {"run_ids": "run_ids must include at least two run identifiers."}

    two_objects = _errors(validate_compare_payload, {"run_ids": [{}, {}]})
    assert two_objects.errors == {
        "run_ids[0]": "Each run_id must be a non-empty string.",
        "run_ids[1]": "Each run_id must be a non-empty string.",
    }


def test_compare_payload_rejects_non_objects():
    err = _errors(validate_compare_payload, ["run-a", "run-b"])
    assert err.message == "Request body must be a JSON object."
    assert err.errors == {}


def test_batch_payload_defaults_label_and_normalizes_variants():
    dataset_id, scenario_id, label, variants = validate_batch_payload(
        {
            "dataset_id": "minimal-baseline",
            "scenario_id": "alpha-stability",
            "label": "  sweep  ",
            "variants": [VALID_INPUTS, dict(VALID_INPUTS, memory_load=0)],
        },
        INDEX,
    )

    assert (dataset_id, scenario_id, label) == ("minimal-baseline", "alpha-stability", "sweep")
    assert variants == [RunInputs(42.0, 77.0, 18.0, 0.2), RunInputs(0.0, 77.0, 18.0, 0.2)]

    _, _, default_label, _ = validate_batch_payload(
        {
            "dataset_id": "minimal-baseline",
            "scenario_id": "alpha-stability",
            "variants": [VALID_INPUTS, VALID_INPUTS],
        },
        INDEX,
    )
    assert default_label == "batch-experiment"


def test_batch_payload_collects_top_level_errors_before_variants():
    err = _errors(
        validate_batch_payload,
        {
            "dataset_id": "nope",
            "scenario_id": "",
            "label": "",
            "variants": [{}] * 51,
        },
        INDEX,
    )

    assert err.message == "Batch validation failed."
    assert err.errors == {
        "dataset_id": "Unknown dataset_id.",
        "scenario_id": "scenario_id is required.",
        "label": "label must be a non-empty string.",
        "variants": "variants must include at most 50 input variants.",
    }


@pytest.mark.parametrize(
    ("payload", "errors"),
    [
        (
            {
                "dataset_id": "minimal-baseline",
                "scenario_id": "alpha-stability",
                "variants": [VALID_INPUTS],
            },
            {"variants": "variants must include at least two input variants."},
        ),
        (
            {
                "dataset_id": "minimal-baseline",
                "scenario_id": "alpha-stability",
                "label": "l" * 129,
                "variants": [VALID_INPUTS, VALID_INPUTS],
            },
            {"label": "label must be at most 128 characters."},
        ),
        (
            {
                "dataset_id": "minimal-baseline",
                "scenario_id": "alpha-stability",
                "label": None,
                "variants": "nope",
            },
            {
                "label": "label must be a non-empty string.",
                "variants": "variants must be an array.",
            },
        ),
    ],
)
def test_batch_payload_rejects_bad_label_and_variant_lists(payload, errors):
    err = _errors(validate_batch_payload, payload, INDEX)
    assert err.errors == errors


def test_batch_payload_reports_the_first_bad_variant():
    not_object = _errors(
        validate_batch_payload,
        {
            "dataset_id": "minimal-baseline",
            "scenario_id": "alpha-stability",
            "variants": [VALID_INPUTS, ["nope"]],
        },
        INDEX,
    )
    assert not_object.errors == {"variants[1]": "Each variant must be an object."}

    nested = _errors(
        validate_batch_payload,
        {
            "dataset_id": "minimal-baseline",
            "scenario_id": "alpha-stability",
            "variants": [
                VALID_INPUTS,
                {
                    "memory_load": 10,
                    "signal_strength": "high",
                    "noise_level": 1,
                    "adaptation_bias": 0,
                },
            ],
        },
        INDEX,
    )
    assert nested.message == "Batch validation failed."
    assert nested.errors == {"variants[1].signal_strength": "Must be a number."}


def test_batch_payload_rejects_non_objects():
    err = _errors(validate_batch_payload, None, INDEX)
    assert err.message == "Request body must be a JSON object."


def test_import_payload_defaults_to_merge_and_accepts_replace():
    bundle = _bundle()
    mode, returned = validate_persistence_import_payload({"bundle": bundle})
    assert mode == "merge"
    assert returned == bundle

    mode, returned = validate_persistence_import_payload({"mode": "replace", "bundle": bundle})
    assert mode == "replace"
    assert returned == bundle


def test_import_payload_collects_bundle_errors():
    err = _errors(
        validate_persistence_import_payload,
        {
            "mode": "upsert",
            "bundle": {
                "format": "other",
                "data": {"runs": {}, "events": None},
            },
        },
    )

    assert err.message == "Persistence import validation failed."
    assert err.errors == {
        "mode": "mode must be merge or replace.",
        "bundle.format": "bundle.format must be lomem-persistence-bundle.",
        "bundle.data.runs": "bundle.data.runs must be an array.",
        "bundle.data.events": "bundle.data.events must be an array.",
        "bundle.data.feedback": "bundle.data.feedback must be an array.",
    }


@pytest.mark.parametrize("payload", [None, {}, [], "bundle", 1])
def test_import_payload_rejects_non_objects(payload):
    err = _errors(validate_persistence_import_payload, payload)
    assert err.message == "Request body must be a JSON object."
    assert err.errors == {}


@pytest.mark.parametrize(
    "payload",
    [
        {"mode": "merge", "bundle": []},
        {"mode": "merge", "bundle": {"format": "lomem-persistence-bundle", "data": []}},
        {"mode": None, "bundle": _bundle()},
        {"mode": "MERGE", "bundle": _bundle()},
    ],
)
def test_import_payload_rejects_malformed_requests(payload):
    err = _errors(validate_persistence_import_payload, payload)
    assert err.message == "Persistence import validation failed."
    assert err.errors
