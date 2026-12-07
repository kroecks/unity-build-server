"""
Notifications to a person's phone when the server is waiting on them.

Today that's one event: a deploy is waiting for a locked device to be
unlocked (the countdown banner on the web page). The banner only helps if
someone has the page open, so the server can also send:

  * a push to a URL (notify_url). Made for ntfy (https://ntfy.sh, or a
    self-hosted ntfy): POST the text to https://ntfy.sh/<your-topic> and the
    ntfy app on the phone pops it up. Any webhook that takes a plain-text POST
    works too; Title / Click / Priority / Tags headers are ntfy's and other
    services ignore them.
  * an email (notify_email_to), over SMTP (smtp_host, smtp_port, smtp_user,
    smtp_password, smtp_from; port 465 = SSL, otherwise STARTTLS when the
    server offers it).

Both are best-effort: a failure is logged and never touches the deploy.
"""

from __future__ import annotations

import asyncio
import smtplib
import ssl
import urllib.request
from email.message import EmailMessage
from typing import Callable, Optional


def configured(cfg: dict) -> bool:
    return bool(str(cfg.get("notify_url") or "").strip()
                or (str(cfg.get("notify_email_to") or "").strip() and str(cfg.get("smtp_host") or "").strip()))


def _push(url: str, title: str, body: str, link: str, urgent: bool) -> None:
    # Header values must be latin-1: keep them ASCII.
    def ascii_(s: str) -> str:
        return s.encode("ascii", "replace").decode("ascii")
    req = urllib.request.Request(url, data=body.encode("utf-8"), method="POST")
    req.add_header("Content-Type", "text/plain; charset=utf-8")
    req.add_header("Title", ascii_(title)[:200])
    req.add_header("Tags", "lock")
    if urgent:
        req.add_header("Priority", "high")
    if link:
        req.add_header("Click", ascii_(link))
    with urllib.request.urlopen(req, timeout=10) as r:
        r.read(256)


def _email(cfg: dict, title: str, body: str, link: str) -> None:
    to = [a.strip() for a in str(cfg.get("notify_email_to") or "").replace(";", ",").split(",") if a.strip()]
    host = str(cfg.get("smtp_host") or "").strip()
    if not to or not host:
        return
    port = int(cfg.get("smtp_port") or 587)
    user = str(cfg.get("smtp_user") or "")
    pw = str(cfg.get("smtp_password") or "")
    msg = EmailMessage()
    msg["Subject"] = title
    msg["From"] = str(cfg.get("smtp_from") or user or "unity-build-server@localhost")
    msg["To"] = ", ".join(to)
    msg.set_content(body + (f"\n\n{link}\n" if link else "\n"))
    ctx = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=ctx, timeout=15) as s:
            if user:
                s.login(user, pw)
            s.send_message(msg)
        return
    with smtplib.SMTP(host, port, timeout=15) as s:
        s.ehlo()
        if s.has_extn("starttls"):
            s.starttls(context=ctx)
            s.ehlo()
        if user:
            s.login(user, pw)
        s.send_message(msg)


def send_sync(cfg: dict, title: str, body: str, link: str = "", urgent: bool = True) -> list[str]:
    """Send to every configured channel. Returns the errors (empty = all sent)."""
    errors = []
    url = str(cfg.get("notify_url") or "").strip()
    if url:
        try:
            _push(url, title, body, link, urgent)
        except Exception as e:
            errors.append(f"push to {url}: {e}")
    if str(cfg.get("notify_email_to") or "").strip():
        try:
            _email(cfg, title, body, link)
        except Exception as e:
            errors.append(f"email: {e}")
    return errors


async def send(cfg: dict, title: str, body: str, link: str = "", urgent: bool = True) -> list[str]:
    errors = await asyncio.to_thread(send_sync, cfg, title, body, link, urgent)
    for e in errors:
        print(f"[notify] {e}", flush=True)
    return errors


class UnlockNotifier:
    """Watches the server's unlock waits and notifies once per new wait.

    waits() returns the same list /status sends the banner; each wait has a
    key, device_name, what, deadline, link (a #fragment on this server)."""

    def __init__(self, cfg: Callable[[], dict], waits: Callable[[], list], node_name: Callable[[], str]):
        self.cfg, self.waits, self.node_name = cfg, waits, node_name
        self.seen: set[str] = set()
        self.last_error = ""

    @staticmethod
    def wait_id(w: dict) -> str:
        return f"{w.get('build_id') or w.get('run_id') or ''}|{w.get('key') or w.get('device') or ''}|{w.get('deadline') or ''}"

    def message(self, w: dict, now: float) -> tuple[str, str, str]:
        left = max(0, int((w.get("deadline") or now) - now))
        dev = w.get("device_name") or w.get("device") or "a device"
        where = self.node_name()
        title = f"Unlock {dev}" + (f" ({where})" if where else "")
        body = (f"{w.get('reason') or 'Unlock'}: {dev} is locked. {w.get('what') or 'A deploy'} is waiting "
                f"for it - unlock it within {left // 60}:{left % 60:02d} or the install gives up.")
        base = str(self.cfg().get("public_url") or "").rstrip("/")
        link = f"{base}/{w.get('link') or ''}" if base else ""
        return title, body, link

    async def tick(self, now: float) -> None:
        cfg = self.cfg()
        current = {self.wait_id(w): w for w in self.waits()}
        new = [w for k, w in current.items() if k not in self.seen]
        self.seen = set(current)          # forget finished waits
        if not new or not configured(cfg) or cfg.get("notify_unlock", True) is False:
            return
        for w in new:
            title, body, link = self.message(w, now)
            errs = await send(cfg, title, body, link)
            self.last_error = "; ".join(errs)

    async def run(self, interval: float = 2.0, clock: Optional[Callable[[], float]] = None) -> None:
        import time
        clock = clock or time.time
        while True:
            try:
                await self.tick(clock())
            except Exception as e:
                print(f"[notify] {e!r}", flush=True)
            await asyncio.sleep(interval)
