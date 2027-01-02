#!/usr/bin/env bash
# Build dp2_direct: demoparser's Rust core (tag v0.42.2, the version extract_ticks.py pins) called
# directly, without Python. Needs git, cargo and protoc (apt install protobuf-compiler).
#
# demoparser's csgoproto/build.rs clones the latest SteamDatabase/GameTracking-CS2 at build time and
# regenerates its protobuf code with protoc. To build the same thing every time, the proto checkout is
# placed there first, pinned to the last proto change before the v0.42.2 tag (2026-11-12): the clone
# in build.rs then finds the folder and does nothing.
set -euo pipefail
cd "$(dirname "$0")"
EXT=../../../data/demo_parsing/ext
DP_TAG=v0.42.2
GT_COMMIT=82e2b9d6
mkdir -p "$EXT"
if [ ! -d "$EXT/demoparser" ]; then
  git clone -q https://github.com/LaihoE/demoparser "$EXT/demoparser"
fi
git -C "$EXT/demoparser" checkout -q "$DP_TAG"
GT="$EXT/demoparser/src/csgoproto/GameTracking-CS2"
if [ ! -d "$GT" ]; then
  git clone -q --filter=blob:none https://github.com/SteamDatabase/GameTracking-CS2.git "$GT"
fi
git -C "$GT" checkout -q "$GT_COMMIT"
cargo build --release --locked 2>/dev/null || cargo build --release
echo "built: $(pwd)/target/release/dp2_direct"
