---
title: Run the demo intake tests
status: current
last_reviewed: 2026-12-14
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
They are marked `#[ignore]` so that `cargo test` works without Podman. You need Podman, rootless.

On Windows, start the Podman machine first:

```bash
podman machine start podman-machine-default
```

Then:

```bash
# the 12 sandbox tests, about 15 s
cargo test -p vigilansee-sandbox --test podman -- --ignored
# the ClamAV tests, one at a time, about 1 min each
cargo test -p vigilansee-sandbox --test clamav -- --ignored
# or both
cargo test -p vigilansee-sandbox -- --ignored
```

The first run downloads the pinned images: busybox (a few MB) and ClamAV (about 250 MB). The ClamAV tests need about 2 GB of free memory in the Podman machine.

Stop the machine when you are done, it holds memory: `podman machine stop podman-machine-default`.

## 3. When a test fails

| Symptom | Cause | Fix |
|---|---|---|
| `podman must be installed to run the container tests` | `podman` is not on `PATH` | install Podman, or open a new terminal |
| `Podman { code: Some(125) }` everywhere | the Podman machine is stopped, or the image is missing | start the machine; check `podman image ls` |
| `could not pull ...` | no network, or the digest no longer exists on the registry | check the connection; see [update a pinned image](#update-a-pinned-image) |
| `TimedOut` on tests that should pass | container start-up is counted in the time limit, and many containers starting at once on a small machine are slow | close other heavy programs, or run one test file at a time |
| `Killed` in ClamAV tests | the Podman machine has less than about 2 GB free | stop other containers, or give the machine more memory (`podman machine set --memory`) |
| ClamAV tests report `NotScanned` for a clean file | `max_database_age_days` set below the image's age | the pinned signatures are old: update the image |
| `container_is_locked_down` fails on the limits | the host cannot apply memory or process limits to rootless containers (cgroup v1, or controllers not delegated) | do not run demos on that host: the limits are part of the security design |
| A test names a leftover container | a run was stopped halfway | remove it: `podman rm -f <name>`. All sandbox containers start with `vigilansee-sandbox-` |

`eicar_test_file_is_detected` does not run on Windows: Windows Defender removes the test file before ClamAV can see it. Run it on a Linux machine to check malware detection end to end.

## 4. Not in CI
CI runs the tests of section 1 only. The container tests stay `#[ignore]`: they need Podman and download about 250 MB of images. Run them by hand whenever you change `vigilansee-sandbox`, and say in the pull request that you did. See [CI workflows](../reference/ci-workflows.md).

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
