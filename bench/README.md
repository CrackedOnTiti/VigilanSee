# Size the beta host

Use the same public HLTV demos, in the same order, on both Linux hosts. Keep the six Singapore
matches out. Use at least two different demos. Keep all inputs and results outside the repository.
Record the HLTV links separately next to the manifest. A hash checks equality across hosts, not origin.

## Prepare once

Use a normal user with Python 3.11+, Git, GNU time, findmnt, uv and a trusted checkout of
`feature/tick-parser`. The extractor needs Python 3.12 or 3.13 in the uv cache. The probe and
parser run directly on the host. Only use trusted public inputs. The scan does not isolate the parser.

Prepare the Python environment once. For scans, also prepare Rust 2024, a trusted checkout of
`feat/demo-intake` and the pinned ClamAV image. Scans and idle service measurements both need
rootless Podman on cgroup v2. The setup commands need network access the first time. The
runner itself never downloads demos or pulls images.

```sh
uv run /path/to/parser/ml/ticks/extract_ticks.py --help
# Only for runs with --intake
podman pull docker.io/clamav/clamav@sha256:ca5bf3e02432df21b3896d62117c6fe1458bc40a509bed8ef82c6e308a2144c4
```

Use a private, writable output directory on an executable filesystem. Allow three times the total
input size plus 512 MiB free as an initial estimate. The runner hashes a private copy of each demo.
It removes copies and Parquet files when the run finishes. Review the exact list of files first.
On the first host, make one trusted manifest, for example

```sh
(cd /path/to/demos && sha256sum match1/game.dem match2/game.dem) > /path/to/SHA256SUMS
```

Share that manifest with the second host. Each line has a lowercase SHA-256, two spaces and a
relative path. The file list must match exactly. Do not use symlinks or split demos for this run.

## Measure

Start the portal, API and Postgres separately and let them settle. Pass their local Podman container
names in that order. Omit `--services` if they are unavailable. The report marks that gap.
Add `--check` to run only the preflight. The report lists missing prerequisites together.

```sh
bench/run.sh --demos /path/to/demos --manifest /path/to/SHA256SUMS \
  --parser /path/to/parser --intake /path/to/intake --out /path/to/reports \
  --services portal api db
```

When the intake is not installed, omit `--intake /path/to/intake` for an extraction-only run.
The report marks the scan as skipped. Hash verification and both extraction passes still run.
This mode cannot establish that a file is safe or accepted by the intake. Use the same mode
on both machines. Supplying an invalid intake path fails preflight and never disables scanning.

The report uses D1, D2 and so on in manifest order. It records each checkout and flags local changes.
Keep the original file dates when copying demos. The extractor uses the UTC file date as the match
date, so identical input hashes alone cannot guarantee identical metadata on two machines.
Use clean checkouts to compare machines. Keep other workloads quiet. Use the same idle services.

With `--intake`, the script compiles the scanner from source. It scans one demo at a time with the pinned
image and the default limits. Files above the scanner limit (600,000,000 bytes today) are listed
and skipped. The scanner refuses limits of 2,000,000,000 bytes or more. A 3 GB file cannot pass
this path. Do not extrapolate to that size. Failed scans never reach the parser.

For each eligible demo the runner launches the extractor with one worker and a fresh output
directory. It runs the same list first serially and then with two concurrent commands. This includes
process startup. It does not measure the scheduler or a database write. Compare the total batch
times on the same inputs. Repeat with `--parallel-first` to reverse the order on each host. The file cache
may be warmer on the second pass. Keep both reports and compare like orders. After timing both
passes, the runner checks that the three Parquet files for each demo match byte for byte. A
difference makes the run incomplete. Compare the output SHA-256 values across hosts too.
If they differ, check input dates, commits and library versions before comparing table contents.

- Host peak samples Linux MemTotal minus MemAvailable every 100 ms, including idle use. Short peaks
  can be missed. The scanner also reports the highest observed VmHWM from the container's
  clamscan process. This can miss the final peak or be unavailable on a restricted host.
- Extraction CPU and maximum RSS come from GNU time. Maximum RSS is the largest individual process
  observed, not the sum for a process tree. Output bytes sum the three Parquet file lengths.
- An incomplete run exits with an error. Check skipped inputs and missing services before sizing a VM.
  Record the largest successful input on both hosts. Document the proposed VM and monthly hours
  only after the VM measurements are available.

Run the synthetic tests with `python3 -B -m unittest discover -s bench`.
