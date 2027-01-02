# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "scikit-learn==1.10.0"]
# ///
"""Part 1 of the follow-ups: profile size and flag threshold on the 250 maps of experiments/full_dataset/.

The method of experiments/profile_size_threshold/run.py (PR #203, not under this branch: its functions
are copied here, unchanged where not said otherwise). Fixed before any distance or score was computed
(committed before the run). Only the counts of maps per player, per match and per side of a transfer
were looked at first; they are in population.csv.

  data         the full-dataset inputs (tick_features.run.use_full_dataset): 2,501 observations, 250 maps,
               629 players; transfers from experiments/full_dataset/transfers.json.
  distance     as #203: equal-weight mean of the standardised habits,buy, jump, movement, inspect and
               sensitivity distances (the best set plus sensitivity). Sensitivity: |ln(step_a / step_b)|
               of the unscoped yaw steps of followups/mouse_sensitivity/estimates.csv (mouse_sensitivity
               run.py --full-dataset), NaN if either is missing, nothing fitted. Standardisation per pair
               of folds, on the 'all' sampled pairs whose players are outside both folds.
  profiles     as #203: profile distance = mean of the distances from the scored game to k of the
               candidate's eligible maps; nested (one permutation per variant, query and candidate, drawn
               with numpy default_rng([0, 4, variant index, query, candidate index]); size k = its first k).
               Eligible maps: 'cross-match' (primary) other matches than the query's; 'all' (second) any
               map but the query. New, 'transfer': see below.
  populations  #203's rule (the largest k with at least 20 genuine scored games) gives K_max = 12 on
               cross-match and 13 on all here, from 3 players each, too few to answer anything. So, the
               careful reading of "k as high as the data allows with a constant population": three fixed,
               nested populations per variant, K_max = 4, 6 and 8 (POPULATIONS). In each, #203's mechanics
               hold unchanged: scored games = the maps whose own player has at least K_max eligible maps;
               impostor trials = each scored game against every other owner of a scored game with at
               least K_max eligible maps for it; every k from 1 to K_max uses exactly those trials and the
               same reference population. A population with fewer than 20 genuine scored games
               (MIN_GENUINE) is skipped. population.csv gives, per variant and k, the games and players
               that have k eligible maps, and per population its players, games and trials.
  transfer     the maps of the transfer players. For a query map on one side of a player's move, the
               genuine profile uses only his maps on the other side (the other team). Scored games: the
               transfer maps with at least K_max other-side maps. Impostor candidates: the players of the
               cross-match population of the same K_max, each with at least K_max cross-match eligible
               maps for the query, profiles from their maps of other matches. Scored against the
               cross-match reference of the same K_max and k: the reference a deployed threshold would use.
  reference    as #203: pooled, genuine profiles only, per pair of folds (query's fold, candidate's fold):
               the genuine profiles of the scored games of the population's players outside both folds,
               at the same k, from map distances standardised without those folds.
  score        typicality t = share of the reference distances strictly smaller than the trial's profile
               distance. Shown value = 1 - t.
  outputs      per variant, population and k: AUC and detect@5% of the typicality score and of the profile
               distance, with 95% identity-bootstrap intervals; the paired difference against k = 1.
               Per variant (cross-match and transfer as well as all), population, k and cut-off (0.90,
               0.95, 0.99 on t): false-alarm rate (genuine scored games flagged) and detection (impostor
               trials flagged), with 95% intervals.
  protocol     seed 0, the seed-0 player folds (5), 1,000 player bootstrap draws.
  answers      #203's rules, unchanged, per population: profile size = the smallest k whose cross-match
               paired typicality AUC difference against k = 1 has a 95% interval above zero (else not
               established); threshold = the lowest cut-off whose cross-match false-alarm interval has its
               upper limit at or below 10%, at the k of the first answer (k = 1 if not established); else
               not established. Written to answers.csv.
  computing    distances are computed only for the pairs of maps the trials and references use (pairs
               among the maps of the populations' players), in chunks of CHUNK pairs. The other entries are
               never read, so no number depends on this.
Check (not a choice): pair-level AUC of this distance on the 'all' and 'cross-match' sampled pairs against
followups/mouse_sensitivity/results.csv (distance_check.csv).

Usage (repo root, after mouse_sensitivity/run.py --full-dataset):
  uv run experiments/full_dataset/followups/profile_size.py [--resamples 1000]
Writes experiments/full_dataset/followups/profile_size/{population,profile_curve,thresholds,answers,
distance_check}.csv.
"""
import argparse
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
OUT = HERE / "profile_size"
EXP = ROOT / "experiments"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ty = _load("typicality_run", EXP / "typicality" / "run.py")
tf, lw = ty.tf, ty.lw
rb = _load("tick_features_robustness", EXP / "tick_features" / "robustness.py")

