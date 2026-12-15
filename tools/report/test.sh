#!/usr/bin/env bash
# Builds the report tool's test image and runs every test in it, including
# Quarto rendering, with no network, a read-only file system and a non-root user.
set -Eeuo pipefail

script_directory=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
engine=${CONTAINER_ENGINE:-$(command -v podman || command -v docker)}

"$engine" build --platform linux/amd64 --target test -t experiment-report:test "$script_directory"
"$engine" run --rm --network=none --read-only --tmpfs /tmp --user 1000:1000 experiment-report:test
