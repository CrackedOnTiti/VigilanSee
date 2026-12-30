# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "scikit-learn==1.10.0"]
# ///
"""Learned weights over the group distances: a logistic model instead of the equal-weight mean.

Every combined set in experiments/tick_features/ is the plain mean of its standardised group distances, so
a weak group weighs as much as a strong one. A logistic model on the same standardised distances learns
one weight per group and gives a probability that the two maps are the same player.

Fixed before any result was seen:
  inputs     the standardised group distances of the tick-features pipeline: habits,buy, jump, movement,
             inspect, pitch. routes is left out: it only exists for two maps with the same map name.
  missing    a group distance that is missing (NaN) enters as 0 plus a missing indicator for that group,
             one indicator per group.
  model      scikit-learn LogisticRegression, L2, C = 1.0 (alpha = 1 / C), lbfgs, no class weights,
             no search.
  fitting    one model per pair of folds (fa, fb) of the evaluated pairs, fitted on the reference pairs
             whose players are all outside fa and fb (tf.reference_distances: the same pairs and the same
             fold-disjoint habits,buy distances as the standardisation). The inputs are standardised with
             the mean / std of those training pairs. Training pairs: the test's own sampled pairs, and the
             'all' pairs for the transfer test (as the standardisation does).
  sets       habits,buy (baseline); the best set with equal weights; the logistic model on the best-set
             groups; the logistic model on the best-set groups plus pitch.
  metrics    as tick_features: AUC and detect@5% with identity-bootstrap 95% intervals, paired
             differences on the same draws, transfer ranks. The logistic score is 1 - probability.
  threshold  detect@5% picks its threshold on the pairs it scores. Here, for every set, the threshold is
             fitted with the model: the 95th percentile of the genuine training pairs' scores (5% false
             alarms on training pairs), then applied unchanged to the held-out pairs. Reported: the real
             false-alarm rate and detection on held-out pairs, with identity-bootstrap intervals.
  calibration  for the logistic models: Brier score (with its interval) and predicted vs observed rate
             of genuine pairs in 10 equal-width bins of the predicted probability, on held-out pairs.

Same data, pairs, folds, seeds and bootstrap draws as experiments/tick_features/run.py: this script
imports it and repeats its main() setup in the same order.

Prior correction (--prior-correction, default off), fixed before any corrected result was seen:
  why        each model is fitted on the reference pairs outside its own pair of folds. A pair of one fold
             (every genuine pair, some impostors) leaves one fold out; a pair of two folds (impostors only)
             leaves two out. So the share of genuine pairs differs between training sets, and so does each
             model's intercept. Pooling the scores of different models into one ranking then shifts it, even
             with no signal (found by Keyne, comment on PR #177).
  formula    corrected logit = the model's genuine-class logit (decision_function) minus the training log
             odds of that model, log(n_genuine / n_impostor) over its training pairs. Score = minus the
             corrected logit (smaller = more likely the same player). The training scores behind the
             fold-fitted threshold get the same correction. The models themselves are fitted exactly as
             without the correction.
  unchanged  pairs, seed-0 folds, the 1,000 player bootstrap draws (seed 0), models, sets and metrics.
  calibration  with the correction, the probability of every model is put on one common prior:
             sigmoid(corrected logit + L), L = log odds of the test's whole reference pair set (its own
             sampled pairs; the 'all' pairs for transfer). Brier score and the 10 bins as above.
  outputs    the corrected run writes new files only: {results,transfer_ranks,weights,thresholds,
             reliability}_prior.csv. weights_prior.csv adds each model's training log odds and its
             corrected intercept (intercept minus training log odds). The default run writes the published
             files and must keep them byte for byte.
  null test  tests/test_prior_correction.py: 40 synthetic players with 4 maps each, folds by the rule of
             run.py (default_rng([seed, 1]).permutation % 5), pairs by tf.sample_pairs (every genuine pair,
             9 impostors each, 25% same-demo), every group distance and held-out column drawn N(0, 1), no
             signal. Seeds 0 to 19. Pass: mean corrected AUC within 0.03 of 0.5, and mean uncorrected AUC
             below 0.45 (the bias). Expected run time: well under 30 s.

Usage (repo root, after experiments/tick_features/run.py has built its cache):
  uv run experiments/learned_weights/run.py [--resamples 1000] [--prior-correction]
Writes experiments/learned_weights/{results,transfer_ranks,weights,thresholds,reliability}.csv, or the
*_prior.csv files with --prior-correction.
"""
import argparse
import importlib.util
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("tick_features_run", HERE.parent / "tick_features" / "run.py")
tf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tf)

