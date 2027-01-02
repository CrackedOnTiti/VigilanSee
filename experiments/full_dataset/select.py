# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Step 1 of the full-dataset rebuild (issues #43, #98): choose the maps to download.

Source: the metadata Parquet of blanchon/opencs2_dataset_demo (CC BY 4.0), one row per HLTV demo, read
from data/full_dataset/meta/ (download it first, see SUMMARY.md). Nothing here reads a demo.

Rules, in order:
1. Professional matches only: every map of the dataset comes from HLTV's results page.
2. Never a PGL Major Singapore 2026 map: an event whose name contains "Singapore" or "Major" is refused
   (the held-out set, experiments/heldout_singapore/). The run stops if one would be chosen.
3. Maps whose roster is not two groups of 5 or 6 players are skipped (broken metadata).
4. Teams are rosters: two 5-player groups sharing 3 or more players are one team (the rule of
   ml/evaluate.py merge_rebrands). A transfer player appears in two or more teams.
5. Whole matches only (the leave-one-match-out row needs every map of a match). Greedy: each round takes
   the match that adds the most missing (transfer player, team) matches, up to MATCHES_PER_TEAM per
   pair; ties go to the most recent match, then the HLTV id. It stops when no transfer pair needs a match.
   Then, up to TARGET_MAPS, it adds the matches that give the most maps to players already chosen with
   fewer than MIN_MATCHES matches.
All maps share one patch (14141), so "recent" can only mean the match date.

Writes data/full_dataset/selection.csv (with SteamIDs, never committed) and
experiments/full_dataset/selection_counts.csv (counts only).

--all (experiments/full_dataset_all/): rules 1 to 3 only, rules 4 and 5 dropped. Every demo with two
rosters of 5 or 6 players is chosen, except the held-out events of rule 2 (checked again on the output).
Writes data/full_dataset/selection_all.csv and experiments/full_dataset_all/selection_counts.csv.

