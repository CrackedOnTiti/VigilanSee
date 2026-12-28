"""experiments/demo_parsing: the helpers that build, cut and check demo files (synthetic data only)."""
import random
import struct
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import common  # noqa: E402
import p3_crafted as crafted  # noqa: E402
import p3_defences as defences  # noqa: E402
import p3_fuzz_dp2 as fuzz  # noqa: E402
import p3_seeds as seeds  # noqa: E402


def demo(frames: list[tuple[int, int, bytes]], info: bytes = b"\x0a\x01\x00") -> bytes:
    """A synthetic demo: header, frames, Stop, then a FileInfo frame pointed to by the header."""
    header = b"PBDEMS2\0" + struct.pack("<II", 0, 0)
    return crafted.join(header, frames, seeds.frame(seeds.DEM_FILE_INFO, 0, info))


def test_heldout_paths_are_refused():
    for p in ["data/demos/pgl-major-singapore-2026/x.dem", "data/heldout/x.dem", "a/held_out/b.dem"]:
        with pytest.raises(common.HeldOutError):
            common.check_not_heldout(Path(p))
    common.check_not_heldout(Path("data/demos/blast-bounty/fokus-vs-aurora-m3-dust2.dem"))


@pytest.mark.parametrize("n", [0, 1, 127, 128, 300, 2**31, 2**32 - 1, 4_000_000_000])
def test_varint_round_trip(n):
    b = seeds.enc_varint(n)
    assert seeds.varint(b, 0) == (n, len(b))


def test_join_points_the_header_at_file_info():
    buf = demo([(seeds.DEM_PACKET, 1, b"abc"), (seeds.DEM_PACKET, 2, b"")])
    info_at = struct.unpack_from("<I", buf, 8)[0]
    assert buf[info_at] == seeds.DEM_FILE_INFO
    kinds = [cmd for _, cmd, _, _ in seeds.frames(buf)]
    assert kinds == [seeds.DEM_PACKET, seeds.DEM_PACKET, seeds.DEM_STOP]


def test_split_then_join_is_identity():
    buf = demo([(seeds.DEM_SEND_TABLES, 0, b"x" * 10), (seeds.DEM_PACKET, 5, b"yz")])
    header, frames, info = crafted.split(buf)
    assert crafted.join(header, frames, info) == buf


def test_bitwriter_ubitvar_matches_the_reader_rule():
    for v in [0, 5, 15, 16, 44, 255, 256, 4095, 4096, 1 << 20]:
        w = crafted.BitWriter()
        w.ubitvar(v)
        bits = w.bits
        value = lambda lo, n: sum(bit << i for i, bit in enumerate(bits[lo:lo + n]))  # noqa: E731
        ret = value(0, 6)
        extra = {0: 0, 16: 4, 32: 8, 48: 28}[ret & 0x30]
        decoded = (ret & 15) | (value(6, extra) << 4) if extra else ret
        assert decoded == v and len(bits) == 6 + extra


def test_protobuf_writer_reads_back():
    msg = crafted.pb_varint(1, 300) + crafted.pb_bytes(2, b"hi") + crafted.pb_float(4, 1.5)
    fields = list(crafted.pb_fields(msg))
    assert fields[0] == (1, 0, 300)
    assert fields[1] == (2, 2, b"hi")
    assert struct.unpack("<f", fields[2][2])[0] == 1.5


def test_header_check(tmp_path):
    good = tmp_path / "good.dem"
    good.write_bytes(demo([(seeds.DEM_PACKET, 1, b"abc")]))
    assert defences.header_check(good) == "ok"
    bad = tmp_path / "bad.dem"
    bad.write_bytes(b"HL2DEMO\0" + good.read_bytes()[8:])
    assert defences.header_check(bad) == "bad magic"
    cut = tmp_path / "cut.dem"
    cut.write_bytes(good.read_bytes()[:20])
    assert defences.header_check(cut) == "file info offset outside the file"


def test_size_cap(tmp_path):
    f = tmp_path / "x.dem"
    f.write_bytes(b"0" * 10)
    assert defences.size_cap(f) == "ok"


def test_fuzz_signature_keeps_the_panic_line():
    a = fuzz.signature("panic", "PanicException: range end index 12 out of range [at src/a.rs:10]")
    b = fuzz.signature("panic", "PanicException: range end index 99 out of range [at src/a.rs:10]")
    c = fuzz.signature("panic", "PanicException: range end index 12 out of range [at src/a.rs:11]")
    assert a == b != c


def test_mutation_is_deterministic_per_seed():
    buf = demo([(seeds.DEM_PACKET, 1, b"abcdef" * 20), (seeds.DEM_PACKET, 2, b"x" * 50)])
    one = [fuzz.mutate(buf, random.Random(7)) for _ in range(1)]
    two = [fuzz.mutate(buf, random.Random(7)) for _ in range(1)]
    assert one == two


def test_snappy_claim_states_the_length():
    pytest.importorskip("snappy")
    block = crafted.snappy_claim(4_000_000_000)
    assert seeds.varint(block, 0)[0] == 4_000_000_000
