# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pyarrow==26.0.1", "numpy==2.5.5"]
# ///
"""Compare the Parquet tables of two extractions (the Python reference and the Rust extractor).

Usage (repo root):
  uv run vigilansee-extract/check/compare.py --python <dir> --rust <dir> \
      [--out vigilansee-extract/check/comparison.csv] [--checksums vigilansee-extract/check/checksums.csv]

Both folders are extraction outputs (<dir>/<match>/<map_game>/{ticks,events,demo}[-pN].parquet).
For every demo and table, one row per column, then one row for the table itself:
  rows        row counts of both files
  dtype       Arrow type and nullability of both files (schema metadata is ignored: pyarrow
              stores pandas metadata, the Rust writer does not)
  nulls       null counts of both files
  mismatches  rows whose value differs, rows compared in file order. Floats are compared bit for
              bit (a null and a NaN differ), dictionary columns by their decoded text.
  status      ok when rows, dtype, nulls and every value are equal
The table row also checks the row keys: (tick, steamid) for ticks and steamid for demo are unique and
sorted in both files, and equal row by row. events has no unique key; its rows are compared in file
order, so its order is checked too.

Before any value, an inventory check fails (exit code 1, nothing written) on: a root that is not a
folder or holds no table, a leftover .writing-<part> marker (an interrupted extraction), and a table
of a demo part that is present on one side only or missing on both sides.

--checksums writes one sha256 per demo and table, over the canonical form of each table: every
column in schema order, rows sorted by the row key (ticks: tick, steamid; events: every column in
order; demo: steamid), values as text (floats as the hex of their bits, null as \\N), one line per
row. Both extractions must give the same checksum; the file records both.
Exit code 1 when any row of the comparison is not ok.
"""
import argparse
import csv
import hashlib
import sys
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

TABLES = ("ticks", "events", "demo")
KEYS = {"ticks": ["tick", "steamid"], "demo": ["steamid"], "events": None}


def files(root: Path) -> dict[tuple[str, str], Path]:
    """(demo folder relative to root, file name) -> path, for the three tables only (the Rust
    extractor also writes fingerprint[-pN].parquet, compared by compare_fingerprint.py)."""
    return {(str(p.parent.relative_to(root)), p.name): p for p in sorted(root.glob("*/*/*.parquet"))
            if p.name.split("-p")[0].removesuffix(".parquet") in TABLES}


def inventory(roots: dict[str, Path]) -> list[str]:
    """Problems that make a comparison meaningless, found before reading any value."""
    problems = []
    found: dict[str, dict[tuple[str, str], set[str]]] = {}
    for side, root in roots.items():
        tables = found[side] = {}
        if not root.is_dir():
            problems.append(f"{side}: {root} is not a folder")
            continue
        for marker in sorted(root.glob("*/*/.writing*")):
            problems.append(f"{side}: interrupted extraction, {marker.relative_to(root)} left")
        for path in root.glob("*/*/*.parquet"):
            table, _, part = path.stem.partition("-p")
            if table in TABLES:
                tables.setdefault((str(path.parent.relative_to(root)), part), set()).add(table)
        if not tables:
            problems.append(f"{side}: no table under {root}")
    for folder, part in sorted(set().union(*found.values())):
        where = f"{folder}" + (f" part {part}" if part else "")
        for table in TABLES:
            sides = [side for side in roots if table in found[side].get((folder, part), set())]
            if not sides:
                problems.append(f"{where}: {table} missing on both sides")
            elif len(sides) < len(roots):
                problems.append(f"{where}: {table} only in {sides[0]}")
    return problems


def plain(column: pa.ChunkedArray) -> pa.ChunkedArray:
    """Dictionary columns decoded to text, so that two different dictionaries compare by value."""
    if pa.types.is_dictionary(column.type):
        return column.cast(column.type.value_type)
    return column


def as_list(column: pa.ChunkedArray) -> list:
    """Values for an exact comparison: floats as the integer view of their bits, null as None."""
    column = plain(column)
    if pa.types.is_floating(column.type):
        values = column.to_numpy(zero_copy_only=False)
        width = {4: np.uint32, 8: np.uint64}[values.dtype.itemsize]
        bits = values.astype(values.dtype).view(width).tolist()
        valid = pc.is_valid(column).to_numpy(zero_copy_only=False)
        return [b if v else None for b, v in zip(bits, valid, strict=True)]
    return column.to_pylist()


def text(value) -> str:
    return "\\N" if value is None else str(value)


def canonical_sha256(table: pa.Table, name: str) -> str:
    columns = {c: as_list(table.column(c)) for c in table.column_names}
    for c, f in zip(table.column_names, table.schema, strict=True):
        if pa.types.is_floating(f.type):  # hex of the bits, fixed width
            width = 8 if f.type.bit_width == 32 else 16
            columns[c] = [None if v is None else f"{v:0{width}x}" for v in columns[c]]
    rows = list(zip(*columns.values(), strict=True)) if columns else []
    key = KEYS[name]
    if key is None:
        rows.sort(key=lambda r: tuple((v is not None, text(v)) for v in r))
    else:
        at = [table.column_names.index(k) for k in key]
        rows.sort(key=lambda r: tuple(r[i] for i in at))
    digest = hashlib.sha256()
    digest.update(("\t".join(table.column_names) + "\n").encode())
    for row in rows:
        digest.update(("\t".join(text(v) for v in row) + "\n").encode())
    return digest.hexdigest()


