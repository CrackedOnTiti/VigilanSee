# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Count-vector feature groups for the benchmark (issue #96): per-map count vectors and their distances.

The tick groups are not z-scored columns. Each is a vector of counts per player and map, compared with a
distance between distributions, as in experiments/tick_features/run.py:
  pitch     30 bins: pitch while moving (features.pitch_histogram)
  inspect   21 bins: first-inspect delay histogram, inspect interval histogram, rounds without inspect
  jump      17 bins: scroll-burst length histogram (1..16), spacebar presses
  movement  27 x 27 transition counts between movement states (features.transition_counts)
797 numbers per player and map. Distances: Jensen-Shannon (base 2) for pitch, inspect and jump; for
movement the weighted row divergence of features.transition_divergence, symmetrised.

Profiles (the benchmark's profile rows): a profile is the sum of the counts of the player's allowed maps.
A per-map profile blends his counts on the query's map into that sum with features.shrink_counts,
w = n / (n + k), where n is his number of maps on that map (the cell is rescaled to n before blending).
The blend is on the whole vector, so for movement it also weighs the rows by how often each state occurs.

Storage: one CSV per map, data/counts/<match>__<map_game>.csv, columns player and "<group>.<i>". The
benchmark reads only these, never the tick tables. source.json lists the CSVs of the last extraction;
only those are loaded, so CSVs left in the folder by an earlier extraction are not. Split recordings
(ticks-p1.parquet, ticks-p2.parquet...) are not supported: extraction stops on them.

Usage (repo root): uv run ml/counts.py [--ticks data/v1/ticks] [--out data/counts]
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent / "ticks"))
import features as f

GROUPS = ("pitch", "inspect", "jump", "movement")
SIZES = {"pitch": len(f.PITCH_EDGES) - 1,
         "inspect": len(f.FIRST_INSPECT_EDGES_S) - 1 + len(f.INSPECT_INTERVAL_EDGES_S) - 1 + 1,
         "jump": 17, "movement": 27 * 27}
COUNTS, TICKS = Path("data/counts"), Path("data/v1/ticks")
SOURCE = "source.json"  # which tick tables the CSVs came from


def is_count_group(name: str) -> bool:
    return name in GROUPS


def split(names: list[str]) -> tuple[list[str], list[str]]:
    """(z-scored vectors, count groups) of a feature list, in their given order."""
    return [n for n in names if not is_count_group(n)], [n for n in names if is_count_group(n)]


# ---------- extraction ----------

def map_vectors(folder: Path) -> dict[str, dict[str, np.ndarray]]:
    """Per player of one map (a tick-table folder): the four count vectors, computed exactly as
    experiments/tick_features/run.py tick_vectors() does (without the opening routes)."""
    import schema  # noqa: PLC0415  ml/ticks/schema.py needs pyarrow: imported only for extraction
    t = schema.read(folder / "ticks.parquet").astype({"steamid": str})
    starts = f.round_bounds(t)["start"].to_numpy()
    out = {}
    for sid, unsorted in t.groupby("steamid", observed=True):
        rows = unsorted.sort_values("tick")
        tick = rows["tick"].to_numpy()
        alive = rows["alive"].to_numpy(bool)
        live = rows["phase"].astype(str).to_numpy() == "live"
        speed = np.hypot(rows["vx"].to_numpy(float), rows["vy"].to_numpy(float))
        inspect = f.inspect_rhythm(tick[f.rising(rows["btn_inspect"].to_numpy(bool) & alive)], starts)
        scroll = tick[rows["btn_scroll_jump"].to_numpy(bool) & alive]
        contiguous = np.r_[False, np.diff(tick) == 1]
        out[sid] = {
            "pitch": f.pitch_histogram(rows["pitch"].to_numpy(), alive & live & (speed >= f.STILL_SPEED)),
            "inspect": np.r_[inspect["first"], inspect["interval"],
                             inspect["rounds"] - inspect["rounds_with_inspect"]],
            "jump": np.r_[f.jump_bursts(scroll)["length_hist"],
                          f.rising(rows["btn_jump"].to_numpy(bool) & alive).sum()],
            "movement": f.transition_counts(
                f.movement_states(rows["vx"], rows["vy"], rows["yaw"], alive & live & contiguous)).ravel(),
        }
    return out


