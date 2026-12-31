#!/usr/bin/env bash
# Build the Linux downloads into dist/ with Docker, from macOS or Linux.
# Usage: packaging/build-linux.sh [amd64] [arm64]     (default: both)
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p dist
for arch in ${@:-amd64 arm64}; do
    case "$arch" in
        amd64) base=ubuntu:22.04 ;;
        arm64) base=ubuntu:24.04 ;;
        *) echo "Unknown system: $arch (use amd64 or arm64)"; exit 1 ;;
    esac
    docker build --quiet --platform "linux/$arch" --build-arg "BASE=$base" \
        -t "jood-tv-remote-build:$arch" -f packaging/linux/Dockerfile . >/dev/null
    # The source is read-only in there; only dist/ is written.
    docker run --rm --platform "linux/$arch" -v "$PWD:/source:ro" -v "$PWD/dist:/out" "jood-tv-remote-build:$arch" bash -c '
        set -e
        mkdir /work && cd /source && cp -R jood_tv_*.py assets helper packaging /work/ && cd /work
        VENV=/venv packaging/build.sh && cp dist/* /out/'
done
