# The oldest system that Qt's own Linux files support, so the download runs on it and on newer ones:
# Ubuntu 22.04 for Intel/AMD, Ubuntu 24.04 for ARM. packaging/build-linux.sh picks it.
ARG BASE=ubuntu:22.04
FROM ${BASE}
RUN apt-get update -q && DEBIAN_FRONTEND=noninteractive apt-get install -yq --no-install-recommends \
    python3 python3-venv python3-dev binutils ca-certificates file \
    libegl1 libgl1 libdbus-1-3 libfontconfig1 libglib2.0-0 libxkbcommon0 libxkbcommon-x11-0 \
    libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 \
    libxcb-shape0 libxcb-sync1 libxcb-xfixes0 libxcb-xinerama0 libxcb-xkb1 \
    libwayland-client0 libwayland-cursor0 libwayland-egl1 && rm -rf /var/lib/apt/lists/*
COPY packaging/requirements-build.txt /tmp/
RUN python3 -m venv /venv && /venv/bin/pip install -q --no-cache-dir --disable-pip-version-check -r /tmp/requirements-build.txt
# Qt's X11 part needs these two, and smaller desktops don't always have them.
RUN apt-get update -q && apt-get install -yq --no-install-recommends libsm6 libice6 && rm -rf /var/lib/apt/lists/*
