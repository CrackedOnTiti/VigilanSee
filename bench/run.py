"""Offline Linux beta sizing run. See README.md for the protocol."""
import argparse
import filecmp
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
IMAGE = "docker.io/clamav/clamav@sha256:ca5bf3e02432df21b3896d62117c6fe1458bc40a509bed8ef82c6e308a2144c4"
MIB = 1024**2


def command(*args):
    return subprocess.check_output(args, stderr=subprocess.DEVNULL, text=True, timeout=90).strip()


def memory():
    fields = dict(line.split(":") for line in Path("/proc/meminfo").read_text().splitlines())
    total, avail = (int(fields[k].split()[0]) for k in ("MemTotal", "MemAvailable"))
    return total / 1024, (total - avail) / 1024


def inventory(root, manifest):
    files = {}
    for line in manifest.read_text().splitlines():
        digest, name = line.split("  ", 1)
        rel = Path(name)
        if (not re.fullmatch("[a-f0-9]{64}", digest) or rel.is_absolute() or ".." in rel.parts
                or rel.suffix != ".dem" or rel in files or digest in files.values()
                or re.search(r"singapore|[,`|]", name, re.IGNORECASE)):
            raise ValueError("invalid or duplicate entry")
        source = root / rel
        if source.resolve() != source or not source.is_file() or source.stat().st_size == 0:
            raise ValueError("invalid file")
        files[rel] = digest
    if len(files) < 2 or set(files) != {f.relative_to(root) for f in root.rglob("*.dem")}:
        raise ValueError("need at least two demos and an exact inventory")
    return files


def stage(root, files, folder):
    for rel, digest in files.items():
        dest = folder / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(root / rel, dest)
        os.utime(dest, (dest.stat().st_atime, (root / rel).stat().st_mtime))
        dest.chmod(0o444)
        with dest.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError("SHA-256 mismatch")


def preflight(args, work, log):
    errors = []
    if args.intake and "," in str(work):
        errors.append("choose an output folder without commas for Podman mounts")

    def check(label, fn):
        try:
            result = fn()
            if result is False:
                raise ValueError("check failed")
            return result
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            errors.append(f"{label}: {exc if isinstance(exc, ValueError) else type(exc).__name__}")
            return None

    tools = ["git", "uv", "/usr/bin/time", "findmnt"]
    checkouts = [("runner", HERE.parent), ("parser", args.parser)]
    if args.intake or args.services:
        tools.append("podman")
    if args.intake:
        tools.append("rustc")
        checkouts.append(("intake", args.intake))
    for tool in tools:
        check(tool, lambda tool=tool: bool(shutil.which(tool)))
    for name, path in checkouts:
        sha = check(name, lambda path=path: command("git", "-C", path, "rev-parse", "HEAD"))
        dirty = check(name, lambda path=path: command("git", "-C", path, "status", "--porcelain"))
        log(f"- {name} {sha}" + (" (dirty)" if dirty else ""))

    def rootless():
        host = json.loads(command("podman", "info", "--format", "json")).get("host", {})
        return host.get("security", {}).get("rootless") and host.get("cgroupVersion") == "v2"

    if args.intake or args.services:
        check("rootless Podman with cgroup v2", lambda: bool(rootless()))
    if args.intake:
        check("ClamAV image", lambda: command("podman", "image", "exists", IMAGE))
        log(f"- ClamAV {IMAGE}")
    else:
        log("- Extraction only. No intake checkout supplied. Virus scan skipped.")
    check("GNU time", lambda: "GNU" in command("/usr/bin/time", "--version"))

    def dependencies():
        # The extractor imports demoparser2 lazily. Check it in the same script environment.
        script = Path(args.extract[-1])
        header, end, _ = script.read_text().partition("\n# ///\n")
        if not end or not header.startswith("# /// script"):
            raise ValueError("missing inline script dependencies")
        probe = work / "probe.py"
        probe.write_text(header + end + "from demoparser2 import DemoParser\n")
        command(*args.extract[:-1], probe)
        command(*args.extract, "--help")

    check("offline extractor dependencies (prepare the uv cache first)", dependencies)

    def compile_scan():
        lib = work / "libsandbox.rlib"
        command("rustc", "--edition=2024", "--crate-type=rlib", "--crate-name=sandbox",
                args.intake / "vigilansee-sandbox/src/lib.rs", "-o", lib)
        command("rustc", "--edition=2024", HERE / "scan.rs", "--extern", f"sandbox={lib}",
                "-o", work / "scan")
        return int(command(work / "scan", IMAGE))

    limit = check("build intake scanner", compile_scan) if args.intake else None
    device = check("output disk", lambda: command("findmnt", "-no", "SOURCE,FSTYPE", "-T", work))
    free = shutil.disk_usage(work).free
    log(f"- Output disk {device}, {free // MIB} MiB free")
    if not args.services:
        log("- Idle service memory unavailable (no container names supplied)")
    elif len(set(args.services)) != 3 or any(
        not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_.-]*", n) for n in args.services
    ):
        errors.append("services: supply three distinct valid container names")
    else:
        for service, name in zip(("portal", "API", "Postgres"), args.services):
            usage = check(f"idle {service}", lambda name=name: command(
                "podman", "stats", "--no-stream", "--format", "{{.MemUsage}}", name) or False)
            log(f"- Idle {service} ({name}) {usage}")
    files = check("manifest", lambda: inventory(args.demos, args.manifest))
    if files:
        size = sum((args.demos / f).stat().st_size for f in files)
        verified = False
        if free < size * 3 + 512 * MIB:
            errors.append("disk: allow three times the input plus 512 MiB")
        else:
            verified = check("staging", lambda: stage(args.demos, files, work / "inputs") or True)
        if verified:
            if limit is not None:
                log(f"- Scanner limit {limit} bytes")
            for i, (rel, digest) in enumerate(files.items(), 1):
                info = (work / "inputs" / rel).stat()
                size = info.st_size
                played = datetime.fromtimestamp(info.st_mtime, UTC).date()
                log(f"- D{i} {size} bytes | file date {played} UTC | SHA-256 {digest}")
                if limit is not None and size > limit:
                    log(f"  - D{i} exceeds the scanner limit. Excluded from both stages.")
        if verified and limit and sum((work / "inputs" / f).stat().st_size <= limit for f in files) < 2:
            errors.append("need at least two inputs within the scanner limit")
    if errors:
        raise ValueError("\n".join(errors))
    return [(i, work / "inputs" / rel) for i, rel in enumerate(files, 1)
            if limit is None or (work / "inputs" / rel).stat().st_size <= limit]


