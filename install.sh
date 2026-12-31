#!/usr/bin/env bash
# Install Jood TV Remote from this folder, or update it after changing the code.
# The app goes to ~/.local/share/jood-tv-remote, the commands to ~/.local/bin.
# Your settings in ~/.config/jood-tv-remote are not touched.
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/.local/share/jood-tv-remote"
BIN="$HOME/.local/bin"

mkdir -p "$APP/helper" "$APP/assets" "$BIN"
if [[ ! -x "$APP/venv/bin/python" ]]; then
    python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || { echo "Python 3.10 or newer is needed."; exit 1; }
    python3 -m venv "$APP/venv"
fi
if ! "$APP/venv/bin/python" -c 'import PySide6.QtWidgets' 2>/dev/null; then
    echo "Installing PySide6…"
    "$APP/venv/bin/python" -m pip install --quiet -r "$SRC/requirements.txt"
fi

install -m 644 "$SRC"/jood_tv_{core,look,remote,share}.py "$APP/"
install -m 644 "$SRC"/helper/{JoodMedia.java,joodmedia.jar} "$APP/helper/"
install -m 755 "$SRC/helper/build.sh" "$APP/helper/"
install -m 644 "$SRC"/assets/{icon.png,symbols.ttf,symbols-LICENSE.txt} "$APP/assets/"
install -m 755 "$SRC"/bin/{joodtv,tvvlc} "$BIN/"

echo "Installed. Run: joodtv"
command -v adb >/dev/null || echo "Note: adb was not found. Install Android Platform Tools too."
[[ ":$PATH:" == *":$BIN:"* ]] || echo "Note: add $BIN to your PATH."
