# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""What the pair cap of rerun.py kept, per test: pairs.csv.

The pairs of each test are built twice, in the protocol's order (same generator, same draws): once
without the cap (MAX_PAIRS unset), once with it, as rerun.py's steps build them. One row per test:
positive and negative pairs, and players with a positive pair, before and after the cap, and the share
kept. Usage (repo root, after stream.py and checkpoint.py): uv run experiments/full_dataset_all/pairs.py
"""
import importlib.util
import os
from pathlib import Path

os.environ["FULL_DATASET"] = "all"

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = Path("experiments/full_dataset_all/pairs.csv")


def build(tf, obs: pd.DataFrame, cap: int | None) -> dict[str, pd.DataFrame]:
    tf.MAX_PAIRS = cap
    rng = np.random.default_rng(tf.SEED)
    ids = np.unique(obs["player"])
    rng.multinomial(len(ids), np.full(len(ids), 1 / len(ids)), tf.RESAMPLES)  # the draws come first
    return {"all": tf.sample_pairs(obs, rng, cross_match=False),
            "cross-match": tf.sample_pairs(obs, rng, cross_match=True),
            "transfer": tf.transfer_pairs(obs)}


def main() -> None:
    os.chdir(ROOT)
    spec = importlib.util.spec_from_file_location("tick_features_run", ROOT / "experiments/tick_features/run.py")
    tf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tf)
    tf.use_full_dataset(Path("tick_features"))
    cap = tf.MAX_PAIRS
    obs, _, _ = tf.load_observations()
    player = obs["player"].astype(str).to_numpy()
    rows = []
    for label, limit in (("before cap", None), ("after cap", cap)):
        for name, pairs in build(tf, obs, limit).items():
            same = pairs["same"].to_numpy(bool)
            rows.append({"test": name, "stage": label, "pos": int(same.sum()), "neg": int((~same).sum()),
                         "pos_players": len(np.unique(player[pairs["a"].to_numpy()[same]]))})
    table = pd.DataFrame(rows)
    before = table[table["stage"] == "before cap"].set_index("test")
    table["share_kept"] = [(r.pos + r.neg) / (before.loc[r.test, "pos"] + before.loc[r.test, "neg"])
                           for r in table.itertuples()]
    table.round(4).to_csv(OUT, index=False)
    print(table.to_string(index=False))


if __name__ == "__main__":
    main()