def timed(cmd, stats):
    start = time.monotonic()
    result = subprocess.run(["/usr/bin/time", "-o", stats, "-f", "%M %U %S", *cmd],
                            env={**os.environ, "LC_ALL": "C"}, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elapsed = time.monotonic() - start
    if result.returncode:
        return None
    rss, user, system = map(float, stats.read_text().split())
    return elapsed, rss / 1024, user + system


def batch(label, items, workers, job, log):
    start = time.monotonic()
    peak = memory()[1]
    with ThreadPoolExecutor(workers) as pool:
        jobs = [pool.submit(job, i, path) for i, path in items]
        while wait(jobs, timeout=0.1).not_done:
            peak = max(peak, memory()[1])
    log(f"- {label} | {time.monotonic() - start:.2f} s | host peak {peak:.1f} MiB")
    return [f.result() for f in jobs]


def scan(launcher, path, log):
    """Observe the container process, not the RSS of the Podman client."""
    start = time.monotonic()
    peak = None
    status = None
    with subprocess.Popen([launcher, IMAGE, path]) as proc:
        # The sandbox names each container with the PID of the Rust launcher.
        prefix = f"vigilansee-sandbox-{proc.pid}-"
        while proc.poll() is None:
            try:
                proc.wait(timeout=0.1 if status else 0.5)
                break
            except subprocess.TimeoutExpired:
                pass
            try:
                if status is None:
                    name = command("podman", "ps", "--filter", f"name=^{prefix}", "--format", "{{.Names}}")
                    if not name.startswith(prefix) or len(name.splitlines()) != 1:
                        continue
                    pid = int(command("podman", "inspect", "--format", "{{.State.Pid}}", name))
                    status = Path(f"/proc/{pid}/status")
                fields = dict(line.split(":", 1) for line in status.read_text().splitlines() if ":" in line)
                if fields["Name"].strip() == "clamscan":
                    peak = max(peak or 0, int(fields["VmHWM"].split()[0]))
            except (OSError, subprocess.SubprocessError, KeyError, ValueError):
                # A short-lived container can disappear between inspection and sampling.
                continue
    if proc.returncode:
        reason = {10: "scanner match", 11: "unverified", 12: "timeout", 13: "killed",
                  14: "rejected", 15: "Podman failure", 16: "I/O failure"}.get(proc.returncode, "unknown")
        log(f"  - Scan stopped ({reason}).")
    return proc.returncode == 0, time.monotonic() - start, peak


def scanned_inputs(work, files, log):
    log("\n## Scan\n")
    ok = []
    for i, path in files:
        (clean, seconds, peak), = batch(f"D{i}", [(i, path)], 1, lambda j, p: scan(work / "scan", p, log), log)
        rss = f"{peak / 1024:.1f} MiB" if peak else "unavailable"
        log(f"  - D{i} scan {seconds:.2f} s | ClamAV peak RSS {rss}")
        if clean:
            ok.append((i, path))
        else:
            log(f"  - D{i} scan failed or was rejected. No extraction.")
    if len(ok) < 2:
        raise ValueError("need two successful scans for the comparison")

    return ok


def measure(args, work, files, log, *, parallel_first=False):
    ok = scanned_inputs(work, files, log) if args.intake else files
    order = (2, 1) if parallel_first else (1, 2)
    for count in order:
        log(f"\n## Extraction with {count} concurrent demo(s)\n")

        def extract(i, path, count=count):
            out = work / f"out-{count}-{i}"
            result = timed([*args.extract, path, "--out", out, "--workers", "1"], work / f"{i}.time")
            tables = list(out.rglob("*.parquet"))
            names = {re.sub(r"-p[0-9]+$", "", p.stem) for p in tables}
            if not result or len(tables) != 3 or names != {"ticks", "demo", "events"}:
                return None
            if any(not p.stat().st_size for p in tables):
                return None
            return (*result, sum(p.stat().st_size for p in tables))

        rows = batch("All demos", ok, count, extract, log)
        for (i, _), row in zip(ok, rows):
            if row:
                wall, rss, cpu, size = row
                log(f"- D{i} | {wall:.2f} s | peak RSS {rss:.1f} MiB | CPU {cpu:.2f} s | {size} bytes")
            else:
                log(f"- D{i} extraction failed")
        if not all(rows):
            raise ValueError("incomplete extraction")
    # Compare after both batches so verification is outside the measurement window.
    for i, _ in ok:
        serial, parallel = work / f"out-1-{i}", work / f"out-2-{i}"
        for table in sorted(serial.rglob("*.parquet")):
            other = parallel / table.relative_to(serial)
            if not other.is_file() or not filecmp.cmp(table, other, shallow=False):
                raise ValueError(f"D{i}: serial and parallel outputs differ for {table.name}")
            with table.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            log(f"- D{i} {table.name} SHA-256 {digest}")
    log("- All three Parquet files per demo matched byte for byte across both passes.")
    if len(ok) != len(files):
        raise ValueError("partial run due to failed scan")


def main():
    cli = argparse.ArgumentParser(prog="bench/run.sh", description=__doc__)
    for name in ("demos", "manifest", "parser", "out"):
        cli.add_argument("--" + name, type=lambda s: Path(s).resolve(), required=True)
    cli.add_argument("--intake", type=lambda s: Path(s).resolve(),
                     help="intake checkout for ClamAV scans. Omit only for trusted extraction-only inputs")
    cli.add_argument("--services", nargs=3, metavar=("PORTAL", "API", "DB"))
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--parallel-first", action="store_true",
                     help="run two extractions at a time before the serial pass")
    args = cli.parse_args()
    args.extract = ["uv", "run", "--offline", "--no-python-downloads",
                    args.parser / "ml/ticks/extract_ticks.py"]
    if args.out.is_relative_to(args.demos):
        cli.error("choose an output folder outside the demo directory")
    args.out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
    report = args.out / f"beta-{stamp}.md"
    print(report)
    with report.open("x") as stream, tempfile.TemporaryDirectory(dir=args.out) as tmp:
        def log(line):
            print(line, file=stream, flush=True)

        log(f"# Beta sizing {stamp}\n")
        cpu = next((s.split(":", 1)[1].strip() for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")), platform.machine())
        total, used = memory()
        try:
            system = platform.freedesktop_os_release().get("PRETTY_NAME", "Unknown distribution")
        except OSError:
            system = "Unknown distribution"
        log(f"- {system}, Linux {platform.release()}")
        log(f"- {cpu}, {len(os.sched_getaffinity(0))} logical CPUs")
        log(f"- RAM {total:.1f} MiB, idle host {used:.1f} MiB")
        try:
            files = preflight(args, Path(tmp), log)
            if not args.check:
                measure(args, Path(tmp), files, log, parallel_first=args.parallel_first)
            log("\nPreflight only." if args.check else "\nCompleted for eligible inputs.")
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            log(f"\nIncomplete run.\n\n{exc}")
            sys.exit(str(exc))


if __name__ == "__main__":
    main()
