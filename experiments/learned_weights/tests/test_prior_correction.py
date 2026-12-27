"""No-signal check of the pooled logistic scores (Keyne's check, comment on PR #177), as a test.

Random distances carry no information about who is who, so any ranking of them should give AUC 0.5. The
fold-pair models are fitted on training sets with different shares of genuine pairs, so their intercepts
differ; pooled without correction, those intercepts alone push the AUC below 0.5. With each model's
training log odds taken out of its logit, the AUC comes back to 0.5.

Fixed before running (run.py docstring, "null test"): 40 players x 4 maps, folds by run.py's rule, pairs
by tf.sample_pairs, every distance N(0, 1), seeds 0 to 19, corrected mean AUC within 0.03 of 0.5,
uncorrected mean AUC below 0.45.
"""
import importlib.util
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

RUN = Path(__file__).resolve().parents[1] / "run.py"
_spec = importlib.util.spec_from_file_location("learned_weights_run", RUN)
lw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lw)
tf = lw.tf

PLAYERS, MAPS, SEEDS, TOLERANCE, BIASED_BELOW = 40, 4, range(20), 0.03, 0.45


def _no_signal(seed: int):
    """40 players with 4 maps each, 10 players per demo, 2 demos per match; random distances only."""
    rng = np.random.default_rng(seed)
    player = np.repeat(np.arange(PLAYERS), MAPS)
    demo = np.tile(np.arange(MAPS), PLAYERS) * (PLAYERS // 10) + player // 10
    obs = pd.DataFrame({"player": player, "demo": demo, "match": demo // 2})
    fold = (np.random.default_rng([seed, 1]).permutation(PLAYERS) % tf.FOLDS)[player]
    pairs = tf.sample_pairs(obs, rng, cross_match=False)
    groups = [tf.BASELINE, *tf.TICK_GROUPS]
    dist = pd.DataFrame({g: rng.normal(size=len(pairs)) for g in groups})
    for size in range(1, tf.FOLDS):
        for excluded in itertools.combinations(range(tf.FOLDS), size):
            dist[tf.held_out(excluded)] = rng.normal(size=len(pairs))
    return pairs, dist, fold


def _auc(score: np.ndarray, same: np.ndarray) -> float:
    return tf.Ranked(-score, same).metrics(np.ones(len(score)))[0]


def _mean_aucs() -> dict[str, float]:
    found = {"raw": [], "uncorrected": [], "corrected": []}
    label = next(iter(lw.MODELS))
    for seed in SEEDS:
        pairs, dist, fold = _no_signal(seed)
        same = pairs["same"].to_numpy(bool)
        found["raw"].append(_auc(dist[tf.BASELINE].to_numpy(), same))
        for key, correct in (("uncorrected", False), ("corrected", True)):
            scores, _, _ = lw.fold_scores(dist, pairs, pairs, dist, fold, prior_correction=correct)
            found[key].append(_auc(scores[label].to_numpy(), same))
    return {key: float(np.mean(values)) for key, values in found.items()}


def test_pooled_logistic_scores_carry_no_signal_once_the_prior_is_taken_out():
    means = _mean_aucs()
    print(means)  # shown with pytest -s
    assert abs(means["raw"] - 0.5) < TOLERANCE  # the random distances themselves carry no signal
    assert means["uncorrected"] < BIASED_BELOW  # the intercepts alone bias the pooled ranking
    assert abs(means["corrected"] - 0.5) < TOLERANCE


def test_the_correction_is_one_shift_per_model():
    pairs, dist, fold = _no_signal(0)
    plain, weights, limits = lw.fold_scores(dist, pairs, pairs, dist, fold)
    fixed, weights_c, limits_c = lw.fold_scores(dist, pairs, pairs, dist, fold, prior_correction=True)
    pair_folds = np.sort(np.c_[fold[pairs["a"]], fold[pairs["b"]]], axis=1)
    label = next(iter(lw.MODELS))
    for fa, fb in {tuple(x) for x in pair_folds.tolist()}:
        rows = (pair_folds == [fa, fb]).all(axis=1)
        p = 1 - plain.loc[rows, label].to_numpy()
        logit = np.log(p / (1 - p))
        shift = -fixed.loc[rows, label].to_numpy() - logit  # minus the training log odds, the same for all
        assert np.allclose(shift, shift[0])
        # within one model the order is unchanged, so its threshold flags the same pairs
        flagged = plain.loc[rows, label] > limits.loc[rows, label]
        flagged_c = fixed.loc[rows, label] > limits_c.loc[rows, label]
        assert flagged.equals(flagged_c)
    # the fitted models are the same: only the corrected intercept is added
    for w, wc in zip(weights, weights_c, strict=True):
        assert {k: v for k, v in wc.items() if k not in ("train_log_odds", "intercept_corrected")} == w
        assert np.isclose(wc["intercept_corrected"], w["intercept"] - wc["train_log_odds"])
