#!/usr/bin/env bash
# Install a Linux download on clean systems with Docker and check it there, with a real window.
# Usage: tests/packaged/check-linux.sh <download.tar.gz> <image>…      Screenshots go to build/shots/
set -uo pipefail
cd "$(dirname "$0")/../.."
file="$1"; shift
case "$file" in *x86_64*) arch=amd64 ;; *) arch=arm64 ;; esac
mkdir -p build/shots
status=0
for image in "$@"; do
    name="${image//[:\/]/-}-$arch"
    docker run --rm --init --platform "linux/$arch" -v "$PWD/dist:/dist:ro" -v "$PWD/tests/packaged:/check:ro" \
        -v "$PWD/build/shots:/shots" -e FILE="/dist/$(basename "$file")" -e NAME="$name" \
        "$image" bash /check/inside-linux.sh 2>&1 | sed "s/^/$name: /"
    [ "${PIPESTATUS[0]}" = 0 ] || { echo "$name: FAILED"; status=1; }
done
exit $status