def key_check(a: pa.Table, b: pa.Table, name: str) -> str:
    key = KEYS[name]
    if key is None:
        return "no unique key: rows compared in file order"
    problems = []
    for side, t in (("python", a), ("rust", b)):
        rows = list(zip(*(as_list(t.column(k)) for k in key), strict=True))
        if len(set(rows)) != len(rows):
            problems.append(f"{side}: duplicate keys")
        if rows != sorted(rows):
            problems.append(f"{side}: not sorted by {', '.join(key)}")
    return "; ".join(problems) or f"unique and sorted by {', '.join(key)}"


def compare_table(demo: str, fname: str, a: pa.Table, b: pa.Table) -> list[dict]:
    name = fname.split("-p")[0].removesuffix(".parquet")
    out = []
    for field in a.schema:
        c = field.name
        row = {"demo": demo, "file": fname, "column": c, "rows_python": a.num_rows, "rows_rust": b.num_rows,
               "dtype_python": f"{field.type}{'' if field.nullable else ' not null'}"}
        if c not in b.column_names:
            out.append({**row, "dtype_rust": "absent", "status": "column missing in rust"})
            continue
        fb = b.schema.field(c)
        row["dtype_rust"] = f"{fb.type}{'' if fb.nullable else ' not null'}"
        row["nulls_python"], row["nulls_rust"] = a.column(c).null_count, b.column(c).null_count
        if a.num_rows == b.num_rows:
            va, vb = as_list(a.column(c)), as_list(b.column(c))
            diff = [i for i, (x, y) in enumerate(zip(va, vb, strict=True)) if x != y]
            row["mismatches"] = len(diff)
            row["first_mismatch_row"] = diff[0] if diff else ""
            if diff:
                row["example"] = f"{va[diff[0]]!r} vs {vb[diff[0]]!r}"
        same = (row["dtype_python"] == row["dtype_rust"] and a.num_rows == b.num_rows
                and row["nulls_python"] == row["nulls_rust"] and row.get("mismatches") == 0)
        row["status"] = "ok" if same else "differs"
        out.append(row)
    extra = [c for c in b.column_names if c not in a.column_names]
    order_same = a.column_names == b.column_names
    schema_same = pa.schema(list(a.schema)).equals(pa.schema(list(b.schema)))
    keys = key_check(a, b, name)
    status = "ok" if (order_same and schema_same and not extra and "python:" not in keys and "rust:" not in keys
                      and all(r["status"] == "ok" for r in out)) else "differs"
    out.append({"demo": demo, "file": fname, "column": "(table)", "rows_python": a.num_rows,
                "rows_rust": b.num_rows, "example": f"keys: {keys}; same column order: {order_same}; "
                f"same schema without metadata: {schema_same}; extra rust columns: {extra}", "status": status})
    return out


def main(python: Path, rust: Path, out: Path, checksums: Path | None) -> int:
    problems = inventory({"python": python, "rust": rust})
    if problems:
        print(f"inventory: {len(problems)} problems, no value compared")
        for problem in problems:
            print("  ", problem)
        return 1
    fa, fb = files(python), files(rust)
    rows, sums = [], []
    for key in sorted(set(fa) | set(fb)):
        demo, fname = key
        if key not in fa or key not in fb:
            rows.append({"demo": demo, "file": fname, "column": "(table)",
                         "status": f"only in {'rust' if key in fb else 'python'}"})
            continue
        a, b = pq.read_table(fa[key]), pq.read_table(fb[key])
        rows.extend(compare_table(demo, fname, a, b))
        if checksums:
            name = fname.split("-p")[0].removesuffix(".parquet")
            sa, sb = canonical_sha256(a, name), canonical_sha256(b, name)
            sums.append({"demo": demo, "file": fname, "rows": a.num_rows, "sha256_python": sa, "sha256_rust": sb,
                         "equal": sa == sb})
    columns = ["demo", "file", "column", "status", "rows_python", "rows_rust", "dtype_python", "dtype_rust",
               "nulls_python", "nulls_rust", "mismatches", "first_mismatch_row", "example"]
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        w.writerows(rows)
    bad = [r for r in rows if r["status"] != "ok"]
    if checksums:
        with checksums.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["demo", "file", "rows", "sha256_python", "sha256_rust", "equal"])
            w.writeheader()
            w.writerows(sums)
        bad += [s for s in sums if not s["equal"]]
    tables = sum(r["column"] == "(table)" for r in rows)
    print(f"{tables} tables, {len(rows) - tables} columns compared, {len(bad)} not equal -> {out}")
    for r in bad[:20]:
        print("  ", {k: v for k, v in r.items() if v not in ("", None)})
    return 1 if bad else 0


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    cli.add_argument("--python", type=Path, required=True, help="output folder of extract_ticks.py")
    cli.add_argument("--rust", type=Path, required=True, help="output folder of vigilansee-extract")
    cli.add_argument("--out", type=Path, default=Path("vigilansee-extract/check/comparison.csv"))
    cli.add_argument("--checksums", type=Path, default=None)
    args = cli.parse_args()
    sys.exit(main(args.python, args.rust, args.out, args.checksums))
