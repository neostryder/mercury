"""Collapses repeated pipeline failures into one alert per outage.

When a service Mercury depends on goes down (the injection classifier, the
judge), every ingest call fails, and the mail host retries each message several
times. Alerting on every failure sent about four Telegram messages per email.
This tracker keeps one outage per kind of failure: the first failure alerts,
repeats stay quiet (they are still logged), a reminder goes out if the outage
lasts a long time, and one message says when a message finally goes through.

A failure's kind is its exception class and the host of any URL in its text, so
a classifier outage and a judge outage are separate outages, but four retries of
the same message are one.
"""
import re
import time

# A long outage repeats its alert this often so it cannot go unseen.
REMIND_AFTER_SECONDS = 6 * 60 * 60

_outages: dict[str, dict] = {}


def _kind(exc: BaseException) -> str:
    host = re.search(r"https?://([^/\s:]+(?::\d+)?)", str(exc))
    return f"{type(exc).__name__}@{host.group(1)}" if host else type(exc).__name__


def note_failure(exc: BaseException, now: float | None = None) -> str | None:
    """Record a pipeline failure. Returns the line to alert with when this
    failure should send one (a new outage, or a reminder for a long one), and
    None when an alert for this outage already went out."""
    now = time.monotonic() if now is None else now
    kind = _kind(exc)
    outage = _outages.get(kind)
    if outage is None:
        _outages[kind] = {"since": now, "last_alert": now, "failures": 1}
        return "New outage."
    outage["failures"] += 1
    if now - outage["last_alert"] >= REMIND_AFTER_SECONDS:
        outage["last_alert"] = now
        hours = int((now - outage["since"]) // 3600)
        return f"Still failing after {hours} hours ({outage['failures']} failures)."
    return None


def note_success(now: float | None = None) -> str | None:
    """Record a message that completed the pipeline. Returns the recovery line
    when any outage was open, and closes them all."""
    if not _outages:
        return None
    now = time.monotonic() if now is None else now
    failures = sum(o["failures"] for o in _outages.values())
    minutes = int((now - min(o["since"] for o in _outages.values())) // 60)
    _outages.clear()
    return f"Mercury pipeline is working again after {minutes} minutes and {failures} failed attempts."


def reset() -> None:
    _outages.clear()
