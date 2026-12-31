# PyInstaller recipe for macOS and Linux. Run it with packaging/build.sh.
import os
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT))
from jood_tv_core import VERSION

MAC = sys.platform == "darwin"
NAME = "Jood TV Remote"
UNUSED = ("QtNetwork", "QtSvg", "QtPdf", "QtQml", "QtQuick", "QtVirtualKeyboard", "QtOpenGL")

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "helper" / "joodmedia.jar"), "helper"), (str(ROOT / "assets" / "icon.png"), "assets"),
           (str(ROOT / "assets" / "symbols.ttf"), "assets"), (str(ROOT / "assets" / "symbols-LICENSE.txt"), "assets"),
           (str(ROOT / "packaging" / "THIRD_PARTY.txt"), ".")],
    hiddenimports=["jood_tv_core", "jood_tv_look", "jood_tv_remote", "jood_tv_share"],
    excludes=["tkinter", "unittest", "pydoc", "PySide6.QtNetwork", "PySide6.QtOpenGL", "PySide6.QtSvg"],
)


def needed(entry):
    """Leave out Qt parts the app never uses."""
    path = entry[0].replace("\\", "/")
    if path.rsplit("/", 1)[-1] in UNUSED:
        return False  # macOS: a link to a library that is left out
    return not (("/translations/" in path) or any(f"{part}." in path or f"{part[2:]}." in path for part in UNUSED)
                or "/plugins/tls/" in path or "/plugins/networkinformation/" in path
                or any(plugin in path for plugin in ("libqsvg", "libqpdf", "libqwebp", "libqtiff", "libqgtk3")))


a.datas = [entry for entry in a.datas if needed(entry)]
a.binaries = [entry for entry in a.binaries if needed(entry)]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="joodtv", console=not MAC, upx=False,
          target_arch=os.environ.get("TARGET_ARCH") or None)
files = COLLECT(exe, a.binaries, a.datas, name="jood-tv-remote", upx=False)

if MAC:
    app = BUNDLE(
        files, name=f"{NAME}.app", icon=str(ROOT / "build" / "icon.icns"),
        bundle_identifier="io.github.iq5sa.jood-tv-remote", version=VERSION,
        info_plist={
            "CFBundleDisplayName": NAME, "CFBundleName": NAME, "CFBundleVersion": VERSION,
            "LSMinimumSystemVersion": "12.0", "LSApplicationCategoryType": "public.app-category.utilities",
            "NSHighResolutionCapable": True,
            "NSLocalNetworkUsageDescription": "Jood TV Remote controls the TV on your network and shares videos with it.",
        })