SENS = "sensitivity"
SET = [*ty.BEST, SENS]
SENSITIVITY = HERE / "mouse_sensitivity" / "estimates.csv"
MOUSE_RESULTS = HERE / "mouse_sensitivity" / "results.csv"
VARIANTS = ("cross-match", "all", "transfer")
POPULATIONS = (4, 6, 8)
MIN_GENUINE = 20
CHUNK = 200_000
CUTS = ty.CUTS


# ---- eligibility and populations ----

class Maps:
    """Who played which map, and the sides of the transfers."""

    def __init__(self, player: np.ndarray, match: np.ndarray, name: np.ndarray, transfers: dict):
        self.player, self.match = player, match
        self.index = np.arange(len(player))
        self.side = np.full(len(player), -1)  # 0 before, 1 after the move, -1 not a transfer map
        lower = {k.lower(): v for k, v in transfers.items()}
        for i in range(len(player)):
            sides = lower.get(str(name[i]).lower())
            if sides is not None:
                for s, matches in enumerate(sides):
                    if match[i] in matches:
                        self.side[i] = s

    def eligible(self, query: int, candidate, variant: str) -> np.ndarray:
        ok = (self.player == candidate) & (self.index != query)
        if variant == "all":
            return np.flatnonzero(ok)
        if variant == "transfer" and candidate == self.player[query]:
            if self.side[query] < 0:
                return np.array([], dtype=int)
            return np.flatnonzero(ok & (self.side == 1 - self.side[query]))
        return np.flatnonzero(ok & (self.match != self.match[query]))

    def scored_games(self, variant: str, k: int) -> np.ndarray:
        own = range(len(self.player)) if variant != "transfer" else np.flatnonzero(self.side >= 0)
        return np.array([q for q in own if len(self.eligible(q, self.player[q], variant)) >= k], dtype=int)


def population(maps: Maps, variant: str, kmax: int) -> pd.DataFrame:
    """The fixed trials of one population: each scored game against its own player (genuine) and every
    other candidate with at least kmax eligible maps for it (impostor)."""
    queries = maps.scored_games(variant, kmax)
    pool = "cross-match" if variant == "transfer" else variant
    candidates = np.unique(maps.player[maps.scored_games(pool, kmax)])
    rows = []
    for q in queries:
        rows.append({"query": int(q), "candidate": maps.player[q], "same": True})
        for c in candidates:
            if c != maps.player[q] and len(maps.eligible(q, c, variant)) >= kmax:
                rows.append({"query": int(q), "candidate": c, "same": False})
    return pd.DataFrame(rows, columns=["query", "candidate", "same"])


def order(query: int, candidate_index: int, eligible: np.ndarray, variant: str) -> np.ndarray:
    rng = np.random.default_rng([tf.SEED, 4, VARIANTS.index(variant), query, candidate_index])
    return rng.permutation(eligible)


# ---- distances ----

def frames(dist: pd.DataFrame, pairs: pd.DataFrame, reference: pd.DataFrame, ref_dist: pd.DataFrame,
           fold: np.ndarray):
    """#203's frames: lw.fold_frames with the sensitivity group kept."""
    ref_folds = np.c_[fold[reference["a"]], fold[reference["b"]]]
    pair_folds = np.sort(np.c_[fold[pairs["a"]], fold[pairs["b"]]], axis=1)
    for fa, fb in sorted({tuple(x) for x in pair_folds.tolist()}):
        rows = (pair_folds == [fa, fb]).all(axis=1)
        ref = tf.reference_distances(ref_dist, ref_folds, fa, fb)
        ref[SENS] = ref_dist.loc[ref.index, SENS]
        y = reference.loc[ref.index, "same"].to_numpy(bool)
        mean, std = ref.mean(), ref.std()
        yield fa, fb, rows, y, (dist.loc[rows, ref.columns] - mean) / std, (ref - mean) / std


