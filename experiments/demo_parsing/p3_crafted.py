# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["demoparser2==0.42.2", "pandas==3.1.1", "numpy==2.5.5", "pyarrow==26.0.1", "polars==2.2.0", "python-snappy==0.7.3"]
# ///
"""Part 3: crafted files, one per weakness suspected from reading the parsers' code, run against
demoparser2 0.42.2 and the prototype, with and without the cheap defences.

Usage: uv run experiments/demo_parsing/p3_crafted.py   (run p3_seeds.py and build rust/ first)

Each case starts from a real demo cut to its first 16 packets (p3_seeds.py) and changes one
thing. The files go to data/demo_parsing/fuzz/crafted/ (never committed); this script rebuilds
them byte for byte. Cases:
  baseline              the cut demo, unchanged
  frame_snappy_4gb      one extra Packet frame whose Snappy header claims 4,000,000,000 bytes
  stringtable_snappy_4gb  one extra CreateStringTable message, compressed, claiming 4,000,000,000 bytes
  nested_type_20000     one extra send-table field whose type nests 20,000 templates deep
  qfloat_wide_range     one extra quantized float field: 8 bits, ENCODE_INTEGERS, range 0 to 2e9
  many_empty_frames     50 MB of empty ConsoleCmd frames before Stop
  truncated             the 1024-packet cut, cut again at 60 % of its bytes
  min_qfloat_wide_range, min_nested_type_20000   the same two send-table fields in a file that
                        holds only a header, SendTables, an empty ClassInfo, Stop and FileInfo
Conditions:
  none     only this harness's guard: 120 s wall, killed if the host's free memory drops under 700 MB
  limits   RLIMIT_AS (address space) 6 GiB, RLIMIT_CPU 60 s, 60 s wall
For the prototype the limits are its own (Limits::default) in both conditions.
Writes results/p3_crafted.csv.
"""
import csv
import json
import resource
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402
import p3_seeds as seeds  # noqa: E402

VSDEM = HERE / "rust" / "target" / "release" / "vsdem"
CHILD = HERE / "p3_dp2_child.py"
AS_LIMIT = 6 << 30
CLAIM = 4_000_000_000


# ------------------------------------------------------------------ writers

def key(field: int, wire: int) -> bytes:
    return seeds.enc_varint(field << 3 | wire)


def pb_varint(field: int, v: int) -> bytes:
    return key(field, 0) + seeds.enc_varint(v)


def pb_bytes(field: int, b: bytes) -> bytes:
    return key(field, 2) + seeds.enc_varint(len(b)) + b


def pb_float(field: int, x: float) -> bytes:
    return key(field, 5) + struct.pack("<f", x)


def pb_fields(buf: bytes):
    """Top-level fields of a protobuf message: (field, wire, value bytes or int)."""
    pos = 0
    while pos < len(buf):
        k, pos = seeds.varint(buf, pos)
        field, wire = k >> 3, k & 7
        if wire == 0:
            v, pos = seeds.varint(buf, pos)
        elif wire == 2:
            n, pos = seeds.varint(buf, pos)
            v, pos = buf[pos:pos + n], pos + n
        elif wire == 5:
            v, pos = buf[pos:pos + 4], pos + 4
        elif wire == 1:
            v, pos = buf[pos:pos + 8], pos + 8
        else:
            raise ValueError(f"wire type {wire}")
        yield field, wire, v


