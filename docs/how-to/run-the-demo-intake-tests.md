---
title: Run the demo intake tests
status: current
last_reviewed: 2026-12-15
---

# Run the demo intake tests

Goal: run the tests of `vigilansee-intake` and `vigilansee-sandbox` (issue #88), including the ones that start real containers. What they test: [demo intake](../reference/demo-intake.md).

## 1. Tests without containers
Any machine with Rust:

```bash
cargo test -p vigilansee-intake -p vigilansee-sandbox
```

On Windows, the intake tests that need Unix features (links, named pipes, devices, permissions) are skipped; CI runs them on Linux.

## 2. Tests with containers
They are marked `#[ignore]` so that `cargo test` works without Podman. Run them with
rootless Podman and cgroup v2 with CPU, memory and process controllers available.

```bash
podman info --format '{{.Host.Security.Rootless}} {{.Host.CgroupsVersion}} {{.Host.CgroupManager}}'
```

The first two fields should be `true v2`. The sandbox suite checks that Podman
applies the CPU, memory and process limits inside a container.

On Windows, start the Podman machine first:

```bash
podman machine start podman-machine-default
```

Then:

```bash
# sandbox tests, including the owner-only file produced by the real intake
cargo test -p vigilansee-sandbox --locked --test podman -- --ignored --test-threads=1
# the ClamAV tests, one at a time, about 1 min each
cargo test -p vigilansee-sandbox --locked --test clamav -- --ignored --test-threads=1
# or both
cargo test -p vigilansee-sandbox --locked -- --ignored --test-threads=1
```

The first run downloads the pinned images: busybox (a few MB) and ClamAV (about 250 MB). The ClamAV tests need about 2 GB of free memory in the Podman machine.

Stop the machine when you are done, it holds memory: `podman machine stop podman-machine-default`.

## 3. When a test fails

| Symptom | Cause | Fix |
|---|---|---|
| `podman must be installed to run the container tests` | `podman` is not on `PATH` | install Podman, or open a new terminal |
| `Podman { code: Some(125) }` everywhere | the Podman machine is stopped, or the image is missing | start the machine; check `podman image ls` |
| `could not pull ...` | no network, or the digest no longer exists on the registry | check the connection; see [update a pinned image](#update-a-pinned-image) |
| `TimedOut` on tests that should pass | container start-up is counted in the time limit, and many containers starting at once on a small machine are slow | close other heavy programs and use `--test-threads=1` |
| `Killed` in ClamAV tests | the Podman machine has less than about 2 GB free | stop other containers, or give the machine more memory (`podman machine set --memory`) |
| ClamAV returns `NotScanned` for a clean file | the scanner cannot read the file, reports an error or fails a configured age check | run `reads_the_owner_only_copy_published_by_intake` first. Check the scanner diagnostics and any age limit. The default has no age limit. |
| `container_is_locked_down` fails on the limits | the host cannot apply CPU, memory or process limits to rootless containers (cgroup v1, or controllers not delegated) | use a host that can apply all three limits to run demos |
| A test names a leftover container | the run was interrupted or cleanup did not finish | remove it with `podman rm -f <name>`. All sandbox containers start with `vigilansee-sandbox-` |

`eicar_test_file_is_detected` does not run on Windows: Windows Defender removes the test file before ClamAV can see it. Run it on a Linux machine to check malware detection end to end.

## 4. Not in CI
CI runs the tests of section 1 only. The container tests stay `#[ignore]`: they need Podman and download about 250 MB of images. Run them by hand whenever you change `vigilansee-sandbox` or how `vigilansee-intake` publishes a demo, and say in the pull request that you did. See [CI workflows](../reference/ci-workflows.md).

## Update a pinned image
Images are pinned by digest so that nothing changes without a commit. To move to a newer version:

1. Pull the tag you want and read its digest:
   ```bash
   podman pull docker.io/clamav/clamav:stable
   podman image inspect docker.io/clamav/clamav:stable --format '{{.Digest}}'
   ```
2. Replace the old digest everywhere it appears: `git grep <old digest>`.
3. Update the [pinned images](../reference/demo-intake.md#pinned-images) table.
4. Run the container tests (section 2) and commit with the new digest in the message.

For ClamAV, this is also how the virus signatures are refreshed, since they are inside the image.