def map_distances(pairs: pd.DataFrame, dist: pd.DataFrame, reference: pd.DataFrame, ref_dist: pd.DataFrame,
                  fold: np.ndarray, n: int) -> tuple[np.ndarray, dict]:
    """#203's map_distances: held-out distance of the given map pairs, and per pair of folds the genuine
    training distances standardised without those folds."""
    held = np.full((n, n), np.nan)
    train = {}
    a, b = pairs["a"].to_numpy(), pairs["b"].to_numpy()
    for fa, fb, rows, y, z_eval, z_train in frames(dist, pairs, reference, ref_dist, fold):
        held[a[rows], b[rows]] = held[b[rows], a[rows]] = tf.set_distance(z_eval, SET)
        genuine = np.full((n, n), np.nan)
        ra, rb_ = (reference.loc[z_train.index[y], c].to_numpy() for c in ("a", "b"))
        genuine[ra, rb_] = genuine[rb_, ra] = tf.set_distance(z_train, SET)[y]
        train[(fa, fb)] = genuine
    return held, train


def chunked_distances(pairs: pd.DataFrame, run: dict) -> pd.DataFrame:
    parts = []
    for start in range(0, len(pairs), CHUNK):
        part = pairs.iloc[start:start + CHUNK]
        parts.append(tf.group_distances(part, run["obs"], run["tick"], run["base"], run["fold"]))
    return pd.concat(parts)


# ---- profiles and scores ----

class Profiles:
    """Nested profiles over the fixed trials of one variant and population."""

    def __init__(self, maps: Maps, fold: np.ndarray, held: np.ndarray, train: dict, variant: str,
                 kmax: int, trials: pd.DataFrame):
        self.maps, self.fold, self.held, self.train = maps, fold, held, train
        self.variant, self.kmax, self.trials = variant, kmax, trials
        self.index = {c: i for i, c in enumerate(np.unique(maps.player))}
        self.chosen = {(q, c): order(q, self.index[c], maps.eligible(q, c, variant), variant)
                       for q, c in zip(trials["query"], trials["candidate"], strict=True)}
        self.genuine = trials[trials["same"]]
        self.fold_of = {c: fold[maps.player == c][0] for c in self.index}

    def distance(self, k: int) -> np.ndarray:
        return np.array([self.held[q, self.chosen[(q, c)][:k]].mean()
                         for q, c in zip(self.trials["query"], self.trials["candidate"], strict=True)])

    def reference(self, k: int, folds: tuple[int, int]) -> np.ndarray:
        m = self.train[folds]
        return np.array([m[q, self.chosen[(q, c)][:k]].mean()
                         for q, c in zip(self.genuine["query"], self.genuine["candidate"], strict=True)
                         if self.fold_of[c] not in folds])

    def typicality(self, k: int, reference_of: "Profiles") -> tuple[np.ndarray, list[int]]:
        d = self.distance(k)
        q_fold = self.fold[self.trials["query"].to_numpy()]
        c_fold = np.array([self.fold_of[c] for c in self.trials["candidate"]])
        folds = np.sort(np.c_[q_fold, c_fold], axis=1)
        out, sizes = np.full(len(d), np.nan), []
        for fa, fb in sorted({tuple(x) for x in folds.tolist()}):
            rows = (folds == [fa, fb]).all(axis=1)
            ref = reference_of.reference(k, (fa, fb))
            out[rows] = ty.typicality(d[rows], ref)
            sizes.append(len(ref))
        return out, sizes


def shares(score: np.ndarray, *, same: np.ndarray, pa: np.ndarray, pb: np.ndarray, draws: np.ndarray,
           block: int = 50) -> list[dict]:
    """typicality.run.shares, computed in blocks of draws (its full weight matrix is draws x trials:
    2.2 GB for 274,000 trials). Same weights, same numbers."""
    keep = np.isfinite(score)
    s, sc, a, b = same[keep], score[keep], pa[keep], pb[keep]
    reps = {(label, cut): [] for label in ("genuine", "impostor") for cut in CUTS}
    for start in range(0, len(draws), block):
        w = lw.weights_of(s, a, b, draws[start:start + block])
        for label, cls in (("genuine", s), ("impostor", ~s)):
            wc = w[:, cls]
            total = wc.sum(axis=1)
            for cut in CUTS:
                with np.errstate(invalid="ignore", divide="ignore"):
                    reps[(label, cut)].append((wc * (sc[cls] > cut)).sum(axis=1) / total)
    rows = []
    for label, cls in (("genuine", s), ("impostor", ~s)):
        for cut in CUTS:
            r = np.concatenate(reps[(label, cut)])
            lo, hi = np.nanpercentile(r, [2.5, 97.5]) if np.isfinite(r).any() else (np.nan, np.nan)
            above = sc > cut
            share = float(above[cls].mean()) if cls.any() else np.nan
            rows.append({"class": label, "cut": cut, "share": share, "share_lo": lo, "share_hi": hi,
                         "pairs": int(cls.sum())})
    return rows


