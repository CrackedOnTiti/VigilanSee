# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1"]
# ///
"""Step 3 of the full-dataset rebuild: the committed manifest and the transfer list.

manifest.csv: one row per map fetch.py processed (data/full_dataset/done/*.json): dataset, revision,
license, file path in the dataset, size, sha256, map, patch, event, teams, date, HLTV match id, local
match folder and map name, status, and the public player names HLTV lists. No SteamID.

transfers.json: {in-game name: [before match folders, after match folders]}, the format
experiments/tick_features/run.py reads, from the extracted fingerprints. Teams are rosters: two
5-player groups sharing 3 or more players are one team (ml/evaluate.py merge_rebrands). A transfer
player has maps with two or more teams; "before" is his first team (by first date), "after" his last.
A player whose in-game name changes between matches, or whose name another player also uses, is left
out and counted, since run.py finds transfer players by name.

Team names. Some servers write no team name into the demo, so its fingerprints have an empty team and
fetch.py records the map as failed. HLTV's metadata lists the two rosters but in a random order (about
half the maps each way), so it cannot name them. Instead, each roster of such a map takes the name its
players carry on the other maps of the set: the name of the named group sharing 3 or more players with it
(the roster rule above), the one most often seen. Players in neither HLTV roster (a spectator or a
caster slot) are dropped. The map then counts as ok, with status "ok, team names from rosters". If one of
its two rosters finds no name, the map stays failed and is left out.
Only rosters named by their own demo (status "ok") supply names; a roster named this way never does. Each
run names again every map without a demo team name, including those named by an earlier run, which go back
to their earlier status if no name is found now. So the result depends only on the set of maps, not on how
many runs came before (experiments/full_dataset_all/ runs this at every checkpoint).

Player names. A demo carries each player's in-game name, which can change between matches (sponsor
tags), and run.py finds transfer players by name. So every fingerprint row takes the player's HLTV name
instead: the name HLTV's roster lists for that SteamID, the one most often seen. That is also the public
name the committed files use.

Usage (repo root): uv run experiments/full_dataset/manifest.py
"""
import collections
import itertools
import json
import re
from pathlib import Path

import pandas as pd

BASE = Path("data/full_dataset")
DONE, FINGERPRINTS, META = BASE / "done", BASE / "fingerprints", BASE / "meta"
TICKS, EXCLUDED = BASE / "ticks", BASE / "excluded"
TREE = BASE / "tree.json"
HERE = Path("experiments/full_dataset")
MANIFEST, TRANSFERS, COUNTS = HERE / "manifest.csv", HERE / "transfers.json", HERE / "transfer_counts.csv"
DATASET_COUNTS = HERE / "dataset_counts.csv"
STEAMID = re.compile(r"7656119\d{10}")
COLUMNS = ["dataset", "revision", "license", "file_path", "size", "sha256", "map", "patch", "event", "team1",
           "team2", "match_date", "hltv_match_id", "match", "map_game", "status", "tick_rows", "players"]


def manifest() -> pd.DataFrame:
    rows = [json.loads(p.read_text()) for p in sorted(DONE.glob("*.json"))]
    table = pd.DataFrame(rows).reindex(columns=COLUMNS)
    # A map whose first check failed has no size or sha256 in its record (fetch.py stored them only on
    # success). The Hub's tree gives both: size and LFS sha256, the hash fetch.py checks on download.
    tree = {f["path"]: f["lfs"] for f in json.loads(TREE.read_text()) if f.get("lfs")}
    missing = table["sha256"].isna()
    table.loc[missing, "size"] = table.loc[missing, "file_path"].map(lambda f: tree[f]["size"])
    table.loc[missing, "sha256"] = table.loc[missing, "file_path"].map(lambda f: tree[f]["oid"])
    table["size"] = table["size"].astype("int64")
    table["players"] = table["players"].str.replace(";", ", ")
    return table.sort_values(["match_date", "match", "map_game"])


def roster_teams(fp: pd.DataFrame) -> pd.Series:
    """Team id of each (map, team name) group: groups sharing >= 3 players are one team."""
    groups = fp.groupby(["demo_key", "team"])["player"].apply(frozenset)
    unique = sorted(set(groups), key=sorted)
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
    index = {g: find(i) for i, g in enumerate(unique)}
    return groups.map(index)


