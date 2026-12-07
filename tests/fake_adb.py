#!/usr/bin/env python3
"""
A scripted stand-in for adb, for testing the deploy path without devices.

FAKE_ADB_SCENARIO  JSON file describing the device (see DEFAULTS)
FAKE_ADB_STATE     JSON file this script keeps its counters in
FAKE_ADB_LOG       every call is appended here as a JSON list of its args

Answers that are lists are played in order, the last one repeating.
"""

import json
import os
import sys

DEFAULTS = {
    "state": {},                 # serial -> get-state answer (default "device")
    "install": [[0, "Performing Streamed Install\nSuccess"]],
    "uninstall": [[0, "Success"]],
    "lock": ["isKeyguardShowing=false"],
    "resolve": "priority=0 preferredOrder=0 match=0x108000\ncom.example.app/com.unity3d.player.UnityPlayerActivity\n",
    "am_start": "Starting: Intent { cmp=com.example.app/.Main }\n",
    "monkey_rc": 0,
    "shell_on_rc": 0,
    "devices_out": None,         # replaces the `adb devices` listing (lines after the header)
    "mdns_out": "",              # `adb mdns services` output
    "serialno": {},              # transport -> getprop ro.serialno
}


def main(argv):
    with open(os.environ["FAKE_ADB_LOG"], "a") as f:
        f.write(json.dumps(argv) + "\n")
    sc = dict(DEFAULTS)
    if os.environ.get("FAKE_ADB_SCENARIO"):
        sc.update(json.load(open(os.environ["FAKE_ADB_SCENARIO"])))
    state_path = os.environ["FAKE_ADB_STATE"]
    try:
        st = json.load(open(state_path))
    except (OSError, ValueError):
        st = {}

    def nxt(key):
        seq = sc[key]
        i = st.get(key, 0)
        st[key] = i + 1
        json.dump(st, open(state_path, "w"))
        return seq[min(i, len(seq) - 1)]

    serial = ""
    if argv[:1] == ["-s"]:
        serial, argv = argv[1], argv[2:]
    cmd = argv[0] if argv else ""
    if cmd == "connect":
        print(f"connected to {argv[1]}")
        return 0
    if cmd == "mdns":
        sys.stdout.write(sc["mdns_out"])
        return 0
    if cmd == "devices":
        print("List of devices attached")
        if sc["devices_out"] is not None:
            sys.stdout.write(sc["devices_out"])
            return 0
        print("1WMHH000000000         device usb:1-1 product:eureka model:Quest_3 device:eureka transport_id:1")
        print("")
        return 0
    if cmd == "get-state":
        s = sc["state"].get(serial, "device")
        if s == "device":
            print("device")
            return 0
        print(f"error: device {s}" if s != "none" else f"error: device '{serial}' not found",
              file=sys.stderr)
        return 1
    if cmd in ("install", "uninstall"):
        rc, text = nxt(cmd)
        sys.stdout.write(text + ("\n" if text and not text.endswith("\n") else ""))
        return rc
    if cmd == "shell":
        line = " ".join(argv[1:])
        if line == "getprop ro.serialno":
            print(sc["serialno"].get(serial, serial))
            return 0
        if "dumpsys window policy" in line:
            print(nxt("lock"))
            return 0
        if "resolve-activity" in line:
            sys.stdout.write(sc["resolve"])
            return 0
        if line.startswith("am start"):
            sys.stdout.write(sc["am_start"])
            return 0
        if line.startswith("monkey"):
            return sc["monkey_rc"]
        if "stayon true" in line or "prox_close" in line:
            return sc["shell_on_rc"]
        return 0
    print(f"fake adb: unhandled {argv}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
