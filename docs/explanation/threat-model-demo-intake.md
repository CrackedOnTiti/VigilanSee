---
title: Threat model for demo intake
status: draft
last_reviewed: 2026-12-14
---

# Threat model for demo intake

> Draft for team review (#88). Points to confirm are marked **(verify)**. The intake decision is recorded as ADR 0008 in the [decision record](decisions/README.md). Quarantine, sandbox and malware scan are built; which threats they cover, and which tests prove it, is tracked in [demo intake](../reference/demo-intake.md#coverage-of-the-threat-models-required-tests).

## Scope
From a file appearing in `incoming/` to derived data reaching Postgres and Hugging Face. How the file gets to `incoming/` (portal, shared drive, bot) is out of scope: we assume that whatever arrives is hostile. Demos we download ourselves take the same path, with no bypass.

## What we protect
| Asset | Worst outcome |
|---|---|
| Our machines and credentials | code execution through a crafted demo |
| Pseudonymisation key | every stored player can be linked back to a Steam ID |
| Players in the demos | identity or behaviour disclosed, including people who never agreed |
| Baselines and models | false accusations or missed cheaters, kept alive by the model learning from its own output |
| Pipeline availability | one file stops processing for everyone |
| People who receive our data | a malicious demo redistributed by us |

## Attackers
- A **curious or careless tester**: wrong, truncated or renamed files. The most likely case.
- A **cheater**: wants their own behaviour to look normal, or someone else's to look suspicious.
- A **targeted attacker**: wants code execution or data, and can read this repository, which is public.

## Trust boundaries
```
 UNTRUSTED                        | TRUSTED (launcher, on the host)
                                  |
 sender -> incoming/              |
             | complete file      |
             v                    |
           quarantine/ (by hash)  |
             | read-only          |
             v                    |
           sandbox: scan, parse --|-> validate output -> pseudonymise -> Postgres -> Hugging Face
           no network, no secrets |   strict, size-capped   key lives here only
```
**The sandbox's output is untrusted too.** A compromised parser can print anything.

## Threats

### T1. Not a demo
An executable, script or archive renamed to `.dem`.
- **Mitigation:** check the content for `PBDEMS2\0`, ignore the extension, never execute from quarantine (`noexec`), scan with ClamAV.
- **Remaining:** eight bytes are easy to fake. This check filters accidents, not attackers; the sandbox is the real control.

### T2. Crafted demo attacks the parser
Crash, endless loop, memory exhaustion or memory corruption.

What we found by reading `demoparser` at `8553a3e` (2026-11-21). We read the code; we have not tested it with crafted demos:
- `unsafe` is rare in the parser crate. The bit reader, field path and Huffman table sites have bounds checks or a stated justification. The crate's own code is not all that runs: dependencies contain `unsafe` too.
- Some allocations are sized from values in the file, with no limit of our own. Rust **aborts** the process when an allocation fails, so `catch_unwind` cannot contain it.
- About 100 `unwrap()` calls (tests included), and a [past panic on a corrupt packet](https://www.github.com/LaihoE/demoparser/issues/11), since reported fixed.
- No fuzzing setup found in the repository.

We found no public report of code execution through a CS2 demo in a short search. That is weak evidence: it does not show there are none.

- **Mitigation:** one throwaway container per demo with memory, CPU, process and time limits. Any abnormal exit rejects the file. The library version is pinned and updated on purpose.
- **Tested** with a stand-in parser on Podman 5.6.1: a crash, a segmentation fault, running out of memory, a fork bomb, a hang and endless output each end in a rejection, and the limits are checked from inside the container. Not yet tested with the real parser and crafted demos.
- **Remaining:** a kernel or container escape. The sandbox shares its kernel with the launcher's machine or VM.

### T3. Decompression bombs
Both outside (`.gz`, `.bz2`, `.zst`, `.zip`) and **inside**: frames of a plain `.dem` can be Snappy-compressed, and the declared output size is read from the file. Refusing compressed uploads therefore does not remove this threat.
- **Mitigation:** v1 refuses compressed uploads; the sandbox memory and time limits cover frames.
- **Remaining:** a legitimate but unusually large demo may be rejected. Limits need tuning on real files.

### T4. Filesystem attacks
Path traversal, odd names, symlinks, special files, huge files, full disk, files changed while we read them.
- **Mitigation:** the original name is stored as data and never used as a path. Open without following links, accept regular files only, copy into quarantine while hashing, and process only that copy. Size limit, per-tester quota, disk quota.
- **Remaining:** `noexec` is not reliable on a Windows folder mounted into the Podman VM, so quarantine must be a volume inside the Linux VM.

### T5. Demo that attacks whoever opens it
The game client is a different, larger parser than ours. File and network parsing in Source games has led to code execution ([Neodyme](https://neodyme.io/blog/csgo_from_zero_to_0day/), [Synacktiv](https://synacktiv.com/en/publications/exploring-counter-strike-global-offensive-attack-surface); both about CS:GO, and neither about demos).
- **Mitigation:** never redistribute raw demos. Nobody opens a quarantined demo in the game on a personal machine.
- **Remaining:** whatever #44 decides.

### T6. Data poisoning
A valid but tampered or invented demo. **This is the threat we can mitigate least.** We know of no way to prove that a submitted demo comes from a real match **(verify)**.
- **Mitigation:** sanity checks; provenance on every row; cap how much one tester, and one match, can weigh in a baseline; unreviewed tester data stays out of training and evaluation sets; one-command purge followed by a recomputation.
- **Remaining:** plausible, patient poisoning. Sanity checks stop careless fabrication only. Several accounts can work around a per-tester cap.

### T7. Privacy leak
Every player's Steam ID and name is in the demo, and possibly chat and voice **(verify)**.
- Steam IDs are predictable numbers, so a plain hash can be reversed by trying them all. A **keyed** hash (HMAC) is required.
- Pseudonymised data is still personal data while it can be linked back ([EDPB summary](https://edpb.europa.eu/system/files/2025-02/edpb_summary_202501_pseudonymisation_en.pdf), [GDPR recital 26](https://gdpr-info.eu/recitals/no-26/)). Our data is **pseudonymised, not anonymous**, and deletion rights apply.
- **Our own product makes this harder.** VigilanSee recognises players by behaviour, so a behavioural profile can identify someone without any ID, for example by comparison with public pro demos. Removing IDs does not make the Hugging Face dataset anonymous.
- Container logs, core dumps, error messages and original filenames can leak identifiers.
- **Mitigation:** hash on the trusted side, in memory, before any write; key never in the sandbox, the database, Git or Hugging Face; no container logging, no core dumps; private dataset.
- **Remaining:** raw identifiers exist in quarantined demos until they are deleted, and in memory while processing.

### T8. Duplicate and replayed submissions
- **Mitigation:** SHA-256 for exact copies; a second key computed from the parsed match (map, players, rounds, score) for near copies, because changing one byte changes the hash.
- **Remaining:** two honest recordings of one match look alike (server and player demos). They are counted once.

### T9. Sandbox escape through the launcher (added)
Access to the Podman API socket is [equivalent to full control of Podman](https://docs.podman.io/en/latest/markdown/podman-system-service.1.html).
- **Mitigation:** no container ever receives the socket. The launcher runs on the host and does not parse demo bytes.
- **Remaining:** the launcher parses the sandbox output, so that format must stay small and strict.
- **Found while building:** stopping the `podman` client does not stop its container. The launcher removes the container by name, otherwise a hung parser would keep running after a timeout.

### T10. The scanner itself (added)
ClamAV also parses hostile bytes, and fails quietly on large files. [Files above `MaxFileSize` (100 MB by default) are not scanned](https://manpages.debian.org/bookworm/clamav-daemon/clamd.conf.5.en.html), `AlertExceedsMax` is off by default, and nothing above 2 GB can be scanned. Real demos exceed 100 MB.
- **Mitigation:** raise the limits above our own, turn `AlertExceedsMax` on, treat "not scanned" as a rejection, and run the scanner isolated and without network.
- **Confirmed** on ClamAV 1.5.5: without `--alert-exceeds-max`, a file over the size limit is reported `OK`. With it, the scan fails and the file is rejected. The scanner runs in the same sandbox as the parser.
- **New risk:** the signatures are inside the pinned image and age from the day it is pinned. See [open question 10](#open-questions).
- **Remaining:** it will not detect a demo-specific exploit.

### T11. Deletion that does not delete (added)
A purge must reach quarantine, rejected files, rows, recomputed aggregates, backups, trained models and Hugging Face. Deleting a file there leaves it in the Git history. `huggingface_hub` provides `permanently_delete_lfs_files` and `super_squash_history`, both irreversible.
- **Mitigation:** one dataset file per source demo, so that removal is precise. Test the purge end to end, including old revisions.
- **Remaining:** copies already downloaded, and models already trained.

## Required tests
| Sample | Expected |
|---|---|
| Wrong magic, `HL2DEMO`, empty file | rejected at validation |
| Truncated file, random bytes after a valid magic | rejected, pipeline continues |
| Compressed upload; frame declaring a huge size | rejected, memory limit respected |
| Oversized file, quota exceeded | rejected before parsing |
| `../../x.dem`, symlink, special file, file changing during copy | no access outside `incoming/` |
| Fake parser: crash, hang, memory, fork, network attempt, huge or invalid output | rejected, limits enforced |
| File above the scanner limit | rejected as not scanned |
| Exact and near duplicate | counted once |
| Known Steam ID and name | absent from database, logs and dataset |
| Purge of a demo and of a tester | nothing left, aggregates recomputed |

Which of these exist, and where: [coverage table](../reference/demo-intake.md#coverage-of-the-threat-models-required-tests).

Samples are generated by the test code: nothing large or personal is committed. A valid end-to-end demo exceeds the 5 MB fixture limit, so that test runs locally on a public demo.

## Open questions
For the team. The intake decision itself is recorded as ADR 0008 in the [decision record](decisions/README.md).

1. Which fields do we extract? (CrackedOnTiti, M3RICK; PR #91 proposes a tick schema.)
2. Raw demo retention after a successful parse: 30 days, as first proposed here, or 12 months (PR #47)?
3. PR #47 checks a declared Steam ID against the demo. Is it acceptable to compare keyed hashes instead, so that the raw ID is not stored?
4. Who holds the pseudonymisation key, where, and what happens on loss or leak?
5. Who reviews rejected and flagged demos?
6. Where does this run in production? The sandbox assumes Linux with rootless Podman.
7. Does `vigilansee-exchange` feed `incoming/`, or is it replaced by the portal?
8. What is the legal basis for players who did not consent? Needs someone qualified.
9. Should the database keep the original file name (`DEMO.original_name` in the PR #104 data model)? Names can contain Steam IDs or player names (T7). Proposal: do not store it.
10. Should the scanner refuse signatures older than N days (`--fail-if-cvd-older-than`)? It forces regular image updates, but stops the pipeline when nobody does them.
11. The architecture page in PR #104 calls the Hugging Face data "anonymised". It is pseudonymised (T7), which matters for deletion rights. Align the wording.