def transfers(ok: set[str]) -> tuple[dict, dict]:
    frames = []
    for csv in sorted(FINGERPRINTS.glob("*.csv")):
        if csv.stem not in ok:
            continue
        t = pd.read_csv(csv, dtype={"player": str}, usecols=["player", "name", "team", "match", "played_on"])
        frames.append(t.assign(demo_key=csv.stem))
    fp = pd.concat(frames, ignore_index=True)
    team = roster_teams(fp)
    fp["team_id"] = [team[k, t] for k, t in zip(fp["demo_key"], fp["team"], strict=True)]
    names_of = fp.groupby("player")["name"].unique()
    ids_of = fp.groupby(fp["name"].str.lower())["player"].unique()
    moves, counts = {}, collections.Counter()
    for player, rows in fp.groupby("player"):
        if rows["team_id"].nunique() < 2:
            continue
        counts["transfer players"] += 1
        names = names_of[player]
        if len(names) != 1:
            counts["left out: in-game name changes between maps"] += 1
            continue
        if len(ids_of[names[0].lower()]) != 1:
            counts["left out: in-game name shared with another player"] += 1
            continue
        first = rows.groupby("team_id")["played_on"].min().sort_values(kind="stable")
        before = sorted(rows.loc[rows["team_id"] == first.index[0], "match"].unique())
        after = sorted(rows.loc[rows["team_id"] == first.index[-1], "match"].unique())
        if set(before) & set(after):
            counts["left out: a match with both teams"] += 1
            continue
        moves[names[0]] = [before, after]
        counts["kept"] += 1
    return dict(sorted(moves.items(), key=lambda kv: kv[0].lower())), dict(counts)


def read_meta(files: list[str]) -> dict[str, list]:
    """The HLTV rosters (two groups of players with their SteamIDs) of the given dataset files."""
    frames = [pd.read_parquet(f, columns=["file_name", "teams"]) for f in sorted(META.glob("*.parquet"))]
    meta = pd.concat(frames).set_index("file_name")["teams"]
    return {f: list(meta[f]) for f in files}


ROSTER_NAMED = "ok, team names from rosters"
BEFORE = "status_before_roster_names"  # the status a map had before its rosters were named


def roster_names(groups: list[frozenset], named: list[tuple[frozenset, str]]) -> list[str] | None:
    """The team name of each of the two rosters, or None if one has none or both get the same name."""
    names = []
    for g in groups:
        seen = collections.Counter(team for roster, team in named if len(roster & g) >= 3)
        names.append(seen.most_common(1)[0][0] if seen else None)
    if None in names or names[0] == names[1]:
        return None
    return names


def fill_team_names() -> int:
    """Names the rosters of the maps whose demo has no team name (see the module text). Returns how many
    maps are named this way after the run. Rewrites only their fingerprint CSVs and done records, in data/."""
    records = {p: json.loads(p.read_text()) for p in sorted(DONE.glob("*.json"))}
    unnamed = {p: r for p, r in records.items()
               if re.search(r"teams [01]$", r["status"]) or r["status"] == ROSTER_NAMED}
    if not unnamed:
        return 0
    named = []
    for p, r in records.items():
        if r["status"] == "ok":  # named by its own demo
            fp = pd.read_csv(FINGERPRINTS / f"{p.stem}.csv", dtype={"player": str},
                             usecols=["player", "team"])
            named += [(frozenset(g["player"]), team) for team, g in fp.dropna().groupby("team")]
    meta = read_meta([r["file_path"] for r in unnamed.values()])
    fixed = 0
    for p, r in unnamed.items():
        csv = FINGERPRINTS / f"{p.stem}.csv"
        if not csv.exists():  # set aside by an earlier run
            continue
        groups = [frozenset(str(int(x["steamid"])) for x in g["players"]) for g in meta[r["file_path"]]]
        names = roster_names(groups, named)
        if names is None:
            if r["status"] == ROSTER_NAMED:  # named by an earlier run, not any more
                before = r.get(BEFORE, "failed: no team name found from rosters, teams 0")
                p.write_text(json.dumps({**r, "status": before}, indent=1) + "\n")
            continue
        fp = pd.read_csv(csv, dtype={"player": str})
        team_of = {player: name for g, name in zip(groups, names, strict=True) for player in g}
        fp = fp[fp["player"].isin(team_of)]
        fp = fp.assign(team=fp["player"].map(team_of))
        fp.to_csv(csv, index=False)
        fixed_record = r | {"status": ROSTER_NAMED, "player_rows": len(fp), "fingerprint_teams": names,
                            BEFORE: r.get(BEFORE, r["status"])}
        p.write_text(json.dumps(fixed_record, indent=1) + "\n")
        fixed += 1
    return fixed


