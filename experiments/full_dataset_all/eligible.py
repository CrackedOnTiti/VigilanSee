# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "scikit-learn==1.10.0"]
# ///
"""How many games and players each profile size k could use on EVERY usable map: eligible.csv.

rerun.py profile runs on a fixed subsample of 150 players (see its text), so its population.csv counts
only those. This applies the same counts() of experiments/full_dataset/followups/profile_size.py, unchanged,
to every observation, for k = 1 to 14 and the three variants. Nothing is scored here.
Usage (repo root, after stream.py and checkpoint.py): uv run experiments/full_dataset_all/eligible.py
"""
import importlib.util
import json
import os
from pathlib import Path

os.environ["FULL_DATASET"] = "all"

import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = Path("experiments/full_dataset_all/followups/profile_size/eligible.csv")


def main() -> None:
    os.chdir(ROOT)
    spec = importlib.util.spec_from_file_location(
        "followups_profile_size", ROOT / "experiments/full_dataset/followups/profile_size.py")
    ps = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ps)
    tf = ps.tf
    tf.use_full_dataset(Path("tick_features"))
    obs, _, _ = tf.load_observations()
    _, player = np.unique(obs["player"], return_inverse=True)
    transfers = {k: tuple(v) for k, v in json.loads(tf.FULL_TRANSFERS.read_text()).items()}
    maps = ps.Maps(player, obs["match"].to_numpy(), obs["name"].to_numpy(), transfers)
    table = ps.counts(maps)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUT, index=False)
    print(table.to_string(index=False))


if __name__ == "__main__":
    main()
