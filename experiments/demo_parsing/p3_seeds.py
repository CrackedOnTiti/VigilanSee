# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["python-snappy==0.7.3"]
# ///
"""Part 3: build fuzzing seeds from real demos cut into pieces, plus generated files.

Usage: uv run experiments/demo_parsing/p3_seeds.py

Writes to data/demo_parsing/fuzz/seeds/ (never committed):
- demo/: valid small demos. Each is the 16-byte header, every frame up to the Nth Packet frame
  (N = 0, 16, 128, 1024), a Stop frame, then the original FileInfo frame, with the header's
  file info offset patched to point at it. N = 0 keeps only the signon (send tables, class info,
  string tables, baselines). Cut from the two smallest Part 1 demos.
- demo/: generated files: empty, magic only, header only, header + Stop, a wrong magic, a frame
  that claims 4 GiB, a snappy frame whose header claims 1 GiB once decompressed.
- sendtables/: the decompressed CDemoSendTables payload of each cut demo.
Writes results/p3_seeds.csv (name, bytes, frames, source).
"""
import csv
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402

CUTS = [0, 16, 128, 1024]
DEM_STOP, DEM_FILE_INFO, DEM_SEND_TABLES, DEM_PACKET = 0, 2, 4, 7
COMPRESSED = 64


def varint(buf: bytes, pos: int) -> tuple[int, int]:
    out, shift = 0, 0
    while True:
        b = buf[pos]
        pos += 1
        out |= (b & 0x7F) << shift
        if b < 0x80:
            return out, pos
        shift += 7


def enc_varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def frame(cmd: int, tick: int, payload: bytes) -> bytes:
    return enc_varint(cmd) + enc_varint(tick) + enc_varint(len(payload)) + payload


def frames(buf: bytes, start: int = 16):
    pos = start
    while pos < len(buf):
        at = pos
        cmd, pos = varint(buf, pos)
        tick, pos = varint(buf, pos)
        size, pos = varint(buf, pos)
        yield at, cmd, tick, buf[pos:pos + size]
        pos += size
        if cmd & ~COMPRESSED == DEM_STOP:
            return


def cut(buf: bytes, n_packets: int) -> tuple[bytes, int, bytes]:
    import snappy

    info_at = struct.unpack_from("<I", buf, 8)[0]
    end = None
    packets, kept, sendtables = 0, 0, b""
    for at, cmd, _tick, payload in frames(buf):
        kind = cmd & ~COMPRESSED
        if kind == DEM_SEND_TABLES:
            sendtables = snappy.uncompress(payload) if cmd & COMPRESSED else payload
        if kind == DEM_PACKET:
            if packets == n_packets:
                end = at
                break
            packets += 1
        kept += 1
    body = buf[16:end]
    stop = frame(DEM_STOP, 0, b"")
    info = buf[info_at:]
    offset = 16 + len(body) + len(stop)
    header = buf[:8] + struct.pack("<II", offset, 0)
    return header + body + stop + info, kept, sendtables


def generated() -> dict[str, bytes]:
    import snappy

    hdr = b"PBDEMS2\0" + struct.pack("<II", 16, 0)
    big = b"PBDEMS2\0" + struct.pack("<II", 16, 0) + enc_varint(DEM_PACKET) + enc_varint(1) + enc_varint(2**32 - 1)
    # A snappy block starts with the uncompressed length as a varint: claim 1 GiB, carry 16 bytes.
    claim = enc_varint(1 << 30) + snappy.compress(b"\0" * 16)[1:]
    bomb = hdr + frame(DEM_PACKET | COMPRESSED, 1, claim) + frame(DEM_STOP, 0, b"")
    return {
        "gen_empty": b"",
        "gen_magic_only": b"PBDEMS2\0",
        "gen_header_only": hdr,
        "gen_header_stop": hdr + frame(DEM_STOP, 0, b""),
        "gen_wrong_magic": b"HL2DEMO\0" + hdr[8:] + frame(DEM_STOP, 0, b""),
        "gen_frame_4gib": big,
        "gen_snappy_claims_1gib": bomb,
    }


def main() -> None:
    root = common.SCRATCH / "fuzz" / "seeds"
    (root / "demo").mkdir(parents=True, exist_ok=True)
    (root / "sendtables").mkdir(parents=True, exist_ok=True)
    rows = []
    for rel in common.SET5[:2]:
        demo = common.demo_path(rel)
        buf = demo.read_bytes()
        name = common.short_name(demo)
        for n in CUTS:
            data, kept, st = cut(buf, n)
            out = root / "demo" / f"{name}_p{n}.dem"
            out.write_bytes(data)
            rows.append({"name": out.name, "bytes": len(data), "frames": kept, "source": f"{name}, first {n} packets"})
            if n == 0 and st:
                (root / "sendtables" / f"{name}.bin").write_bytes(st)
                rows.append({"name": f"{name}.bin", "bytes": len(st), "frames": "", "source": f"{name}, send tables payload"})
    for k, v in generated().items():
        (root / "demo" / f"{k}.dem").write_bytes(v)
        rows.append({"name": f"{k}.dem", "bytes": len(v), "frames": "", "source": "generated"})
    common.RESULTS.mkdir(exist_ok=True)
    with (common.RESULTS / "p3_seeds.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["name", "bytes", "frames", "source"])
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(r)


if __name__ == "__main__":
    main()
