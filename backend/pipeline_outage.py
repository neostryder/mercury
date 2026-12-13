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

# The kind of failure for mail the mail host's IMAP server would not take.
DELIVERY_KIND = "MailHostDelivery"

_outages: dict[str, dict] = {}


def _kind(exc: BaseException) -> str:
    host = re.search(r"https?://([^/\s:]+(?::\d+)?)", str(exc))
    return f"{type(exc).__name__}@{host.group(1)}" if host else type(exc).__name__


def note_failure(exc: BaseException, now: float | None = None) -> str | None:
    """Record a pipeline failure. Returns the line to alert with when this
    failure should send one (a new outage, or a reminder for a long one), and
    None when an alert for this outage already went out."""
    return note_failure_kind(_kind(exc), now)


def note_failure_kind(kind: str, now: float | None = None) -> str | None:
    """Same as note_failure for a failure that has no exception, such as a
    delivery the mail host's IMAP server did not complete. The caller names the
    kind, so all failures of one cause are one outage."""
    now = time.monotonic() if now is None else now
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


def _close(match, subject: str, now: float | None) -> str | None:
    closing = {k: o for k, o in _outages.items() if match(k)}
    if not closing:
        return None
    now = time.monotonic() if now is None else now
    failures = sum(o["failures"] for o in closing.values())
    minutes = int((now - min(o["since"] for o in closing.values())) // 60)
    for k in closing:
        del _outages[k]
    return f"{subject} after {minutes} minutes and {failures} failed attempts."


def note_success(now: float | None = None) -> str | None:
    """Record a message that completed the pipeline. Returns the recovery line
    when any outage was open, and closes them all except a mail host outage,
    which a message that never touches the mailbox (a rejection, for one) says
    nothing about."""
    return _close(lambda k: k != DELIVERY_KIND, "Mercury pipeline is working again", now)


def note_delivery_success(now: float | None = None) -> str | None:
    """Record a message that reached the mailbox. Returns the recovery line
    when a mail host outage was open, and closes it."""
    return _close(lambda k: k == DELIVERY_KIND, "Mercury is delivering mail again", now)


def reset() -> None:
    _outages.clear()
