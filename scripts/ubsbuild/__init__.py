"""
The build pipeline in Python, replacing scripts/build.sh a piece at a time.

Run through scripts/build.py. Standard library only, Python 3.9+, so it runs
with the server's own interpreter (UBS_PYTHON) or any python3 on PATH, on
macOS and Windows alike.

Ported so far:
  android   adb deploy: readiness, install, wake, unlock wait, keep-awake,
            launch with args, and the per-device deploy loops.
Still in build.sh: git sync / merge, Unity editor install + batchmode build,
pre-build steps, release guard, and everything iOS / Xcode.
"""
