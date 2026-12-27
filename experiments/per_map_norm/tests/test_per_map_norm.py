"""experiments/per_map_norm/run.py on synthetic data only."""
import importlib.util
from pathlib import Path

import numpy as np

RUN = Path(__file__).resolve().parents[1] / "run.py"
_spec = importlib.util.spec_from_file_location("per_map_norm_run", RUN)
pm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pm)


def _reference():
    rng = np.random.default_rng(0)
    vectors = rng.dirichlet(np.ones(4), size=8)
    maps = np.array(["a", "a", "a", "a", "b", "b", "b", "b"])
    return vectors, maps


def test_each_observation_is_scored_against_its_own_maps_training_players():
    vectors, maps = _reference()
    train = np.array([1, 1, 1, 0, 1, 1, 1, 0], bool)
    z, usable = pm.MapReference(vectors, maps).fit(train)
    ref = vectors[:3]
    expected = (vectors[3] - ref.mean(axis=0)) / ref.std(axis=0, ddof=1)
    assert np.allclose(z[3], expected)
    assert usable.all()


def test_a_held_out_players_vector_does_not_move_the_reference():
    vectors, maps = _reference()
    train = np.array([1, 1, 1, 0, 1, 1, 1, 0], bool)
    a, b = np.array([3]), np.array([7])
    before = pm.MapReference(vectors, maps).distances(a, b, train)
    changed = vectors.copy()
    changed[7] = [0.97, 0.01, 0.01, 0.01]  # a test player: only its own z-score may change
    other = np.array([0])
    assert pm.MapReference(changed, maps).distances(other, np.array([1]), train) == \
        pm.MapReference(vectors, maps).distances(other, np.array([1]), train)
    assert pm.MapReference(changed, maps).distances(a, b, train) != before


def test_a_map_without_two_training_observations_gives_no_distance():
    vectors, maps = _reference()
    train = np.array([1, 0, 0, 0, 1, 1, 1, 0], bool)
    d = pm.MapReference(vectors, maps).distances(np.array([0, 4]), np.array([5, 6]), train)
    assert np.isnan(d[0]) and np.isfinite(d[1])


def test_every_per_map_and_pooled_set_has_its_unnormalised_twin():
    for label, members in pm.SETS.items():
        if label.endswith(("[per map]", "[pooled]")):
            twin = pm.SETS[label.rsplit(" [", 1)[0]]
            assert len(members) == len(twin)
            assert {g.split(" [")[0] for g in members} == set(twin)