def columns() -> list[str]:
    return [f"{g}.{i}" for g in GROUPS for i in range(SIZES[g])]


def held_out(path: Path) -> bool:
    """The held-out PGL Major Singapore 2026 maps (experiments/heldout_singapore/) are never read."""
    text = str(path.resolve()).lower()
    return "heldout" in text or "singapore" in text


def map_table(vectors: dict[str, dict[str, np.ndarray]]) -> pd.DataFrame:
    for g in GROUPS:  # every size is checked: a changed histogram would shift every column after it
        assert all(len(np.asarray(v[g]).ravel()) == SIZES[g] for v in vectors.values()), g
    rows = [[sid, *np.concatenate([np.asarray(v[g], float).ravel() for g in GROUPS])]
            for sid, v in vectors.items()]
    return pd.DataFrame(rows, columns=["player", *columns()])


def extract(ticks: Path, out: Path) -> int:
    """Writes one CSV per map folder <ticks>/<match>/<map_game>/ticks.parquet. Returns the map count."""
    folders = sorted(p.parent for p in ticks.glob("*/*/ticks.parquet"))
    refused = [str(d) for d in folders if held_out(d)]
    if held_out(ticks) or refused:
        raise SystemExit(f"refusing held-out tick tables: {refused or [str(ticks)]}")
    split_parts = sorted(str(p) for p in ticks.glob("*/*/ticks-p*.parquet"))
    if split_parts:
        raise SystemExit(f"split recordings are not supported by the count extraction: {split_parts}")
    out.mkdir(parents=True, exist_ok=True)
    names = []
    for folder in folders:
        name = f"{folder.parent.name}__{folder.name}"
        map_table(map_vectors(folder)).to_csv(out / f"{name}.csv", index=False)
        names.append(f"{name}.csv")
        print(f"  {name}", file=sys.stderr, flush=True)
    source = {"ticks": str(ticks), "maps": len(folders), "files": names}
    (out / SOURCE).write_text(json.dumps(source, indent=2) + "\n")
    return len(folders)


def extraction_files(path: Path) -> list[Path]:
    """The CSVs of the last extraction into `path`: those source.json lists. An older source.json without
    the list must match the folder's CSV count. With no source.json (CSVs written by hand), every CSV."""
    found = sorted(path.glob("*__*.csv"))
    record = path / SOURCE
    if not record.exists():
        return found
    source = json.loads(record.read_text())
    if "files" not in source:
        if len(found) != source["maps"]:
            raise SystemExit(f"{path}: {len(found)} count CSVs but {SOURCE} records {source['maps']} maps; "
                             "extract again into an empty folder")
        return found
    files = [path / name for name in source["files"]]
    missing = [str(f) for f in files if not f.exists()]
    if missing:
        raise SystemExit(f"{path}: CSVs listed in {SOURCE} are missing: {missing}")
    return files


# ---------- loading ----------

def load_counts(groups: list[str], path: Path = COUNTS) -> pd.DataFrame:
    """Count columns of `groups`, indexed by (player, map_game) with map_game = '<match>/<map_game>', the
    index of evaluate.load_fingerprints. Only the CSVs of the last extraction (extraction_files). Empty
    (no rows) when no CSV exists."""
    files = extraction_files(path)
    wanted = [c for c in columns() if c.split(".")[0] in groups]
    if not files:
        return pd.DataFrame(columns=wanted, index=pd.MultiIndex.from_arrays([[], []],
                                                                              names=["player", "map_game"]))
    frames = []
    for csv in files:
        match, map_game = csv.stem.split("__", 1)
        table = pd.read_csv(csv, dtype={"player": str})
        index = pd.MultiIndex.from_arrays([table["player"], [f"{match}/{map_game}"] * len(table)],
                                          names=["player", "map_game"])
        frames.append(table[wanted].set_axis(index))
    return pd.concat(frames).astype(float)


def block(frame: pd.DataFrame, group: str) -> np.ndarray:
    """(rows, bins) counts of one group."""
    return frame[[f"{group}.{i}" for i in range(SIZES[group])]].to_numpy(float)


