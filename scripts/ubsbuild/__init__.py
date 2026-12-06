"""
The build pipeline in Python, replacing scripts/build.sh a piece at a time.

Run through scripts/build.py. Standard library only, Python 3.9+, so it runs
with the server's own interpreter (UBS_PYTHON) or any python3 on PATH, on
macOS and Windows alike.

Ported so far:
  pipeline  `build.py build`: the whole build up to the player (git, editor,
            pre-build steps, release guard, Unity, build-info), then the
            Android install. iOS hands over to build.sh after Unity.
  gitsync   sync to origin/<branch>, clean-only merge + push-back
  editor    Unity editor + module install, batchmode runs with a live log
  android   adb deploy: readiness, install, wake, unlock wait, keep-awake,
            launch with args, and the per-device deploy loops.
  procs     inherited-output commands, set -e failures, group timeouts
Still in build.sh: the Install / Distribute short-circuits for iOS and the
Xcode stage (compile, sign, archive, install, TestFlight).
"""
