"""The constant-population selection of experiments/profile_size_threshold/run.py, on synthetic data only."""
import importlib.util
from pathlib import Path

import numpy as np

RUN = Path(__file__).resolve().parents[1] / "run.py"
_spec = importlib.util.spec_from_file_location("profile_size_threshold_run", RUN)
ps = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ps)


def _data():
    """Player 0: 2 maps in m0 and 3 in m1. Player 1: 2 in m0 and 3 in m2. Player 2: 3 maps in m0 only.
    Player 3: 2 in m1 and 1 in m2."""
    player = np.array([0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 2, 2, 2, 3, 3, 3])
    match = np.array(["m0", "m0", "m1", "m1", "m1", "m0", "m0", "m2", "m2", "m2", "m0", "m0", "m0",
                      "m1", "m1", "m2"])
    return player, match


def test_eligible_maps_follow_the_variant_and_never_hold_the_query():
    player, match = _data()
    assert ps.eligible(0, 0, player, match, "all").tolist() == [1, 2, 3, 4]
    assert ps.eligible(0, 0, player, match, "cross-match").tolist() == [2, 3, 4]
    assert ps.eligible(2, 0, player, match, "cross-match").tolist() == [0, 1]
    assert ps.eligible(13, 0, player, match, "cross-match").tolist() == [0, 1]  # player 0 outside m1


def test_scored_games_and_largest_k():
    player, match = _data()
    # cross-match, k = 3: only the m0 maps of players 0 and 1 have 3 own maps in another match
    assert ps.scored_games(player, match, "cross-match", 3).tolist() == [0, 1, 5, 6]
    assert ps.largest_k(player, match, "cross-match", minimum=4) == 3
    assert ps.largest_k(player, match, "cross-match", minimum=5) == 2
    assert ps.largest_k(player, match, "all", minimum=10) == 4
    assert ps.largest_k(player, match, "all", minimum=100) == 0


def test_population_is_the_same_trials_for_every_k_and_only_selected_players():
    player, match = _data()
    pop = ps.population(player, match, "cross-match", 3)
    assert set(pop["query"]) == {0, 1, 5, 6}
    assert set(pop["candidate"]) == {0, 1}  # players 2 and 3 have no scored game: never candidates
    assert pop["same"].sum() == 4
    # impostor: player 1 against a m0 map of player 0 has 3 maps outside m0, so it is kept
    assert len(pop) == 8
    for q, c in zip(pop["query"], pop["candidate"], strict=True):
        assert len(ps.eligible(q, c, player, match, "cross-match")) >= 3
    # the trials depend on kmax only: there is no k argument to change them
    assert pop.equals(ps.population(player, match, "cross-match", 3))


def test_an_impostor_without_enough_eligible_maps_is_left_out():
    player, match = _data()
    pop = ps.population(player, match, "all", 2)
    # player 3 has 3 maps, so 2 others for its own games, and is selected; against player 3's games every
    # other selected player has at least 2 maps
    assert 3 in set(pop["candidate"])
    small = ps.population(player, match, "cross-match", 2)
    # player 2 has no map outside m0, so no scored game; against m1 games player 3 keeps 1 map (m2): out
    assert 2 not in set(small["candidate"])
    rows = small[(small["candidate"] == 3) & (match[small["query"]] == "m1")]
    assert rows.empty


def test_profiles_are_nested_and_fixed():
    player, match = _data()
    maps = ps.eligible(0, 0, player, match, "all")
    first = ps.order(0, 0, maps, "all")
    assert first.tolist() == ps.order(0, 0, maps, "all").tolist()
    assert sorted(first.tolist()) == maps.tolist()
    for k in range(1, len(maps)):
        assert set(first[:k]) <= set(first[:k + 1])


def test_scores_use_the_same_trials_at_every_k_and_references_skip_the_trial_folds():
    player, match = _data()
    fold = player % 2
    n = len(player)
    held = np.where(player[:, None] == player[None, :], 1.0, 3.0)
    np.fill_diagonal(held, np.nan)
    train = {}
    for fa in range(2):
        for fb in range(fa, 2):
            g = np.where(player[:, None] == player[None, :], 1.0, np.nan)
            out = np.isin(fold, [fa, fb])
            g[out, :] = g[:, out] = np.nan
            train[(fa, fb)] = g
    p = ps.Profiles(player, match, fold, held=held, train=train, variant="all", kmax=2)
    rows = len(p.trials)
    for k in (1, 2):
        assert len(p.distance(k)) == rows
        score, _ = p.typicality(k)
        assert len(score) == rows
    # a reference for folds (0, 1) holds nobody; for (0, 0) only players of fold 1
    assert len(p.reference(1, (0, 1))) == 0
    kept = p.genuine[[p.fold_of[c] == 1 for c in p.genuine["candidate"]]]
    assert len(p.reference(1, (0, 0))) == len(kept)
    assert n == 16
