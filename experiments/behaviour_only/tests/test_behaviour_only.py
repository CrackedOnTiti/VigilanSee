"""experiments/behaviour_only/run.py: the set definitions only (no data needed)."""
import importlib.util
from pathlib import Path

RUN = Path(__file__).resolve().parents[1] / "run.py"
_spec = importlib.util.spec_from_file_location("behaviour_only_run", RUN)
b = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(b)


def test_the_behaviour_sets_hold_no_config_group():
    behaviour = [label for label in b.SETS if label.startswith("habits ") or label == "habits"]
    assert len(behaviour) == 5
    for label in behaviour:
        assert b.kind(b.SETS[label]) == "behaviour", label
        assert not {"jump", b.BASELINE} & set(b.SETS[label])


def test_the_reference_sets_are_the_tick_features_ones():
    assert b.SETS[b.BASELINE] == b.tf.FEATURE_SETS[b.BASELINE]
    assert b.SETS[b.BEST] == b.tf.FEATURE_SETS[b.BEST]
    assert b.kind(b.SETS[b.BEST]) == "config + behaviour"
