import pytest

from lomem.engine import EngineResult, execute_validation
from lomem.validation import RunInputs


ALPHA = {"name": "Alpha Stability", "baseline_score": 0.62, "sensitivity": 1.15}
BETA = {"name": "Beta Stress", "baseline_score": 0.48, "sensitivity": 1.35}


def test_placeholder_engine_is_deterministic():
    inputs = RunInputs(
        memory_load=40,
        signal_strength=70,
        noise_level=20,
        adaptation_bias=0.1,
    )

    first = execute_validation(inputs, ALPHA)
    second = execute_validation(inputs, ALPHA)

    assert first == second


@pytest.mark.parametrize(
    ("scenario", "inputs", "expected"),
    [
        (
            ALPHA,
            RunInputs(memory_load=40, signal_strength=70, noise_level=20, adaptation_bias=0.1),
            EngineResult(
                primary_score=0.673425,
                confidence=0.85,
                delta_from_baseline=0.053425,
                summary="Scenario Alpha Stability produced score 0.673 (delta +0.053 vs baseline).",
                flags=["No risk flags triggered."],
                explainability={
                    "baseline_score": 0.62,
                    "normalized_signal": 0.5,
                    "load_factor": 0.8,
                    "bias_factor": 1.025,
                    "sensitivity": 1.15,
                },
            ),
        ),
        (
            BETA,
            RunInputs(memory_load=90, signal_strength=20, noise_level=80, adaptation_bias=-0.9),
            EngineResult(
                primary_score=0.083758,
                confidence=0.63,
                delta_from_baseline=-0.396242,
                summary="Scenario Beta Stress produced score 0.084 (delta -0.396 vs baseline).",
                flags=[
                    "Noise dominates signal.",
                    "High memory load dampens system responsiveness.",
                    "Adaptation bias is near boundary conditions.",
                ],
                explainability={
                    "baseline_score": 0.48,
                    "normalized_signal": -0.6,
                    "load_factor": 0.55,
                    "bias_factor": 0.775,
                    "sensitivity": 1.35,
                },
            ),
        ),
        (
            ALPHA,
            RunInputs(memory_load=0, signal_strength=100, noise_level=0, adaptation_bias=1.0),
            EngineResult(
                primary_score=1.0,
                confidence=1.0,
                delta_from_baseline=0.38,
                summary="Scenario Alpha Stability produced score 1.000 (delta +0.380 vs baseline).",
                flags=["Adaptation bias is near boundary conditions."],
                explainability={
                    "baseline_score": 0.62,
                    "normalized_signal": 1.0,
                    "load_factor": 1.0,
                    "bias_factor": 1.25,
                    "sensitivity": 1.15,
                },
            ),
        ),
        (
            ALPHA,
            RunInputs(memory_load=85, signal_strength=50, noise_level=50, adaptation_bias=0.8),
            EngineResult(
                primary_score=0.4278,
                confidence=0.45,
                delta_from_baseline=-0.1922,
                summary="Scenario Alpha Stability produced score 0.428 (delta -0.192 vs baseline).",
                flags=["No risk flags triggered."],
                explainability={
                    "baseline_score": 0.62,
                    "normalized_signal": 0.0,
                    "load_factor": 0.575,
                    "bias_factor": 1.2,
                    "sensitivity": 1.15,
                },
            ),
        ),
        (
            ALPHA,
            RunInputs(memory_load=85.1, signal_strength=50, noise_level=50.1, adaptation_bias=0.800001),
            EngineResult(
                primary_score=0.427151,
                confidence=0.4503,
                delta_from_baseline=-0.192849,
                summary="Scenario Alpha Stability produced score 0.427 (delta -0.193 vs baseline).",
                flags=[
                    "Noise dominates signal.",
                    "High memory load dampens system responsiveness.",
                    "Adaptation bias is near boundary conditions.",
                ],
                explainability={
                    "baseline_score": 0.62,
                    "normalized_signal": -0.001,
                    "load_factor": 0.5745,
                    "bias_factor": 1.2,
                    "sensitivity": 1.15,
                },
            ),
        ),
        (
            ALPHA,
            RunInputs(memory_load=70, signal_strength=10, noise_level=10, adaptation_bias=0),
            EngineResult(
                primary_score=0.403,
                confidence=0.45,
                delta_from_baseline=-0.217,
                summary="Scenario Alpha Stability produced score 0.403 (delta -0.217 vs baseline).",
                flags=["No risk flags triggered."],
                explainability={
                    "baseline_score": 0.62,
                    "normalized_signal": 0.0,
                    "load_factor": 0.65,
                    "bias_factor": 1.0,
                    "sensitivity": 1.15,
                },
            ),
        ),
        (
            {"name": "Floor", "baseline_score": 0.0, "sensitivity": 2.0},
            RunInputs(memory_load=0, signal_strength=0, noise_level=100, adaptation_bias=0),
            EngineResult(
                primary_score=0.0,
                confidence=1.0,
                delta_from_baseline=0.0,
                summary="Scenario Floor produced score 0.000 (delta +0.000 vs baseline).",
                flags=["Noise dominates signal."],
                explainability={
                    "baseline_score": 0.0,
                    "normalized_signal": -1.0,
                    "load_factor": 1.0,
                    "bias_factor": 1.0,
                    "sensitivity": 2.0,
                },
            ),
        ),
    ],
)
def test_placeholder_v1_pins_scores_and_flags(scenario, inputs, expected):
    assert execute_validation(inputs, scenario) == expected