BASELINE, BEST = tf.BASELINE, "habits,buy + jump + movement + inspect"
C = 1.0
MODELS = {"logistic, best-set groups": tf.FEATURE_SETS[BEST],
          "logistic, best set + pitch": [*tf.FEATURE_SETS[BEST], "pitch"]}
SETS = [BASELINE, f"{BEST} (equal weights)", *MODELS]
BINS = np.linspace(0, 1, 11)  # reliability bins of the predicted probability


def design(z: pd.DataFrame, groups: list[str]) -> np.ndarray:
    """Model inputs: each group's standardised distance (0 where missing), then one missing indicator per
    group."""
    values = z[groups].to_numpy(float)
    missing = np.isnan(values)
    return np.c_[np.where(missing, 0.0, values), missing.astype(float)]


def feature_names(groups: list[str]) -> list[str]:
    return [*groups, *(f"{g} missing" for g in groups)]


def fit(x: np.ndarray, y: np.ndarray) -> LogisticRegression:
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # a convergence warning stops the run instead of passing silently
        # scikit-learn 1.10 takes the strength as alpha = 1 / C (same model as C, which is deprecated)
        return LogisticRegression(alpha=1 / C, max_iter=1000).fit(x, y)


def threshold(train_scores: np.ndarray, same: np.ndarray) -> float:
    """The score above which 5% of the genuine training pairs fall (they would be false alarms)."""
    genuine = train_scores[same & np.isfinite(train_scores)]
    return float(np.quantile(genuine, 1 - tf.FALSE_ALARMS)) if len(genuine) else np.nan


def fold_frames(dist: pd.DataFrame, pairs: pd.DataFrame, reference: pd.DataFrame, ref_dist: pd.DataFrame,
                fold: np.ndarray):
    """For every pair of folds (fa, fb) of the evaluated pairs: which evaluated pairs come from it, the
    labels and raw distances of its training pairs (reference pairs whose players are all outside fa and
    fb, tf.reference_distances), and the standardised distances of the evaluated and the training pairs,
    both in units of the training pairs' mean / std."""
    ref_folds = np.c_[fold[reference["a"]], fold[reference["b"]]]
    pair_folds = np.sort(np.c_[fold[pairs["a"]], fold[pairs["b"]]], axis=1)
    for fa, fb in sorted({tuple(x) for x in pair_folds.tolist()}):
        rows = (pair_folds == [fa, fb]).all(axis=1)
        ref = tf.reference_distances(ref_dist, ref_folds, fa, fb)
        y = reference.loc[ref.index, "same"].to_numpy(bool)
        mean, std = ref.mean(), ref.std()
        yield fa, fb, rows, y, ref, (dist.loc[rows, ref.columns] - mean) / std, (ref - mean) / std


def log_odds(y: np.ndarray) -> float:
    """log(n_genuine / n_impostor) of a set of training labels."""
    return float(np.log(y.sum() / (~y).sum()))


def model_scores(model: LogisticRegression, x: np.ndarray, prior: float | None) -> np.ndarray:
    """Score of a logistic model (smaller = more likely the same player): 1 - probability, or with the
    prior correction minus (genuine-class logit - training log odds `prior`)."""
    if prior is None:
        return 1 - model.predict_proba(x)[:, 1]
    return -(model.decision_function(x) - prior)


