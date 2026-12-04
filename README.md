# Jood TV Remote

Jood TV Remote is a desktop control center for Android TVs. It uses Android Debug Bridge (ADB) over a local network to provide D-pad navigation, app shortcuts, volume and power controls, URL/file sharing, screenshots, and basic device information.

![Platform](https://img.shields.io/badge/platform-macOS%20%7C%20Linux%20%7C%20Windows-blue)
![Python](https://img.shields.io/badge/python-3.10+-green)

## Features

- Wireless ADB connection and device discovery
- D-pad, keyboard, playback, volume, and power controls
- Quick launch shortcuts for popular streaming apps
- Installed-app launcher and force-stop actions
- Send URLs and media files to the TV
- Screenshot capture and device dashboard
- Saved TV connections

## Requirements

- Python 3.10 or newer
- ADB from [Android Platform Tools](https://developer.android.com/tools/releases/platform-tools)
- `adb` available on your `PATH`
- An Android TV with developer options and wireless debugging enabled

## Installation

```bash
git clone https://github.com/YOUR_USERNAME/Jood-tv-remote.git
cd Jood-tv-remote

python3 -m venv .venv
source .venv/bin/activate

python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

On Windows, activate the virtual environment with:

```powershell
.venv\Scripts\Activate.ps1
```

## Run

```bash
google-tv-remote
```

You can also run the source script directly:

```bash
python jood_tv_remote.py
```

## Connect a TV

1. On the Android TV, open **Settings > System > About** and enable developer mode.
2. Open **Developer options > Wireless debugging** and turn it on.
3. Approve the computer when the TV asks for authorization.
4. Enter the TV's IP address and port in **Settings**, such as `192.168.1.50:5555`.
5. Click **Connect**.

If the TV requires pairing, use the pairing code and pairing port shown by Wireless debugging before connecting with the TV's connection port.

ADB discovery is available from **Settings > Discover**.

## Development

Run a syntax check:

```bash
python -m compileall -q jood_tv_remote.py
```

Run tests, if present:

```bash
python -m pytest
```

## Troubleshooting

- **ADB was not found:** install Android Platform Tools and confirm `adb version` works in your terminal.
- **Not authorized:** accept the authorization prompt on the TV and re-run the connection.
- **TV is not discovered:** put the computer and TV on the same network, then verify wireless debugging is enabled.
- **No response:** confirm the TV appears as `device` in `adb devices`, not `unauthorized` or `offline`.

## Privacy

Jood TV Remote performs ADB commands only against devices you connect. Connection names and addresses are stored locally using the operating system's Qt settings store.

No cloud account or telemetry service is used.
