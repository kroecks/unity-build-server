"""
Ad-hoc power controls for Android / Quest devices (the device panel in the UI).

  wake         turn the screen on and dismiss a swipe-only lock screen
               (a PIN / pattern / password lock can't be dismissed over adb).
  stay awake   wake, then hold the device awake for N minutes (0 = until Idle):
                 phones   Android's "Stay awake while charging" (svc power stayon)
                          — only holds while the device has power (USB is fine)
                 Quest    the proximity override ("act as worn"), the same
                          broadcast build.sh's launch keep-awake uses
  idle         end the hold and put the screen to sleep.

Holds are kept on disk (device_power.json) so they outlive a server restart:
the setting itself lives on the device (stayon even survives a reboot), so
the server must remember to undo it. A sweep (every SWEEP_SECONDS) re-applies
active holds (a reboot or a build's keep-awake timer can drop them) and
releases expired ones; a device that's offline when its hold expires is
released as soon as it's seen again (pending_release).

Release always turns "Stay awake while charging" OFF rather than restoring an
earlier value: if a build's keep-awake was running when the hold started, the
"earlier value" would be ON and the device would never sleep again.

iOS has no equivalent: there's no host-side wake / unlock / keep-awake for
iPhone / iPad (see the UI note).
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from pathlib import Path
from typing import Callable, Optional

from . import devices as devmod

SWEEP_SECONDS = 30
MAX_MINUTES = 24 * 60          # longest timed hold; 0 = until Idle

_WAKE = "input keyevent KEYCODE_WAKEUP; wm dismiss-keyguard"
_HOLD = {"quest": "am broadcast -a com.oculus.vrpowermanager.prox_close",
         "android": "svc power stayon true"}
_UNHOLD = {"quest": "am broadcast -a com.oculus.vrpowermanager.automation_disable",
           "android": "svc power stayon false"}
_SLEEP = "input keyevent KEYCODE_SLEEP"

# One round trip for the panel's live status line. Each probe is optional:
# output formats vary by Android version, so anything not found is "unknown".
_STATUS = ("dumpsys power | grep -m1 -oE 'mWakefulness=[A-Za-z]+'; "
           "dumpsys activity activities 2>/dev/null | grep -m1 -oE 'mKeyguardShowing=(true|false)'; "
           "dumpsys window policy 2>/dev/null | grep -m1 -oE 'isKeyguardShowing=(true|false)|mShowingLockscreen=(true|false)'; "
           "echo stayon=$(settings get global stay_on_while_plugged_in); "
           "echo timeout=$(settings get system screen_off_timeout); "
           "dumpsys battery | grep -E '^ *(level|status|AC powered|USB powered):'")


class PowerHolds:
    def __init__(self, path: Path, adb_path: Callable[[], str], devices: "devmod.DeviceStore"):
        self.path = Path(path)
        self._adb = adb_path
        self._devices = devices
        self._lock = asyncio.Lock()
        self._holds: dict[str, dict] = self._read()

    # ---- persistence ----------------------------------------------------- #
    def _read(self) -> dict:
        try:
            with open(self.path) as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w") as f:
            json.dump(self._holds, f, indent=2)
        os.replace(tmp, self.path)

    # ---- views ------------------------------------------------------------ #
    def info(self, dev_id: str) -> Optional[dict]:
        """The hold on a device for the UI, or None. until 0 = until Idle."""
        h = self._holds.get(dev_id)
        if not h:
            return None
        return {"since": h["since"], "until": h["until"],
                "pending_release": bool(h.get("pending_release"))}

    def held_transports(self) -> list[str]:
        """adb serials of online devices with an active hold — build.sh leaves
        their keep-awake alone (UBS_HELD_AWAKE)."""
        out = []
        for dev_id, h in self._holds.items():
            d = self._devices.get(dev_id)
            if d and d.get("online") and not h.get("pending_release"):
                out.append(d.get("transport") or dev_id)
        return out

    # ---- adb -------------------------------------------------------------- #
    async def _sh(self, d: dict, script: str, timeout: float = 10) -> tuple[int, str]:
        return await devmod._run([self._adb(), "-s", d.get("transport") or d["id"],
                                  "shell", script], timeout=timeout)

    @staticmethod
    def _kind(d: dict) -> str:
        return "quest" if d.get("kind") == "quest" else "android"

    @staticmethod
    def _check(d: dict) -> None:
        if d.get("platform") != "android":
            raise ValueError("power controls are Android / Quest only")
        if not d.get("online"):
            raise ValueError(f"{d.get('name')} is {d.get('state') or 'offline'}")

    # ---- actions ---------------------------------------------------------- #
    async def wake(self, d: dict) -> str:
        self._check(d)
        rc, out = await self._sh(d, _WAKE)
        return out.strip()

    async def hold(self, d: dict, minutes: int) -> dict:
        """Wake and hold awake for `minutes` (0 = until Idle). Re-holding an
        already-held device just sets the new end time."""
        self._check(d)
        if not 0 <= minutes <= MAX_MINUTES:
            raise ValueError(f"minutes must be 0 (until Idle) to {MAX_MINUTES}")
        async with self._lock:
            await self._sh(d, f"{_WAKE}; {_HOLD[self._kind(d)]}")
            now = time.time()
            prev = self._holds.get(d["id"], {})
            self._holds[d["id"]] = {"since": prev.get("since") if prev and not prev.get("pending_release") else now,
                                    "until": now + minutes * 60 if minutes else 0,
                                    "kind": self._kind(d)}
            self._write()
        return self.info(d["id"])

    async def idle(self, dev_id: str) -> dict:
        """End the hold (if any) and sleep the screen. An offline device's
        hold is released when it comes back."""
        d = self._devices.get(dev_id)
        async with self._lock:
            had = dev_id in self._holds
            if d and d.get("online") and d.get("platform") == "android":
                kind = self._holds.get(dev_id, {}).get("kind") or self._kind(d)
                await self._sh(d, f"{_UNHOLD[kind]}; {_SLEEP}")
                self._holds.pop(dev_id, None)
                released = True
            elif had:
                self._holds[dev_id]["pending_release"] = True
                released = False
            else:
                raise ValueError(f"{(d or {}).get('name', dev_id)} is offline")
            self._write()
        return {"released": released, "had_hold": had}

    def forget(self, dev_id: str) -> None:
        """The device was forgotten in the UI: drop its hold (nothing to reach)."""
        if self._holds.pop(dev_id, None) is not None:
            self._write()

    async def status(self, d: dict) -> dict:
        """Live screen / lock / battery state for the panel (best effort)."""
        if d.get("platform") != "android" or not d.get("online"):
            return {}
        rc, out = await self._sh(d, _STATUS, timeout=12)
        s: dict = {}
        if m := re.search(r"mWakefulness=(\w+)", out):
            s["screen"] = {"Awake": "on", "Asleep": "off", "Dozing": "dozing",
                           "Dreaming": "screensaver"}.get(m.group(1), m.group(1).lower())
        if m := re.search(r"(?:mKeyguardShowing|isKeyguardShowing|mShowingLockscreen)=(true|false)", out):
            s["locked"] = m.group(1) == "true"
        if m := re.search(r"stayon=(\d+)", out):
            s["stay_on_while_charging"] = m.group(1) != "0"
        if m := re.search(r"timeout=(\d+)", out):
            s["screen_timeout_s"] = int(m.group(1)) // 1000
        if m := re.search(r"level:\s*(\d+)", out):
            s["battery"] = int(m.group(1))
        plugged = [k for k in ("AC", "USB") if re.search(rf"{k} powered:\s*true", out)]
        if m := re.search(r"status:\s*(\d+)", out):
            s["charging"] = m.group(1) in ("2", "5")      # BATTERY_STATUS_CHARGING / FULL
        s["power_source"] = "/".join(plugged)
        return s

    # ---- background ------------------------------------------------------- #
    async def sweep(self) -> None:
        """Release expired / pending holds; re-apply the rest on online devices."""
        now = time.time()
        async with self._lock:
            changed = False
            for dev_id, h in list(self._holds.items()):
                d = self._devices.get(dev_id)
                if d is None:                       # forgotten
                    self._holds.pop(dev_id); changed = True; continue
                if not d.get("online"):
                    if h["until"] and now >= h["until"] and not h.get("pending_release"):
                        h["pending_release"] = True; changed = True
                    continue
                if h.get("pending_release") or (h["until"] and now >= h["until"]):
                    rc, _ = await self._sh(d, _UNHOLD[h.get("kind", "android")])
                    if rc == 0:
                        self._holds.pop(dev_id); changed = True
                    elif not h.get("pending_release"):
                        h["pending_release"] = True; changed = True
                else:
                    await self._sh(d, _HOLD[h.get("kind", "android")])
            if changed:
                self._write()

    async def run(self) -> None:
        while True:
            try:
                if self._holds:                     # no holds = no adb traffic
                    await self._devices.scan(max_age=SWEEP_SECONDS)
                    await self.sweep()
            except Exception as e:                  # never let the loop die
                print(f"[device power] sweep failed: {e!r}", flush=True)
            await asyncio.sleep(SWEEP_SECONDS)