def fold_scores(dist: pd.DataFrame, pairs: pd.DataFrame, reference: pd.DataFrame, ref_dist: pd.DataFrame,
                fold: np.ndarray, *,
                prior_correction: bool = False) -> tuple[pd.DataFrame, list[dict], pd.DataFrame]:
    """Score of every set for every evaluated pair (smaller = more likely the same player), the weights of
    each fitted model, and each pair's threshold per set. Everything for a pair from folds (fa, fb) is
    fitted on reference pairs whose players are all outside fa and fb (fold_frames). With
    prior_correction, each logistic score has its model's training log odds taken out (docstring)."""
    scores = pd.DataFrame(np.nan, index=dist.index, columns=SETS)
    thresholds = scores.copy()
    weights = []
    for fa, fb, rows, y, ref, z_eval, z_train in fold_frames(dist, pairs, reference, ref_dist, fold):
        scores.loc[rows, BASELINE] = dist.loc[rows, BASELINE].to_numpy()
        thresholds.loc[rows, BASELINE] = threshold(ref[BASELINE].to_numpy(), y)
        scores.loc[rows, SETS[1]] = tf.set_distance(z_eval, tf.FEATURE_SETS[BEST])
        thresholds.loc[rows, SETS[1]] = threshold(tf.set_distance(z_train, tf.FEATURE_SETS[BEST]), y)
        prior = log_odds(y) if prior_correction else None
        for label, groups in MODELS.items():
            model = fit(design(z_train, groups), y)
            scores.loc[rows, label] = model_scores(model, design(z_eval, groups), prior)
            thresholds.loc[rows, label] = threshold(model_scores(model, design(z_train, groups), prior), y)
            weights.append({"fa": fa, "fb": fb, "model": label, "train_pairs": len(y),
                            "train_positives": int(y.sum()), "intercept": model.intercept_[0],
                            **dict(zip(feature_names(groups), model.coef_[0], strict=True))})
            if prior is not None:
                weights[-1] |= {"train_log_odds": prior, "intercept_corrected": model.intercept_[0] - prior}
    return scores, weights, thresholds


