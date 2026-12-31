#!/usr/bin/env bash
# Runs inside a clean Linux container, started by check-linux.sh. Needs FILE and NAME.
set -uo pipefail

if [ "$(id -u)" = 0 ]; then  # First as root: what a desktop system already has, then go on as a normal user.
    if command -v apt-get >/dev/null; then
        { apt-get update -q && DEBIAN_FRONTEND=noninteractive apt-get install -yq --no-install-recommends \
            xvfb x11-apps imagemagick curl procps libgl1 libegl1 fontconfig fonts-dejavu-core; } >/tmp/setup.txt 2>&1
    else
        dnf install -yq --setopt=install_weak_deps=False xorg-x11-server-Xvfb xwd ImageMagick curl procps-ng \
            findutils tar bsdtar gzip libglvnd-glx libglvnd-egl fontconfig dejavu-sans-fonts >/tmp/setup.txt 2>&1
    fi || { tail -5 /tmp/setup.txt; echo "FAIL setup"; exit 1; }
    useradd -m tester
    cp -R /check /tmp/check
    su tester -c "FILE='$FILE' NAME='$NAME' bash /tmp/check/inside-linux.sh"
    status=$?
    cp "/tmp/$NAME.png" /shots/ 2>/dev/null || { echo "FAIL screenshot"; status=1; }
    exit $status
fi

cd ~ || exit 1
export LANG=C.UTF-8
# The newest tar does not work in Intel containers on an Apple computer (Rosetta), so use another one there.
if ! tar xzf "$FILE" 2>/dev/null; then
    echo "note unpacked with bsdtar"
    rm -rf ~/jood-tv-remote-*
    bsdtar xzf "$FILE" || { echo "FAIL unpack"; exit 1; }
fi
mv ~/jood-tv-remote-* ~/download
~/download/install.sh || { echo "FAIL install"; exit 1; }
status=0
grep -q "^Exec=\"$HOME/.local/lib/jood-tv-remote/joodtv\"" ~/.local/share/applications/jood-tv-remote.desktop \
    && echo "ok   menu entry" || { echo "FAIL menu entry"; status=1; }
QT_QPA_PLATFORM=offscreen /tmp/check/check.sh ~/.local/bin/joodtv || status=1

# A real window on a virtual screen.
mkdir -p ~/bin && cp /tmp/check/adb ~/bin/adb && chmod +x ~/bin/adb
export PATH="$HOME/bin:$PATH" ADB_LOG="$HOME/adb.log" DISPLAY=:9
Xvfb :9 -screen 0 1000x900x24 >/dev/null 2>&1 & screen=$!
sleep 2
~/.local/bin/joodtv >~/window.txt 2>&1 & window=$!
sleep 14
xwd -root -silent >~/shot.xwd
if kill -0 "$window" && grep -q query-activities ~/adb.log; then echo "ok   window on a real screen"
else echo "FAIL window on a real screen"; cat ~/window.txt; status=1; fi
kill "$window" "$screen"
if command -v magick >/dev/null; then magick ~/shot.xwd "/tmp/$NAME.png"; else convert ~/shot.xwd "/tmp/$NAME.png"; fi

~/download/install.sh --uninstall
left="$(find ~/.local ! -path '*/state/*' -iname '*jood*')"
[ -z "$left" ] && echo "ok   uninstall" || { echo "FAIL uninstall: $left"; status=1; }
exit $status
