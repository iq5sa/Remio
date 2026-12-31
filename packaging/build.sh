#!/usr/bin/env bash
# Build the download for this system into dist/. Run it on macOS for macOS, and on Linux for Linux.
# PYTHON picks the Python to build with. A universal macOS app needs a universal Python, such as
# the one from python.org.
set -euo pipefail
cd "$(dirname "$0")/.."
PYTHON="${PYTHON:-python3}"
SYSTEM="$(uname -s)"
VERSION="$("$PYTHON" -c 'import jood_tv_core; print(jood_tv_core.VERSION)')"
VENV="${VENV:-build/venv-$SYSTEM-$(uname -m)}"

mkdir -p build dist
[ -x "$VENV/bin/python" ] || "$PYTHON" -m venv "$VENV"
"$VENV/bin/python" -m pip install --quiet --disable-pip-version-check -r packaging/requirements-build.txt

if [ "$SYSTEM" = Darwin ]; then
    export TARGET_ARCH="${TARGET_ARCH:-universal2}"
    rm -rf build/icon.iconset && mkdir build/icon.iconset
    for size in 16 32 128 256 512; do
        sips -z $size $size assets/icon.png --out "build/icon.iconset/icon_${size}x${size}.png" >/dev/null
        sips -z $((size * 2)) $((size * 2)) assets/icon.png --out "build/icon.iconset/icon_${size}x${size}@2x.png" >/dev/null
    done
    iconutil -c icns build/icon.iconset -o build/icon.icns
fi

"$VENV/bin/python" -m PyInstaller --noconfirm --clean --log-level WARN \
    --workpath "build/work-$SYSTEM" --distpath "build/out-$SYSTEM" packaging/jood-tv-remote.spec

if [ "$SYSTEM" = Darwin ]; then
    NAME="Jood-TV-Remote-$VERSION-macos-${TARGET_ARCH/universal2/universal}"
    STAGE="build/dmg"
    rm -rf "$STAGE" "dist/$NAME.dmg" && mkdir "$STAGE"
    ditto "build/out-$SYSTEM/Jood TV Remote.app" "$STAGE/Jood TV Remote.app"
    codesign --verify --deep --strict "$STAGE/Jood TV Remote.app"
    ln -s /Applications "$STAGE/Applications"
    hdiutil create -quiet -volname "Jood TV Remote $VERSION" -srcfolder "$STAGE" -format UDZO "dist/$NAME.dmg"
    FILE="$NAME.dmg"
else
    NAME="jood-tv-remote-$VERSION-linux-$(uname -m)"
    STAGE="build/$NAME"
    rm -rf "$STAGE" && mkdir "$STAGE"
    cp -R "build/out-$SYSTEM/jood-tv-remote" "$STAGE/app"
    cp packaging/linux/install.sh packaging/linux/jood-tv-remote.desktop "$STAGE/"
    cp assets/icon.png packaging/THIRD_PARTY.txt "$STAGE/"
    tar -C build --owner=0 --group=0 -czf "dist/$NAME.tar.gz" "$NAME"
    FILE="$NAME.tar.gz"
fi

cd dist
if command -v sha256sum >/dev/null; then sha256sum "$FILE"; else shasum -a 256 "$FILE"; fi > "$FILE.sha256"
echo "Built dist/$FILE ($(du -h "$FILE" | cut -f1 | tr -d ' '))"