class BitWriter:
    """Least significant bit first, as the demo's packet bitstream is read."""

    def __init__(self):
        self.bits: list[int] = []

    def write(self, value: int, n: int) -> None:
        self.bits.extend((value >> i) & 1 for i in range(n))

    def ubitvar(self, v: int) -> None:
        # Six bits: the low four, then two bits saying how many more follow (0, 4, 8 or 28).
        if v < 16:
            self.write(v, 6)
        elif v < 256:
            self.write(16 | (v & 15), 6)
            self.write(v >> 4, 4)
        elif v < 4096:
            self.write(32 | (v & 15), 6)
            self.write(v >> 4, 8)
        else:
            self.write(48 | (v & 15), 6)
            self.write(v >> 4, 28)

    def raw(self, b: bytes) -> None:
        for byte in b:
            self.write(byte, 8)

    def bytes(self) -> bytes:
        out = bytearray((len(self.bits) + 7) // 8)
        for i, bit in enumerate(self.bits):
            out[i // 8] |= bit << (i % 8)
        return bytes(out)


def packet(messages: list[tuple[int, bytes]]) -> bytes:
    w = BitWriter()
    for kind, msg in messages:
        w.ubitvar(kind)
        w.raw(seeds.enc_varint(len(msg)))
        w.raw(msg)
    return pb_bytes(3, w.bytes())


# ------------------------------------------------------------------ demo surgery

def split(buf: bytes):
    """(header, [frames before Stop], stop frame, file info bytes) of a cut demo."""
    frames = []
    for _at, cmd, tick, payload in seeds.frames(buf):
        kind = cmd & ~seeds.COMPRESSED
        if kind == seeds.DEM_STOP:
            break
        frames.append((cmd, tick, payload))
    info_at = struct.unpack_from("<I", buf, 8)[0]
    return buf[:16], frames, buf[info_at:]


def join(header: bytes, frames, info: bytes) -> bytes:
    body = b"".join(seeds.frame(cmd, tick, payload) for cmd, tick, payload in frames)
    stop = seeds.frame(seeds.DEM_STOP, 0, b"")
    offset = 16 + len(body) + len(stop)
    return header[:8] + struct.pack("<II", offset, 0) + body + stop + info


def first_packet_index(frames) -> int:
    return next(i for i, (cmd, _, _) in enumerate(frames) if cmd & ~seeds.COMPRESSED == seeds.DEM_PACKET)


def snappy_claim(n: int) -> bytes:
    import snappy

    block = snappy.compress(b"\0" * 16)
    _, pos = seeds.varint(block, 0)
    return seeds.enc_varint(n) + block[pos:]


def with_sendtables_field(frames, field_msg: bytes, type_name: str) -> list:
    """Adds one field and one serializer that uses it to the send tables."""
    import snappy

    out = []
    for cmd, tick, payload in frames:
        if cmd & ~seeds.COMPRESSED != seeds.DEM_SEND_TABLES:
            out.append((cmd, tick, payload))
            continue
        raw = snappy.uncompress(payload) if cmd & seeds.COMPRESSED else payload
        data = next(v for f, w, v in pb_fields(raw) if f == 1)
        n, pos = seeds.varint(data, 0)
        msg = data[pos:pos + n]
        fields = list(pb_fields(msg))
        n_symbols = sum(1 for f, _, _ in fields if f == 2)
        n_fields = sum(1 for f, _, _ in fields if f == 3)
        sym_type, sym_name, sym_ser = n_symbols, n_symbols + 1, n_symbols + 2
        field = pb_varint(1, sym_type) + pb_varint(2, sym_name) + field_msg
        ser = pb_varint(1, sym_ser) + pb_varint(2, 0) + pb_varint(3, n_fields)
        msg += (pb_bytes(2, type_name.encode()) + pb_bytes(2, b"m_crafted") + pb_bytes(2, b"CCraftedClass")
                + pb_bytes(3, field) + pb_bytes(1, ser))
        data = seeds.enc_varint(len(msg)) + msg
        out.append((seeds.DEM_SEND_TABLES, tick, pb_bytes(1, data)))
    return out


def minimal(header_tables: bytes) -> bytes:
    """Header, one uncompressed SendTables frame, an empty ClassInfo frame (demoparser builds the
    send tables when it meets ClassInfo), Stop, FileInfo: the smallest file found to reach the
    send-table code."""
    st = seeds.frame(seeds.DEM_SEND_TABLES, 0, header_tables) + seeds.frame(5, 0, b"")
    stop = seeds.frame(seeds.DEM_STOP, 0, b"")
    info = seeds.frame(seeds.DEM_FILE_INFO, 0, b"")
    return b"PBDEMS2\0" + struct.pack("<II", 16 + len(st) + len(stop), 0) + st + stop + info


def minimal_tables(type_name: str, field_msg: bytes) -> bytes:
    """A CDemoSendTables payload with three symbols, one field and one serializer."""
    field = pb_varint(1, 0) + pb_varint(2, 1) + field_msg
    ser = pb_varint(1, 2) + pb_varint(2, 0) + pb_varint(3, 0)
    msg = (pb_bytes(2, type_name.encode()) + pb_bytes(2, b"m_crafted") + pb_bytes(2, b"CCraftedClass")
           + pb_bytes(3, field) + pb_bytes(1, ser))
    return pb_bytes(1, seeds.enc_varint(len(msg)) + msg)


def build_cases() -> dict[str, bytes]:
    seed_dir = common.SCRATCH / "fuzz" / "seeds" / "demo"
    name = common.short_name(common.demo_path(common.SET5[0]))
    base = (seed_dir / f"{name}_p16.dem").read_bytes()
    header, frames, info = split(base)
    i = first_packet_index(frames)
    cases = {"baseline": base}

    f = list(frames)
    f.insert(i, (seeds.DEM_PACKET | seeds.COMPRESSED, 0, snappy_claim(CLAIM)))
    cases["frame_snappy_4gb"] = join(header, f, info)

    table = (pb_bytes(1, b"crafted") + pb_varint(2, 1) + pb_varint(3, 0) + pb_varint(4, 0)
             + pb_varint(6, 1) + pb_bytes(7, snappy_claim(CLAIM)) + pb_varint(9, 1))
    f = list(frames)
    f.insert(i, (seeds.DEM_PACKET, 0, packet([(44, table)])))
    cases["stringtable_snappy_4gb"] = join(header, f, info)

    deep = "CCrafted< " * 20000 + "int32" + " >" * 20000
    cases["nested_type_20000"] = join(header, with_sendtables_field(frames, b"", deep), info)

    qf = pb_varint(3, 8) + pb_float(4, 0.0) + pb_float(5, 2.0e9) + pb_varint(6, 8)
    cases["qfloat_wide_range"] = join(header, with_sendtables_field(frames, qf, "float32"), info)

    f = list(frames) + [(9, 0, b"")] * (50_000_000 // 3)
    cases["many_empty_frames"] = join(header, f, info)

    big = (seed_dir / f"{name}_p1024.dem").read_bytes()
    cases["truncated"] = big[: int(len(big) * 0.6)]

    # The two demoparser2 failures again, in the smallest file found to reach them.
    cases["min_qfloat_wide_range"] = minimal(minimal_tables("float32", qf))
    cases["min_nested_type_20000"] = minimal(minimal_tables(deep, b""))
    return cases


# ------------------------------------------------------------------ runs

def limits_preexec():
    resource.setrlimit(resource.RLIMIT_AS, (AS_LIMIT, AS_LIMIT))
    resource.setrlimit(resource.RLIMIT_CPU, (60, 60))


def describe(tool: str, r) -> str:
    out = r.output or {}
    if tool == "demoparser2":
        calls = out.get("calls", {})
        parts = []
        for c, v in calls.items():
            parts.append(f"{c}: ok" if v.get("ok") else f"{c}: {v.get('error')} {v.get('message', '')[:90]}")
        if parts:
            return "; ".join(parts)
    else:
        if "error" in out:
            return f"error: {out['error'][:120]}"
        if "result" in out:
            return "ok"
    tail = (r.stderr.strip().splitlines() or [""])[-1][:160]
    return tail


def main() -> None:
    out_dir = common.SCRATCH / "fuzz" / "crafted"
    out_dir.mkdir(parents=True, exist_ok=True)
    if len(sys.argv) > 1 and sys.argv[1] == "--build":
        for name, data in build_cases().items():
            (out_dir / f"{name}.dem").write_bytes(data)
        return
    # Built in a child: Linux carries a parent's peak RSS into the children it forks, and building
    # the 50 MB case would then show up in every measured child.
    subprocess.run([sys.executable, __file__, "--build"], check=True)
    rows = []
    names = ["baseline", "frame_snappy_4gb", "stringtable_snappy_4gb", "nested_type_20000", "qfloat_wide_range",
             "many_empty_frames", "truncated", "min_qfloat_wide_range", "min_nested_type_20000"]
    for name in names:
        path = out_dir / f"{name}.dem"
        data = path.read_bytes()
        for condition in ("none", "limits"):
            for tool in ("demoparser2", "vsdem"):
                if tool == "demoparser2":
                    cmd = [sys.executable, str(CHILD), str(path)]
                else:
                    cmd = [str(VSDEM), "entities", str(path)]
                kw = {"timeout_s": 120} if condition == "none" else {"timeout_s": 60, "preexec": limits_preexec}
                r = common.run_one(cmd, **kw)
                rows.append({
                    "case": name, "bytes": len(data), "tool": tool, "condition": condition,
                    "status": r.status(), "wall_s": round(r.wall_s, 2), "cpu_s": round(r.user_s + r.sys_s, 2),
                    "maxrss_mb": round(r.maxrss_kb / 1024, 1), "outcome": describe(tool, r),
                })
                print(json.dumps(rows[-1]), flush=True)
    common.RESULTS.mkdir(exist_ok=True)
    with (common.RESULTS / "p3_crafted.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
