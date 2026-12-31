#!/bin/sh
# Install Jood TV Remote for the current user, or remove it: ./install.sh --uninstall
set -e
here="$(cd "$(dirname "$0")" && pwd)"
data="${XDG_DATA_HOME:-$HOME/.local/share}"
app="$HOME/.local/lib/jood-tv-remote"
bin="$HOME/.local/bin"
menu="$data/applications/jood-tv-remote.desktop"
icon="$data/icons/hicolor/1024x1024/apps/jood-tv-remote.png"

if [ "$1" = "--uninstall" ]; then
    rm -rf "$app"
    rm -f "$bin/joodtv" "$menu" "$icon"
    echo "Removed. Your settings are still in ~/.config/jood-tv-remote."
    exit 0
fi

"$here/app/joodtv" version >/dev/null || { echo "This download does not run on this computer."; exit 1; }
mkdir -p "$bin" "${app%/*}" "${menu%/*}" "${icon%/*}"
rm -rf "$app"
cp -R "$here/app" "$app"
ln -sf "$app/joodtv" "$bin/joodtv"
cp "$here/icon.png" "$icon"
sed "s|@APP@|$app/joodtv|" "$here/jood-tv-remote.desktop" > "$menu"
echo "Installed. Open Jood TV Remote from your apps menu, or run: joodtv"
command -v adb >/dev/null || echo "Note: adb was not found. Install it too, for example: sudo apt install adb"
case ":$PATH:" in *":$bin:"*) ;; *) echo "Note: add $bin to your PATH to use the joodtv command." ;; esac
