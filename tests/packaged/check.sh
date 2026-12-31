#!/bin/sh
# Check a packaged build: tests/packaged/check.sh <path to joodtv>
# Uses a stand-in adb and a temporary home folder, so it never reaches a TV or your settings.
here="$(cd "$(dirname "$0")" && pwd)"
app="$1"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/bin" "$work/Movies"
cp "$here/adb" "$work/bin/adb" && chmod +x "$work/bin/adb"
printf video > "$work/Movies/a b.mp4"
printf words > "$work/Movies/a b.srt"
echo '{"imported": true, "last_device": "192.168.1.50:5555"}' > "$work/config.json"
export HOME="$work" PATH="$work/bin:/usr/bin:/bin" JOODTV_CONFIG="$work/config.json" ADB_LOG="$work/adb.log"
failed=0

expect() { # name, wanted text, command…
    name="$1" wanted="$2"; shift 2
    if "$@" 2>&1 | grep -qF -- "$wanted"; then echo "ok   $name"; else echo "FAIL $name"; "$@" 2>&1 | tail -5; failed=1; fi
}

expect "version" "Jood TV Remote " "$app" version
expect "status" "Netflix" "$app" now
expect "apps" "org.videolan.vlc" "$app" apps
expect "play a link in VLC" "Opened in VLC" "$app" vlc "http://a/b.mp4?x=1&y=2" "$work/Movies/a b.srt"
expect "unknown command" "Unknown command" "$app" nonsense

"$app" share "$work/Movies" > "$work/share.txt" 2>&1 < /dev/null & share=$!
for _ in 1 2 3 4 5 6 7 8 9 10; do grep -q "Sharing until" "$work/share.txt" && break; sleep 1; done
link="$(grep -o 'http://.*a%20b\.mp4' "$work/share.txt" | head -1)"
get() { if command -v curl >/dev/null; then curl -s "$1"; else python3 -c 'import sys, urllib.request as u; print(u.urlopen(sys.argv[1]).read().decode())' "$1"; fi; }
expect "share a video" "video" get "$link"
expect "share its subtitle" "words" get "${link%.mp4}.srt"
kill $share 2>/dev/null; wait $share 2>/dev/null

: > "$ADB_LOG"
QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-offscreen}" "$app" > "$work/window.txt" 2>&1 & window=$!
sleep "${WINDOW_SECONDS:-8}"
if kill -0 $window 2>/dev/null && grep -q "query-activities" "$ADB_LOG"; then echo "ok   window opens and loads the apps"
else echo "FAIL window"; cat "$work/window.txt"; failed=1; fi
kill $window 2>/dev/null; wait $window 2>/dev/null
exit $failed