def weights_of(same: np.ndarray, pa: np.ndarray, pb: np.ndarray, draws: np.ndarray) -> np.ndarray:
    """One row of pair weights per bootstrap draw, as tf.replicates: a positive weighs m[a], a negative
    m[a] * m[b], negatives rescaled to the sample's ratio of negatives to positives."""
    w = draws[:, pa] * np.where(same, 1.0, draws[:, pb])
    ratio = (~same).sum() / max(same.sum(), 1)
    pos, neg = w[:, same].sum(axis=1, keepdims=True), w[:, ~same].sum(axis=1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        w[:, ~same] *= ratio * pos / neg
    return w


def fixed_threshold(score: np.ndarray, limit: np.ndarray, *, same: np.ndarray, pa: np.ndarray,
                    pb: np.ndarray, draws: np.ndarray) -> dict:
    """Real false-alarm rate (genuine held-out pairs above their fold's threshold) and detection
    (impostor pairs above it), with 95% identity-bootstrap intervals."""
    keep = np.isfinite(score) & np.isfinite(limit)
    flagged, s = (score > limit)[keep], same[keep]
    w = weights_of(s, pa[keep], pb[keep], draws)

    def rates(weight: np.ndarray) -> np.ndarray:
        with np.errstate(invalid="ignore", divide="ignore"):
            return np.c_[(weight * (flagged & s)).sum(-1) / (weight * s).sum(-1),
                         (weight * (flagged & ~s)).sum(-1) / (weight * ~s).sum(-1)]
    point = rates(np.ones((1, len(s))))[0]
    lo, hi = np.nanpercentile(rates(w), [2.5, 97.5], axis=0)
    return {"false_alarms": point[0], "false_alarms_lo": lo[0], "false_alarms_hi": hi[0],
            "detection": point[1], "detection_lo": lo[1], "detection_hi": hi[1]}


def brier(p: np.ndarray, *, same: np.ndarray, pa: np.ndarray, pb: np.ndarray, draws: np.ndarray) -> dict:
    """Mean squared gap between the probability and the label, with its 95% identity-bootstrap interval."""
    err = (p - same) ** 2
    w = weights_of(same, pa, pb, draws)
    with np.errstate(invalid="ignore", divide="ignore"):
        reps = (w * err).sum(axis=1) / w.sum(axis=1)
    lo, hi = np.nanpercentile(reps, [2.5, 97.5])
    return {"brier": float(err.mean()), "brier_lo": lo, "brier_hi": hi}


def reliability(p: np.ndarray, same: np.ndarray) -> pd.DataFrame:
    """Pairs, mean predicted probability and observed rate of genuine pairs per probability bin."""
    which = np.clip(np.digitize(p, BINS[1:-1]), 0, len(BINS) - 2)
    frame = pd.DataFrame({"bin": which, "p": p, "same": same})
    out = frame.groupby("bin").agg(pairs=("p", "size"), predicted=("p", "mean"), observed=("same", "mean"))
    out.insert(0, "upper", BINS[out.index + 1])
    out.insert(0, "lower", BINS[out.index])
    return out.reset_index(drop=True)


def probability(score: np.ndarray, common_prior: float | None) -> np.ndarray:
    """Probability of a logistic score: 1 - score, or with the prior correction the corrected logit put on
    one common prior (sigmoid(corrected logit + common_prior))."""
    if common_prior is None:
        return 1 - score
    return 1 / (1 + np.exp(score - common_prior))


def main(resamples: int, out: Path = HERE, *, prior_correction: bool = False) -> None:
    suffix = "_prior" if prior_correction else ""
    obs, features, tick = tf.load_observations()
    ids, player = np.unique(obs["player"], return_inverse=True)
    fold_of = np.random.default_rng([tf.SEED, 1]).permutation(len(ids)) % tf.FOLDS
    fold = fold_of[player]
    base = tf.Baseline(features, player)
    rng = np.random.default_rng(tf.SEED)
    draws = rng.multinomial(len(ids), np.full(len(ids), 1 / len(ids)), resamples).astype(float)
    print(f"{len(obs)} observations, {len(ids)} players, {obs['demo'].nunique()} maps")

    tests = {"all": tf.sample_pairs(obs, rng, cross_match=False),
             "cross-match": tf.sample_pairs(obs, rng, cross_match=True),
             "transfer": tf.transfer_pairs(obs)}
    raw = {name: tf.group_distances(p, obs, tick, base, fold) for name, p in tests.items()}
    results, ranks, weights, fixed, bins = [], [], [], [], []
    for name, pairs in tests.items():
        ref = "all" if name == "transfer" else name
        scores, fitted, limits = fold_scores(raw[name], pairs, tests[ref], raw[ref], fold,
                                             prior_correction=prior_correction)
        common = log_odds(tests[ref]["same"].to_numpy(bool)) if prior_correction else None
        weights += [{"test": name, **w} for w in fitted]
        a, b, same = (pairs[c].to_numpy() for c in ("a", "b", "same"))
        on = {"same": same, "pa": player[a], "pb": player[b], "draws": draws}
        for label in SETS:
            distance = scores[label].to_numpy()
            row = {"test": name, "features": label, **tf.measure(distance, **on)}
            if label != BASELINE:
                row |= tf.paired(distance, scores[BASELINE].to_numpy(), **on)
            if label in MODELS:
                vs = tf.paired(distance, scores[SETS[1]].to_numpy(), **on)
                row |= {k.replace("d_", "vs_equal_", 1): v for k, v in vs.items()}
            results.append(row)
            fixed.append({"test": name, "features": label, "detect_at_5": row["detect"],
                          **fixed_threshold(distance, limits[label].to_numpy(), **on)})
            if label in MODELS:
                fixed[-1] |= brier(probability(distance, common), **on)
                p = probability(distance, common)
                bins.append(reliability(p, same).assign(test=name, features=label))
            if name == "transfer":
                ranks.append(tf.transfer_ranks(pairs, distance, obs).assign(features=label))
    table = pd.DataFrame(results)
    out.mkdir(parents=True, exist_ok=True)
    table.round(4).to_csv(out / f"results{suffix}.csv", index=False)
    pd.concat(ranks, ignore_index=True).to_csv(out / f"transfer_ranks{suffix}.csv", index=False)
    pd.DataFrame(weights).round(4).to_csv(out / f"weights{suffix}.csv", index=False)
    calibration = pd.DataFrame(fixed)
    calibration.round(4).to_csv(out / f"thresholds{suffix}.csv", index=False)
    reliable = pd.concat(bins, ignore_index=True)[["test", "features", "lower", "upper", "pairs", "predicted",
                                                    "observed"]]
    reliable.round(4).to_csv(out / f"reliability{suffix}.csv", index=False)
    print(table[["test", "features", "auc", "auc_lo", "auc_hi", "detect", "detect_lo", "detect_hi"]]
          .round(3).to_string(index=False))
    print(calibration.round(3).to_string(index=False))
    print(reliable.round(3).to_string(index=False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Logistic weights over the group distances, 14 dev maps.")
    cli.add_argument("--resamples", type=int, default=tf.RESAMPLES)
    cli.add_argument("--prior-correction", action="store_true",
                     help="take each model's training log odds out of its logit; writes *_prior.csv")
    cli.add_argument("--v1", action="store_true", help="V1 rerun, see experiments/V1_RERUN.md")
    cli.add_argument("--full-dataset", action="store_true",
                     help="the full dataset, see experiments/full_dataset/SUMMARY.md")
    args = cli.parse_args()
    if args.v1 and args.full_dataset:
        cli.error("--v1 and --full-dataset are two data sets: choose one")
    out = tf.use_v1(HERE) if args.v1 else tf.use_full_dataset(HERE) if args.full_dataset else HERE
    main(args.resamples, out, prior_correction=args.prior_correction)
