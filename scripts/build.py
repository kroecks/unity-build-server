#!/usr/bin/env python3
"""
Build pipeline entry point (Python port of build.sh, in progress).

    build.py run
    build.py build
    build.py android deploy <launch-only|install-only|after-build> [artifact]
    build.py android install <apk> <serial>
    build.py android launch <serial>
    build.py android ready <serial>
    build.py steam

All other inputs come from the UBS_* environment, as for build.sh. Exit
status is 0 on success, else build.sh's status for the same failure (2 for a
merge that didn't go through, Unity's own for a failed Unity build).

`build` is git sync -> editor -> pre-build steps -> release guard -> Unity
player build -> build-info.json, then the Android install. For iOS it stops
after the Unity build; build.sh then runs the Xcode stage. build.sh calls
this for every build and every Android / Quest deploy. Run it with -I (the
package next to it is found by path, not sys.path).

`steam` hands a finished Windows build to your SteamPipe ContentBuilder
(ubsbuild/steam.py): fill its content folder, run your upload batch file.

`run` is build.sh itself for every platform but iOS (Install / launch-only,
Distribute, then `build`). The server runs it in place of build.sh where
there's no bash, i.e. on a Windows build machine.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ubsbuild import android, pipeline, steam   # noqa: E402
from ubsbuild.common import setup_stdio  # noqa: E402
from ubsbuild.procs import Exit          # noqa: E402

USAGE = __doc__.strip().split("\n\n")[1]


def main(argv) -> int:
    setup_stdio()
    try:
        return _dispatch(argv)
    except Exit as e:
        return e.rc


def _dispatch(argv) -> int:
    if argv == ["run"]:
        return pipeline.run()
    if argv == ["build"]:
        return pipeline.build()
    if argv == ["steam"]:
        return steam.upload()
    if len(argv) >= 2 and argv[0] == "android":
        cmd, rest = argv[1], argv[2:]
        if cmd == "deploy" and rest and rest[0] in android.DEPLOY_MODES:
            return android.deploy(rest[0], rest[1] if len(rest) > 1 else "")
        if cmd == "install" and len(rest) == 2:
            return 0 if android.install_apk(rest[0], rest[1]) else 1
        if cmd == "launch" and len(rest) == 1:
            if not android.device_ready(rest[0]):
                return 1
            android.launch(rest[0])
            return 0
        if cmd == "ready" and len(rest) == 1:
            return 0 if android.device_ready(rest[0]) else 1
        if cmd == "_revert-awake" and len(rest) == 6:
            return android.revert_awake(*rest)
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
