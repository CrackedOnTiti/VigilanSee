# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "scikit-learn==1.10.0"]
# ///
"""Write the engine's golden fixture: a few players' maps scored by the research code.

Draws PLAYERS players with at least MAPS maps from the corpus (seeded), keeps their first MAPS maps
in corpus order, and scores each map against the maps before it, as the engine does with the maps
stored in that order: profile = the reference's k most recent earlier maps, map distance =
set_distance of the raw group distances standardised with the reference's scales, profile distance =
their mean, t = share of the reference's genuine profile distances strictly smaller.

The raw distances come from the research code (run.Baseline.distances fitted as build.py fits it, and
run.tick_distance). The fixture has the per-map vectors under anonymous labels: no SteamID, no name,
no map or match name.

Usage (repo root; --tick-vectors as given to build.py):
  uv run vigilansee-core/reference/golden.py [--corpus data/full_dataset] \
      [--tick-vectors data/full_dataset/tick_vectors_v3]
"""
import argparse
import importlib.util
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("build", HERE / "build.py")
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)
tf = build.tf

PLAYERS, MAPS, SEED = 4, 4, 7
REFERENCE = HERE / "reference-v2.json"
OUT = HERE.parent / "tests/fixtures/engine/golden.json"


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    cli.add_argument("--corpus", type=Path, default=Path("data/full_dataset"))
    cli.add_argument("--tick-vectors", type=Path, default=None,
                     help="folder of run.tick_vectors pickles (default: <corpus>/tick_vectors)")
    cli.add_argument("--out", type=Path, default=OUT)
    args = cli.parse_args()
    ref = json.loads(REFERENCE.read_text())
    k = ref["profile"]["k"]
    genuine = np.array(ref["profile"]["genuine"])
    scale = {g: ref["scales"][g.replace(",", "_")] for g in build.BEST}

    obs, features, tick = build.observations(args.corpus, args.tick_vectors or args.corpus / "tick_vectors")
    _, player = np.unique(obs["player"], return_inverse=True)
    train = np.ones(len(obs), bool)
    base = tf.Baseline(features, player)
    columns = ref["baseline"]["columns"]
    counts = np.bincount(player)
    chosen = np.random.default_rng(SEED).choice(np.flatnonzero(counts >= MAPS), PLAYERS, replace=False)

    players, expected = [], []
    for label, p in enumerate(sorted(chosen.tolist()), start=1):
        rows = np.flatnonzero(player == p)[:MAPS]
        maps = []
        for r in rows:
            values = features.iloc[r].reindex(columns).to_numpy(dtype=float)
            maps.append({"habits_buy": [None if np.isnan(x) else float(x) for x in values],
                         "tick": {g: [int(x) for x in np.ravel(tick[r][g])] for g in build.GROUPS}})
        players.append({"label": f"player {label}", "maps": maps})
        for i, r in enumerate(rows):
            earlier = rows[:i][::-1][:k]
            if len(earlier) < k:
                expected.append({"label": f"player {label}", "map": i, "status": "no_history",
                                 "earlier_maps": int(i)})
                continue
            a = np.full(len(earlier), r)
            raw = {tf.BASELINE: base.distances(a, earlier, train)}
            for g in build.GROUPS:
                raw[g] = np.array([tf.tick_distance(g, tick[r], tick[e], False) for e in earlier])
            frame = tf.pd.DataFrame(raw)
            z = tf.pd.DataFrame({g: (frame[g] - scale[g]["mean"]) / scale[g]["std"] for g in build.BEST})
            map_d = tf.set_distance(z, build.BEST)
            d = float(map_d.mean())
            t = float(np.searchsorted(genuine, d, side="left") / len(genuine))
            expected.append({"label": f"player {label}", "map": i, "status": "scored",
                             "profile": [int(np.flatnonzero(rows == e)[0]) for e in earlier],
                             "map_distances": map_d.tolist(), "distance": d, "typicality": t,
                             "flagged": t > ref["flag_cut"]})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"reference": ref["version"], "players": players,
                                    "expected": expected}) + "\n")
    print(f"{len(expected)} expected rows, {sum(e['status'] == 'scored' for e in expected)} scored; "
          f"written to {args.out}")


if __name__ == "__main__":
    main()
