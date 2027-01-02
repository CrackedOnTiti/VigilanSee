# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "scikit-learn==1.10.0"]
# ///
"""Coverage of the profile step (profile_size.py): distinct matches next to map counts, and a
strictly-earlier variant. No distance or score is computed here.

  matches       per variant and k, as population.csv: the scored games, their players, and the distinct
                matches behind them. For each game, the distinct matches of its eligible genuine maps
                (the maps its profile can draw from): minimum, median and maximum over the games.
  earlier       profile_size.py's eligibility, with every reference map (genuine and impostor) restricted
                to maps whose match_date (manifest.csv, per map) is strictly earlier than the query's.
                Per variant and K_max (POPULATIONS): the queries of the original population, how many still
                have K_max eligible genuine maps (and their players), the distinct matches of those maps,
                and how many impostor candidates per query still have K_max eligible maps.
Observations: the 250-map run's, from its cache (frozen.py). Check: the games and players per variant and
k equal population.csv's.
Writes experiments/full_dataset/followups/profile_size/{coverage,earlier}.csv.

Usage (repo root): uv run experiments/full_dataset/followups/coverage.py
"""
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("followups_profile_size", HERE / "profile_size.py")
ps = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ps)
tf = ps.tf
_spec = importlib.util.spec_from_file_location("followups_frozen", HERE / "frozen.py")
frozen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(frozen)
MAX_K = 8


def inputs() -> tuple[ps.Maps, np.ndarray, np.ndarray]:
    """profile_size's Maps over the observations, the match of each map, and its match_date."""
    tf.use_full_dataset(ROOT / "experiments" / "full_dataset")
    obs, _, _ = frozen.load()  # the 250-map run's observations (frozen.py)
    _, player = np.unique(obs["player"], return_inverse=True)
    transfers = {k: tuple(v) for k, v in json.loads(tf.FULL_TRANSFERS.read_text()).items()}
    maps = ps.Maps(player, obs["match"].to_numpy(), obs["name"].to_numpy(), transfers)
    manifest = pd.read_csv(ROOT / "experiments" / "full_dataset" / "manifest.csv")
    when = dict(zip(manifest["match"] + "__" + manifest["map_game"],
                    pd.to_datetime(manifest["match_date"], utc=True), strict=True))
    date = obs["demo"].map(when).to_numpy()
    return maps, obs["match"].to_numpy(), date


def matches_table(maps: ps.Maps, match: np.ndarray) -> pd.DataFrame:
    rows = []
    for variant in ps.VARIANTS:
        for k in range(1, MAX_K + 1):
            games = maps.scored_games(variant, k)
            spread = [len(np.unique(match[maps.eligible(q, maps.player[q], variant)])) for q in games]
            rows.append({"variant": variant, "k": k, "games": len(games),
                         "players": len(np.unique(maps.player[games])),
                         "matches_of_games": len(np.unique(match[games])),
                         "genuine_ref_matches_min": min(spread, default=np.nan),
                         "genuine_ref_matches_median": float(np.median(spread)) if spread else np.nan,
                         "genuine_ref_matches_max": max(spread, default=np.nan)})
    return pd.DataFrame(rows)


def earlier_table(maps: ps.Maps, match: np.ndarray, date: np.ndarray) -> pd.DataFrame:
    rows = []
    for variant in ps.VARIANTS:
        pool = "cross-match" if variant == "transfer" else variant
        for kmax in ps.POPULATIONS:
            queries = maps.scored_games(variant, kmax)
            candidates = np.unique(maps.player[maps.scored_games(pool, kmax)])
            kept, spread, impostors = [], [], []
            for q in queries:
                before = date < date[q]
                own = maps.eligible(q, maps.player[q], variant)
                own = own[before[own]]
                if len(own) < kmax:
                    continue
                kept.append(q)
                spread.append(len(np.unique(match[own])))
                impostors.append(sum(1 for c in candidates if c != maps.player[q]
                                     and before[maps.eligible(q, c, variant)].sum() >= kmax))
            rows.append({"variant": variant, "kmax": kmax, "queries": len(queries),
                         "players": len(np.unique(maps.player[queries])),
                         "queries_earlier": len(kept), "players_earlier": len(np.unique(maps.player[kept])),
                         "genuine_ref_matches_min": min(spread, default=np.nan),
                         "genuine_ref_matches_median": float(np.median(spread)) if spread else np.nan,
                         "genuine_ref_matches_max": max(spread, default=np.nan),
                         "impostor_candidates_median": float(np.median(impostors)) if impostors else np.nan})
    return pd.DataFrame(rows)


def main() -> None:
    maps, match, date = inputs()
    coverage, earlier = matches_table(maps, match), earlier_table(maps, match, date)
    coverage.to_csv(ps.OUT / "coverage.csv", index=False)
    earlier.to_csv(ps.OUT / "earlier.csv", index=False)
    print(coverage.to_string(index=False))
    print(earlier.to_string(index=False))


if __name__ == "__main__":
    main()