# ---------- distances ----------

def js(p: np.ndarray, q: np.ndarray) -> np.ndarray:
    """Row-wise Jensen-Shannon distance (base 2, in [0, 1]) of counts or probabilities; NaN where a row
    is empty. The same value as experiments/tick_features/run.py js()."""
    p, q = np.atleast_2d(np.asarray(p, float)), np.atleast_2d(np.asarray(q, float))
    ps, qs = p.sum(axis=1, keepdims=True), q.sum(axis=1, keepdims=True)
    empty = (ps[:, 0] == 0) | (qs[:, 0] == 0)
    with np.errstate(divide="ignore", invalid="ignore"):
        p, q = p / ps, q / qs
        m = (p + q) / 2
        kl = (np.where(p > 0, p * np.log2(p / m), 0.0).sum(axis=1)
              + np.where(q > 0, q * np.log2(q / m), 0.0).sum(axis=1))
    out = np.sqrt(np.maximum(kl, 0.0) / 2)
    out[empty] = np.nan
    return out


def movement(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Row-wise symmetrised weighted row divergence of flattened 27 x 27 counts; NaN where a row is empty.
    The same value as experiments/tick_features/run.py tick_distance('movement')."""
    a, b = np.atleast_2d(np.asarray(a, float)), np.atleast_2d(np.asarray(b, float))
    out = np.full(len(a), np.nan)
    for r, (flat_a, flat_b) in enumerate(zip(a, b, strict=True)):
        if flat_a.sum() > 0 and flat_b.sum() > 0:
            x, y = flat_a.reshape(27, 27), flat_b.reshape(27, 27)
            out[r] = (f.transition_divergence(x, y) + f.transition_divergence(y, x)) / 2
    return out


def distance(group: str, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Row-wise distance of one group between two (rows, bins) arrays of counts."""
    return movement(a, b) if group == "movement" else js(a, b)


# ---------- profiles ----------

def blend(cell: np.ndarray, maps: int, total: np.ndarray, k: float) -> np.ndarray:
    """A per-map profile: the counts of the player's maps on the query's map (`cell`, summed over his
    `maps` maps there) blended into his summed counts (`total`) with features.shrink_counts, w = n / (n + k),
    n = maps. Returned in the scale of `total`, so a count distance smooths it like summed counts.
    No map there, or k = inf: `total` itself."""
    cell, total = np.asarray(cell, float), np.asarray(total, float)
    if maps == 0 or not np.isfinite(k) or cell.sum() == 0:
        return total
    probs = f.shrink_counts(cell * (maps / cell.sum()), total, k)
    return probs * total.sum()


def straub_k(rows: pd.DataFrame, group: str) -> float:
    """One k per group for the Bühlmann-Straub configuration: the exact Bühlmann-Straub k of every bin's
    relative frequency per map (evaluate.buhlmann_straub_k), the median over the bins where it is finite;
    inf when none is (the map adds nothing)."""
    import evaluate as ev  # noqa: PLC0415  extraction runs without the evaluation modules
    counts = block(rows, group)
    totals = counts.sum(axis=1, keepdims=True)
    keep = totals[:, 0] > 0
    if keep.sum() < 2:
        return np.inf
    freq = pd.DataFrame(counts[keep] / totals[keep], index=rows.index[keep])
    freq = freq.loc[:, freq.std() > 0]
    if freq.empty:
        return np.inf
    k = ev.buhlmann_straub_k(freq).to_numpy(float)
    k = k[np.isfinite(k)]
    return float(np.median(k)) if len(k) else np.inf


def main() -> None:
    cli = argparse.ArgumentParser(description="Per-map count vectors of the tick groups, for the benchmark.")
    cli.add_argument("--ticks", type=Path, default=TICKS, help="tick tables (default: %(default)s)")
    cli.add_argument("--out", type=Path, default=COUNTS, help="output folder (default: %(default)s)")
    args = cli.parse_args()
    n = extract(args.ticks, args.out)
    print(f"{n} maps written to {args.out}")


if __name__ == "__main__":
    main()
