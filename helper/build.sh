#!/bin/zsh
# Rebuild joodmedia.jar after changing JoodMedia.java. Needs a JDK and the Android SDK.
set -e
setopt null_glob
HERE="${0:A:h}"
SDK="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
tools=("$SDK"/build-tools/*(/On)); platforms=("$SDK"/platforms/android-*(/On))
[[ -n "$tools[1]" && -n "$platforms[1]" ]] || { echo "Install an Android platform and build-tools first."; exit 1; }
OUT="$(mktemp -d)"
trap 'command rm -rf "$OUT"' EXIT
javac -Xlint:-options -nowarn --release 11 -cp "$platforms[1]/android.jar" -d "$OUT" "$HERE/JoodMedia.java"
"$tools[1]/d8" --release --min-api 26 --lib "$platforms[1]/android.jar" --output "$HERE/joodmedia.jar" "$OUT"/*.class
echo "Built $HERE/joodmedia.jar"