Usage (repo root): uv run experiments/full_dataset/select.py [--all]
"""
import collections
import itertools
import re
from pathlib import Path

import pandas as pd

META = Path("data/full_dataset/meta")
OUT = Path("data/full_dataset/selection.csv")
COUNTS = Path("experiments/full_dataset/selection_counts.csv")  # committed: counts only, no ID
ALL_OUT = Path("data/full_dataset/selection_all.csv")
ALL_COUNTS = Path("experiments/full_dataset_all/selection_counts.csv")  # committed: counts only, no ID
MATCHES_PER_TEAM = 2  # a transfer player's matches wanted with each of his teams
MIN_MATCHES = 3  # matches wanted for every chosen player (the profile rows need other matches)
TARGET_MAPS = 200
HELD_OUT = re.compile(r"singapore|major", re.IGNORECASE)
COLUMNS = ["file_name", "match_id", "event", "team1", "team2", "match_date", "map_index", "map_name",
           "patch_version", "format", "teams"]


def load(meta: Path = META) -> pd.DataFrame:
    d = pd.concat([pd.read_parquet(f, columns=COLUMNS) for f in sorted(meta.glob("*.parquet"))])
    d = d[d["teams"].map(lambda t: len(t) == 2 and all(5 <= len(g["players"]) <= 6 for g in t))]
    return d.sort_values(["match_date", "match_id", "map_index"]).reset_index(drop=True)


def rosters(d: pd.DataFrame) -> tuple[list[list[frozenset]], dict[frozenset, int]]:
    """Per map its two player groups, and each distinct group's team id (groups sharing >= 3 players)."""
    per_map = [[frozenset(int(p["steamid"]) for p in g["players"]) for g in t] for t in d["teams"]]
    unique = sorted({g for groups in per_map for g in groups}, key=sorted)
    parent = list(range(len(unique)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    by_player = collections.defaultdict(list)
    for i, g in enumerate(unique):
        for p in g:
            by_player[p].append(i)
    for ids in by_player.values():
        for a, b in itertools.combinations(ids, 2):
            if len(unique[a] & unique[b]) >= 3:
                parent[find(a)] = find(b)
    return per_map, {g: find(i) for i, g in enumerate(unique)}


def select(d: pd.DataFrame) -> pd.DataFrame:
    per_map, team = rosters(d)
    d = d.assign(groups=per_map)
    plays = collections.defaultdict(lambda: collections.defaultdict(set))  # player -> team -> matches
    in_match = collections.defaultdict(set)  # match -> (player, team)
    for mid, groups in zip(d["match_id"], d["groups"], strict=True):
        for g in groups:
            for p in g:
                plays[p][team[g]].add(mid)
                in_match[mid].add((p, team[g]))
    transfer = {p for p, teams in plays.items() if len(teams) >= 2}
    last = d.groupby("match_id")["match_date"].max()
    maps = d.groupby("match_id").size()
    chosen: list[str] = []
    have = collections.Counter()  # (player, team) -> chosen matches

    def best(gain) -> str | None:
        scores = {m: gain(m) for m in in_match if m not in chosen}
        scores = {m: s for m, s in scores.items() if s > 0}
        if not scores:
            return None
        return max(scores, key=lambda m: (scores[m], last[m], m))

    def transfer_gain(m: str) -> int:
        return sum(1 for p, t in in_match[m] if p in transfer and have[p, t] < MATCHES_PER_TEAM)

    def player_gain(m: str) -> int:
        per_player = collections.Counter()
        for (p, _), n in have.items():
            per_player[p] += n
        return sum(1 for p, _ in in_match[m] if 0 < per_player[p] < MIN_MATCHES)

    for gain in (transfer_gain, player_gain):
        while (m := best(gain)) is not None and (gain is transfer_gain
                                                 or maps[chosen].sum() + maps[m] <= TARGET_MAPS):
            chosen.append(m)
            have.update(in_match[m])
    out = d[d["match_id"].isin(chosen)].drop(columns=["groups"])
    if (bad := out["event"][out["event"].str.contains(HELD_OUT)]).any():
        raise SystemExit(f"held-out event chosen: {sorted(set(bad))}")
    return out.assign(order=out["match_id"].map({m: i for i, m in enumerate(chosen)}))


def counts(meta: pd.DataFrame, valid: pd.DataFrame, out: pd.DataFrame, transfers: int, both: int,
           in_dataset: int) -> pd.DataFrame:
    rows = [("demos in the dataset", len(meta)), ("demos with two rosters of 5 or 6", len(valid)),
            ("dataset patches", ";".join(sorted(meta["patch_version"].astype(str).unique()))),
            ("dataset first date", str(meta["match_date"].min())[:10]),
            ("dataset last date", str(meta["match_date"].max())[:10]),
            ("held-out events in the dataset", int(meta["event"].str.contains(HELD_OUT).sum())),
            ("transfer players in the dataset", in_dataset),
            ("maps chosen", len(out)), ("matches chosen", out["match_id"].nunique()),
            ("events chosen", out["event"].nunique()), ("transfer players chosen", transfers),
            (f"transfer players chosen with >= {MATCHES_PER_TEAM} matches on two teams", both)]
    return pd.DataFrame(rows, columns=["count", "value"])


def transfer_players(d: pd.DataFrame) -> tuple[int, int]:
    per_map, team = rosters(d)
    plays = collections.defaultdict(lambda: collections.defaultdict(set))
    for mid, groups in zip(d["match_id"], per_map, strict=True):
        for g in groups:
            for p in g:
                plays[p][team[g]].add(mid)
    transfers = [p for p, t in plays.items() if len(t) >= 2]
    both = [p for p in transfers if sum(len(m) >= MATCHES_PER_TEAM for m in plays[p].values()) >= 2]
    return len(transfers), len(both)


def select_all(d: pd.DataFrame) -> pd.DataFrame:
    """--all: every map load() kept (two rosters of 5 or 6), held-out events refused, in date order."""
    out = d[~d["event"].str.contains(HELD_OUT)]
    if out["event"].str.contains(HELD_OUT).any() or out["file_name"].str.contains(HELD_OUT).any():
        raise SystemExit("held-out map chosen")
    return out.assign(order=range(len(out)))


def main(everything: bool = False) -> None:
    global OUT, COUNTS
    if everything:
        OUT, COUNTS = ALL_OUT, ALL_COUNTS
    meta = pd.concat([pd.read_parquet(f, columns=COLUMNS) for f in sorted(META.glob("*.parquet"))])
    d = load()
    if d["event"].str.contains(HELD_OUT).any():
        d = d[~d["event"].str.contains(HELD_OUT)]
    out = select_all(d) if everything else select(d)
    transfers, both = transfer_players(out)
    print(f"{len(out)} maps, {out['match_id'].nunique()} matches, {out['event'].nunique()} events, "
          f"{transfers} transfer players ({both} with >= {MATCHES_PER_TEAM} matches on two teams)")
    COUNTS.parent.mkdir(parents=True, exist_ok=True)
    counts(meta, d, out, transfers, both, transfer_players(d)[0]).to_csv(COUNTS, index=False)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out.drop(columns=["teams"]).assign(
        players=[";".join(f"{p['name']}={int(p['steamid'])}" for g in t for p in g["players"])
                 for t in out["teams"]]).sort_values(["order", "map_index"]).to_csv(OUT, index=False)
    print(f"Written: {OUT}")


if __name__ == "__main__":
    import argparse
    cli = argparse.ArgumentParser(description="Choose the maps to download.")
    cli.add_argument("--all", action="store_true", help="every usable map (experiments/full_dataset_all/)")
    main(cli.parse_args().all)
