"""Compare crosshair groups on the same pairs and bootstrap draws as run.py."""

import numpy as np
import pandas as pd
import run

BEST = run.FEATURE_SETS["habits,buy + jump + movement + inspect"]
GROUPS = ("placement", "mode", "moving")


def distance(left: dict, right: dict) -> float:
    """Mean RMS difference over shared contexts. Missing contexts carry no weight."""
    values = []
    for key in sorted(left.keys() & right.keys()):
        a, b = np.asarray(left[key], float), np.asarray(right[key], float)
        if a.shape != b.shape or not a.size:
            raise ValueError(f"Incompatible profiles for {key}")
        values.append(np.sqrt(np.mean((a - b) ** 2)))
    return np.mean(values) if values else np.nan


def standardise(raw, pairs, reference, pool, fold):
    """As in run.standardised, exclude both players' folds. These groups have no fitted parameters."""
    out = pd.DataFrame(np.nan, index=raw.index, columns=raw.columns)
    held = np.sort(fold[pairs[["a", "b"]].to_numpy()], axis=1)
    train = fold[pool[["a", "b"]].to_numpy()]
    for excluded in np.unique(held, axis=0):
        mask = (held == excluded).all(axis=1)
        ref = reference.loc[~np.isin(train, excluded).any(axis=1)]
        out.loc[mask] = (raw.loc[mask] - ref.mean()) / ref.std().replace(0, np.nan)
    return out


def _ranks(pairs, distance, obs):
    ranks = run.transfer_ranks(pairs, distance, obs)["rank"]
    return {
        "rank_mean": ranks.mean(),
        "rank_first": (ranks == 1).sum(),
        "rank_queries": len(ranks),
    }


def score(obs, features, tick, variants) -> pd.DataFrame:
    """Each source provides three lists of profiles in observation order.

    Score each group alone on raw distances, then add each group and all three to BEST.
    Missing groups leave the other groups' mean unchanged. Report coverage separately.
    """
    for source, groups in variants.items():
        if any(g not in groups or len(groups[g]) != len(obs) for g in GROUPS):
            raise ValueError(
                f"Expected a profile per observation for each group in {source}"
            )

    # Keep the order of random draws in run.main, including the bootstrap before sampling.
    ids, player = np.unique(obs["player"], return_inverse=True)
    fold = (np.random.default_rng([run.SEED, 1]).permutation(len(ids)) % run.FOLDS)[
        player
    ]
    base = run.Baseline(features, player)
    rng = np.random.default_rng(run.SEED)
    draws = rng.multinomial(
        len(ids), np.full(len(ids), 1 / len(ids)), run.RESAMPLES
    ).astype(float)
    tests = {
        "all": run.sample_pairs(obs, rng, False),
        "cross-match": run.sample_pairs(obs, rng, True),
        "transfer": run.transfer_pairs(obs),
    }
    tests = {k: p for k, p in tests.items() if not p.empty and p.same.nunique() == 2}
    raw = {k: run.group_distances(p, obs, tick, base, fold) for k, p in tests.items()}
    rows = []
    extra = {}
    for name, pairs in tests.items():
        ref = "all" if name == "transfer" else name
        z = run.standardised(raw[name], pairs, tests[ref], raw[ref], fold)[BEST]
        before = run.set_distance(z, BEST)
        if not np.isfinite(before).all():
            raise ValueError(f"Missing reference scores for {name}")
        on = {
            "same": pairs.same.to_numpy(),
            "pa": player[pairs.a],
            "pb": player[pairs.b],
            "draws": draws,
        }
        baseline = run.measure(before, **on)
        info = {
            "test": name,
            "total": len(pairs),
            "before": baseline["auc"],
            "before_detect": baseline["detect"],
        }
        if name == "transfer":
            info.update(
                {"before_" + k: v for k, v in _ranks(pairs, before, obs).items()}
            )
        for source, groups in variants.items():
            raw_extra = pd.DataFrame(
                {
                    g: [
                        distance(groups[g][i], groups[g][j])
                        for i, j in zip(pairs.a, pairs.b, strict=True)
                    ]
                    for g in GROUPS
                },
                index=pairs.index,
            )
            extra[name, source] = raw_extra
            add = standardise(raw_extra, pairs, extra[ref, source], tests[ref], fold)
            for group in GROUPS:
                d = raw_extra[group].to_numpy()
                available = np.isfinite(d)
                metrics = (
                    run.measure(d, **on) if pairs.same[available].nunique() == 2 else {}
                )
                rows.append(
                    {
                        **info,
                        "source": source,
                        "group": group,
                        "added": False,
                        "available": available.sum(),
                        **metrics,
                    }
                )
            for group in (*GROUPS, "combined"):
                selected = add if group == "combined" else add[[group]]
                after = pd.concat([z, selected], axis=1).mean(axis=1).to_numpy()
                row = {
                    **info,
                    "source": source,
                    "group": group,
                    "added": True,
                    "available": selected.notna().any(axis=1).sum(),
                    **run.measure(after, **on),
                    **run.paired(after, before, **on),
                }
                if name == "transfer":
                    row.update(_ranks(pairs, after, obs))
                rows.append(row)
    return pd.DataFrame(rows)