def evaluate(p: Profiles, reference_of: Profiles, player: np.ndarray, draws: np.ndarray):
    t = p.trials
    on = {"same": t["same"].to_numpy(bool), "pa": player[t["query"].to_numpy()],
          "pb": t["candidate"].to_numpy(), "draws": draws}
    curve, cuts, first = [], [], {}
    for k in range(1, p.kmax + 1):
        score, sizes = p.typicality(k, reference_of)
        for label, values in {"typicality": score, "distance": p.distance(k)}.items():
            row = {"variant": p.variant, "kmax": p.kmax, "k": k, "score": label, **tf.measure(values, **on),
                   "reference_min": min(sizes), "reference_max": max(sizes)}
            if k == 1:
                first[label] = values
            else:
                row |= {key.replace("d_", "vs_k1_", 1): v
                        for key, v in tf.paired(values, first[label], **on).items()}
            curve.append(row)
        cuts += [{"variant": p.variant, "kmax": p.kmax, "k": k, **r} for r in shares(score, **on)]
    return curve, cuts


def answers(curve: pd.DataFrame, cuts: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for kmax in POPULATIONS:
        c = curve[(curve["variant"] == "cross-match") & (curve["kmax"] == kmax)
                  & (curve["score"] == "typicality") & (curve["k"] > 1)]
        if c.empty:
            continue
        above = c[c["vs_k1_auc_lo"] > 0]
        k = int(above["k"].min()) if len(above) else None
        at = k or 1
        g = cuts[(cuts["variant"] == "cross-match") & (cuts["kmax"] == kmax) & (cuts["k"] == at)]
        genuine = g[g["class"] == "genuine"].sort_values("cut")
        ok = genuine[genuine["share_hi"] <= 0.10]
        cut = float(ok["cut"].min()) if len(ok) else None
        rows.append({"kmax": kmax, "profile_size": k if k else "not established", "threshold_at_k": at,
                     "cut_on_t": cut if cut is not None else "not established"})
    return pd.DataFrame(rows)


# ---- sensitivity ----

def sensitivity_steps(obs: pd.DataFrame, path: Path) -> np.ndarray:
    """Unscoped yaw step of every observation, joined on map and public name (mouse_sensitivity writes
    the public name, never the SteamID; on the full dataset that is the HLTV name of the observations).
    obs must be the whole roster mouse_sensitivity ran on: public names of players sharing a name get a
    suffix from that roster, so a subset of it would rebuild other names. path has no default, so a
    caller that changes SENSITIVITY after loading the module cannot read the old file."""
    public = rb.public_names(dict(zip(obs["player"].astype(str), obs["name"], strict=True)))
    sens = pd.read_csv(path)[["demo_id", "player", "step_yaw"]].rename(columns={"player": "public"})
    keys = pd.DataFrame({"demo_id": obs["demo"].to_numpy(),
                         "public": obs["player"].astype(str).map(public).to_numpy()})
    joined = keys.merge(sens, on=["demo_id", "public"], how="left", validate="one_to_one")
    if len(joined) != len(obs):
        raise ValueError("sensitivity join changed the number of observations")
    return joined["step_yaw"].to_numpy(float)


def observation_steps(obs: pd.DataFrame) -> np.ndarray:
    """The step_yaw column if the loader already joined it on the whole roster (full_dataset_all rerun.py
    runs on a subsample), else sensitivity_steps() on obs and the current SENSITIVITY."""
    if "step_yaw" in obs:
        return obs["step_yaw"].to_numpy(float)
    return sensitivity_steps(obs, SENSITIVITY)


def with_sensitivity(dist: pd.DataFrame, pairs: pd.DataFrame, log_step: np.ndarray) -> pd.DataFrame:
    out = dist.copy()
    out[SENS] = np.abs(log_step[pairs["a"].to_numpy()] - log_step[pairs["b"].to_numpy()])
    return out


def distance_check(run: dict, raw: dict) -> pd.DataFrame:
    published = pd.read_csv(MOUSE_RESULTS).set_index(["test", "features"])["auc"]
    rows = []
    for name in ("all", "cross-match"):
        pairs = run["tests"][name]
        d = np.full(len(pairs), np.nan)
        for _, _, r, _, z_eval, _ in frames(raw[name], pairs, pairs, raw[name], run["fold"]):
            d[r] = tf.set_distance(z_eval, SET)
        auc = tf.measure(d, same=pairs["same"].to_numpy(), pa=run["player"][pairs["a"].to_numpy()],
                         pb=run["player"][pairs["b"].to_numpy()], draws=run["draws"])["auc"]
        rows.append({"test": name, "auc_here": auc,
                     "auc_mouse_sensitivity": published[(name, f"{rb.BEST} + {SENS}")]})
    return pd.DataFrame(rows)


def counts(maps: Maps, kmax_seen: int = 14) -> pd.DataFrame:
    rows = []
    for variant in VARIANTS:
        for k in range(1, kmax_seen + 1):
            games = maps.scored_games(variant, k)
            rows.append({"variant": variant, "k": k, "games": len(games),
                         "players": len(np.unique(maps.player[games]))})
    return pd.DataFrame(rows)


def main(resamples: int) -> None:
    tf.use_full_dataset(EXP / "full_dataset")
    run = ty.setup(resamples)
    obs, player, fold, draws = (run[k] for k in ("obs", "player", "fold", "draws"))
    print(f"{len(obs)} observations, {len(np.unique(player))} players, {obs['demo'].nunique()} maps",
          flush=True)
    log_step = np.log(observation_steps(obs))
    raw = {name: with_sensitivity(run["raw"][name], run["tests"][name], log_step)
           for name in ("all", "cross-match")}
    check = distance_check(run, raw)
    print(check.round(4).to_string(index=False), flush=True)
    transfers = {k: tuple(v) for k, v in json.loads(tf.FULL_TRANSFERS.read_text()).items()}
    maps = Maps(player, obs["match"].to_numpy(), obs["name"].to_numpy(), transfers)
    table = counts(maps)
    trials = {}
    for kmax in POPULATIONS:
        for variant in VARIANTS:
            t = population(maps, variant, kmax)
            if t["same"].sum() >= MIN_GENUINE:
                trials[(variant, kmax)] = t
    used = np.unique(np.concatenate([np.r_[t["query"], np.flatnonzero(np.isin(player, t["candidate"]))]
                                     for t in trials.values()]))
    a, b = np.triu_indices(len(used), 1)
    pairs = pd.DataFrame({"a": used[a], "b": used[b]})
    pairs["same"] = player[pairs["a"]] == player[pairs["b"]]
    print(f"{len(used)} maps in the populations, {len(pairs)} map pairs", flush=True)
    dist = with_sensitivity(chunked_distances(pairs, run), pairs, log_step)
    held, train = map_distances(pairs, dist, run["tests"]["all"], raw["all"], fold, len(player))
    del dist
    pop, curve, cuts = [], [], []
    profiles = {}
    for (variant, kmax), t in trials.items():
        profiles[(variant, kmax)] = Profiles(maps, fold, held, train, variant, kmax, t)
    for (variant, kmax), p in profiles.items():
        reference_of = profiles[("cross-match", kmax)] if variant == "transfer" else p
        t = p.trials
        pop.append({"variant": variant, "kmax": kmax, "players": int(t.loc[t["same"], "candidate"].nunique()),
                    "scored_games": int(t["same"].sum()), "impostor_trials": int((~t["same"]).sum()),
                    "impostor_players": int(t.loc[~t["same"], "candidate"].nunique())})
        c, s = evaluate(p, reference_of, player, draws)
        curve += c
        cuts += s
        print(f"  {variant} K_max {kmax}: done", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    population_table = pd.concat([table.assign(kind="eligible per k"),
                                  pd.DataFrame(pop).assign(kind="population")], ignore_index=True)
    population_table.to_csv(OUT / "population.csv", index=False)
    curve_table, cut_table = pd.DataFrame(curve), pd.DataFrame(cuts)
    curve_table.round(4).to_csv(OUT / "profile_curve.csv", index=False)
    cut_table.round(4).to_csv(OUT / "thresholds.csv", index=False)
    answer = answers(curve_table, cut_table)
    answer.to_csv(OUT / "answers.csv", index=False)
    check.round(4).to_csv(OUT / "distance_check.csv", index=False)
    print(pd.DataFrame(pop).to_string(index=False))
    shown = ["variant", "kmax", "k", "score", "auc", "auc_lo", "auc_hi", "pos", "neg", "vs_k1_auc",
             "vs_k1_auc_lo", "vs_k1_auc_hi", "reference_min"]
    print(curve_table[curve_table["score"] == "typicality"][shown].round(3).to_string(index=False))
    print(answer.to_string(index=False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Profile size and flag threshold on the full dataset.")
    cli.add_argument("--resamples", type=int, default=tf.RESAMPLES)
    main(cli.parse_args().resamples)