def use_hltv_names() -> int:
    """Sets every fingerprint row's name to the player's HLTV name. Returns the rows changed."""
    records = {p: json.loads(p.read_text()) for p in sorted(DONE.glob("*.json"))}
    records = {p: r for p, r in records.items() if r["status"].startswith("ok")}
    meta = read_meta([r["file_path"] for r in records.values()])
    seen = collections.defaultdict(collections.Counter)
    for teams in meta.values():
        for g in teams:
            for x in g["players"]:
                seen[str(int(x["steamid"]))][x["name"]] += 1
    name_of = {player: names.most_common(1)[0][0] for player, names in seen.items()}
    changed = 0
    for p in records:
        csv = FINGERPRINTS / f"{p.stem}.csv"
        fp = pd.read_csv(csv, dtype={"player": str})
        hltv = fp["player"].map(name_of).fillna(fp["name"])
        if (diff := int((hltv != fp["name"]).sum())):
            fp.assign(name=hltv).to_csv(csv, index=False)
            changed += diff
    return changed


def set_aside_failed() -> int:
    """Moves the tick tables and fingerprints of every map not ok to data/full_dataset/excluded/, so the
    experiments, which read every file in those folders, never see them. Returns the maps moved."""
    moved = 0
    for p in sorted(DONE.glob("*.json")):
        if json.loads(p.read_text())["status"].startswith("ok"):
            continue
        match, stem = p.stem.split("__", 1)
        for source, target in ((FINGERPRINTS / f"{p.stem}.csv", EXCLUDED / "fingerprints" / f"{p.stem}.csv"),
                               (TICKS / match / stem, EXCLUDED / "ticks" / match / stem)):
            if source.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                source.replace(target)
                moved += source == FINGERPRINTS / f"{p.stem}.csv"
        if (TICKS / match).exists() and not any((TICKS / match).iterdir()):
            (TICKS / match).rmdir()
    return moved


def dataset_counts(table: pd.DataFrame, moves: dict) -> pd.DataFrame:
    """What the set holds, for SUMMARY.md: maps by status, matches, events, players, dates, map names."""
    good = table[table["status"].str.startswith("ok")]
    players = set()
    for csv in FINGERPRINTS.glob("*.csv"):
        players |= set(pd.read_csv(csv, dtype={"player": str}, usecols=["player"])["player"])
    rows = [("maps listed", len(table)), ("maps ok", len(good)),
            ("maps ok, team names from rosters", int((good["status"] != "ok").sum())),
            ("maps left out: no team name", len(table) - len(good)),
            ("matches listed", table["match"].nunique()), ("matches ok", good["match"].nunique()),
            ("events ok", good["event"].nunique()),
            ("players ok", len(players)), ("transfer players in transfers.json", len(moves)),
            ("first match date", good["match_date"].min()[:10]),
            ("last match date", good["match_date"].max()[:10]),
            ("patches", ";".join(sorted(good["patch"].astype(str).unique()))),
            ("demo bytes downloaded", int(table["size"].sum()))]
    rows += [(f"maps ok on {name}", n) for name, n in good["map"].value_counts().sort_index().items()]
    return pd.DataFrame(rows, columns=["count", "value"])


def main() -> None:
    print(f"team names filled from rosters: {fill_team_names()} map(s)")
    print(f"maps set aside (not ok): {set_aside_failed()}")
    print(f"fingerprint rows renamed to the HLTV name: {use_hltv_names()}")
    table = manifest()
    good = table["status"].str.startswith("ok")
    ok = set(table.loc[good, "match"] + "__" + table.loc[good, "map_game"])
    moves, counts = transfers(ok)
    HERE.mkdir(parents=True, exist_ok=True)
    table.to_csv(MANIFEST, index=False)
    TRANSFERS.write_text(json.dumps(moves, indent=1, ensure_ascii=False) + "\n")
    pd.Series(counts, name="players").rename_axis("transfer players").to_csv(COUNTS)
    dataset_counts(table, moves).to_csv(DATASET_COUNTS, index=False)
    for path in (MANIFEST, TRANSFERS, COUNTS, DATASET_COUNTS):  # no SteamID may reach a committed file
        if STEAMID.search(path.read_text()):
            path.unlink()
            raise SystemExit(f"{path} holds a SteamID: removed")
    print(f"{len(table)} maps ({good.sum()} ok), {table['match'].nunique()} matches; "
          f"transfers: {counts}")
    print(f"Written: {MANIFEST}, {TRANSFERS}, {COUNTS}, {DATASET_COUNTS}")


if __name__ == "__main__":
    main()
