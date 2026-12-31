"""Start file of the packaged app: no arguments opens the window, anything else is a command."""

import os
import sys

if sys.platform.startswith("linux"):
    # The package points this at its own libraries. adb, scrcpy and the rest need the system's.
    original = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
    os.environ.pop("LD_LIBRARY_PATH", None)
    if original:
        os.environ["LD_LIBRARY_PATH"] = original

if sys.argv[1:] in ([], ["gui"]):
    import jood_tv_remote
    jood_tv_remote.main()
else:
    import jood_tv_core
    sys.exit(jood_tv_core.cli())
