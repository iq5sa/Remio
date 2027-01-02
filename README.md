# Jood TV Remote

A desktop remote and command line for Android TV. It controls the TV over your local network with Android Debug Bridge (ADB). Nothing needs to be installed on the TV.

![Python](https://img.shields.io/badge/python-3.10+-green)

This project was first published as **Remio**.

## What it does

- **Remote:** D-pad or touchpad, number keys, keyboard shortcuts, volume, power, sleep timer, in a light or dark look
- **Now playing:** see what is on, pause, and seek to an exact time
- **Apps:** open, close, rename, mark favorites, and hide or show apps
- **Type & Send:** type on the TV, search YouTube, open links, copy files, install APKs
- **Share:** play videos from a folder on this computer in VLC or Just Player, with matching subtitles, without copying them
- **Scenes:** do several things in one press, such as wake the TV, set the volume and open an app
- **TV:** screenshots, screen mirroring and device information
- **Mirror an iPhone:** get the TV ready to show an iPhone's screen, from the desktop, the command line or the iPhone app

## Requirements

- macOS 12 or newer, or Linux with a desktop:
  - Intel/AMD: Ubuntu 22.04, Debian 12 or newer (glibc 2.35+). Tested on Ubuntu 22.04, Debian 12 and Fedora 45
  - ARM: Ubuntu 24.04, Debian 13 or newer (glibc 2.39+). Tested on Ubuntu 24.04, Debian 13 and Fedora 45
- ADB, from your package manager or [Android Platform Tools](https://developer.android.com/tools/releases/platform-tools)
- An Android TV with developer options and wireless debugging turned on
- Optional: [VLC](https://www.videolan.org/vlc/) or [Just Player](https://github.com/moneytoo/Player) on the TV to play links, and [scrcpy](https://github.com/Genymobile/scrcpy) on the computer to mirror the screen

## Install

Get the file for your system from [Releases](https://github.com/iq5sa/Remio/releases).

### macOS

1. Open the `.dmg` file and drag **Jood TV Remote** to **Applications**.
2. Install ADB: `brew install android-platform-tools`
3. Open the app. The first time, macOS says it can't check it, because the app isn't signed with a paid Apple developer account. Go to **System Settings > Privacy & Security** and choose **Open Anyway**.
4. If macOS asks for access to your local network, allow it. The app needs it to reach the TV.

To use the `joodtv` command too:

```bash
mkdir -p ~/.local/bin && ln -s "/Applications/Jood TV Remote.app/Contents/MacOS/joodtv" ~/.local/bin/joodtv
```

### Linux

Choose `x86_64` for Intel and AMD computers, or `aarch64` for ARM.

```bash
sudo apt install adb
tar xzf jood-tv-remote-1.1.0-linux-x86_64.tar.gz
./jood-tv-remote-1.1.0-linux-x86_64/install.sh
```

This adds the app to your apps menu and the `joodtv` command to `~/.local/bin`, for your user only. To remove it, run `install.sh --uninstall`.

### From source

Needs Python 3.10 or newer.

```bash
git clone https://github.com/iq5sa/Remio.git
cd Remio
./install.sh
```

This puts the app in `~/.local/share/jood-tv-remote`, and the `joodtv` and `tvvlc` commands in `~/.local/bin`. Run it again to update after changing the code. `tvvlc` needs zsh.

For Tab completion in zsh, add this to `~/.zshrc`, after `compinit`:

```bash
source /path/to/Remio/completions/joodtv.zsh
```

## Connect a TV

1. On the TV, open **Settings > System > About** and turn on developer mode.
2. In **Developer options**, turn on wireless debugging.
3. Run `joodtv` and choose the connection button at the top right, or run `joodtv connect 192.168.1.50`.
4. Accept the request that appears on the TV.

## Mirror an iPhone to the TV

**From the iPhone app, in two taps:** tap the mirror key next to the power key, then **Start Broadcast**. After three seconds, the TV shows the iPhone's screen and plays its sound. Tap the key again to stop.

- The TV needs VLC. The picture is a little behind the phone, so this suits videos and photos more than games.
- It also stops by itself when the TV hasn't shown it for 45 seconds.
- Everything on the screen is sent, including notifications. It goes straight to the TV over your Wi-Fi, without encryption. Its address is a long secret that changes every time, but use this only on a network you trust.

**With AirPlay, for less delay or without the iPhone app:**

1. Get the TV ready. On the desktop, open **⋯ > TV details** and choose **Open AirPlay on the TV**, or run `joodtv iphone`. In the iPhone app, open **More > Mirror with AirPlay**.
2. On the iPhone, open Control Center, tap **Screen Mirroring** and choose your TV. If the TV shows a code, enter it.

iOS doesn't let an app do the second step. Jood TV Remote only opens the TV's own AirPlay app, and so far it knows the one on Realtek TVs. If your TV has AirPlay in its settings, turn it on there instead. On a TV without AirPlay, it opens the free [AirPlay Receiver](https://github.com/jqssun/android-airplay-server) in the Play Store, and you choose whether to install it.

Netflix and some other apps don't allow mirroring, so their videos stay black either way.

## iPhone app (early version)

`ios/` holds a remote for iPhone, for iOS 16 and newer. It talks to the TV directly, so it needs no computer and no ADB. It has the remote, now playing, apps, typing, links, scenes, the sleep timer and TV details. It can also show the iPhone's screen on the TV. Sharing a folder, sending files, subtitle files and showing the TV's screen are only in the desktop app.

- The TV must accept debugging on port 5555. Wireless debugging with a pairing code doesn't work yet.
- The first time, choose **Allow** on the TV. iOS also asks for access to your local network.
- To build it, open `ios/Remio.xcodeproj` in Xcode 16 or newer. To run it from Xcode on an iPhone with iOS 16, use Xcode 26, because Xcode 27 needs iOS 17 or newer on the phone.
- Every change in `ios/` also builds `Remio-unsigned.ipa` on GitHub, under **Actions > iPhone app**. It has to be signed with your own Apple account before it can be installed. Keep its app extension if the installer asks, because mirroring needs it.

## Commands

`joodtv` on its own opens the app. Some examples:

| Command | What it does |
|---|---|
| `joodtv now` | Show what the TV is doing |
| `joodtv vol 30` | Set the volume (also `+5`, `-5`) |
| `joodtv seek 12:30` | Go to a time (also `+30`, `-30`, `50%`) |
| `joodtv app netflix` | Open an app by name |
| `joodtv hide <app>`, `joodtv show <app>` | Hide an app, or bring it back |
| `joodtv player just` | Play shared files with Just Player (`vlc` to go back) |
| `joodtv cast <file>` | Play a file from this computer |
| `joodtv share <folder>` | Share a folder and choose what to play |
| `joodtv iphone` | Get the TV ready to show an iPhone's screen |
| `joodtv sleep 45` | Turn the TV off in 45 minutes |
| `joodtv help` | Show all commands |

`joodtv vlc '<link>' [subtitle]` plays a link in VLC with an optional subtitle file.

## Privacy

- Commands go only to the TV you connect. There is no account and no telemetry.
- Settings are in `~/.config/jood-tv-remote/config.json`. Keep that file private: it holds the secret behind your share links.
- While a folder is shared, anyone on your network who has a link can open it. Only video, music and subtitle files are served, and the links stop working when you stop sharing.
- Shared files travel over plain HTTP, so share only on a network you trust.

## Development

| File | What it does |
|---|---|
| `jood_tv_core.py` | Everything that talks to the TV, and the `joodtv` command |
| `jood_tv_remote.py` | The app window (PySide6) |
| `jood_tv_share.py` | The folder sharing server |
| `helper/` | A small Java helper that runs on the TV for exact seeking |
| `bin/`, `completions/` | The commands and their Tab completion |
| `ios/RemioKit/` | What the iPhone app uses to talk to the TV. Test it with `swift test --package-path ios/RemioKit` |
| `ios/Remio/` | The iPhone app's screens (SwiftUI) |
| `ios/RemioCast/` | The iPhone app's screen broadcast, which iOS runs on its own |
| `packaging/` | Builds the downloads for macOS and Linux |
| `tests/` | Tests that use a pretend TV and never touch a real one |

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt pytest ruff
```

Run the app from this folder with `python jood_tv_remote.py`, or a command with `python jood_tv_core.py now`. Before committing:

```bash
ruff check .
python -m pytest
```

### Build the downloads

```bash
packaging/build.sh
```

This builds the download for the system it runs on into `dist/`. On macOS, set `PYTHON` to the Python from python.org to support both Apple and Intel Macs. To build both Linux downloads with Docker:

```bash
packaging/build-linux.sh
```

Check a build with `tests/packaged/check.sh <path to joodtv>`. The version number is `VERSION` in `jood_tv_core.py`.

After changing `helper/JoodMedia.java`, rebuild it with `helper/build.sh`, which needs a JDK and the Android SDK.
