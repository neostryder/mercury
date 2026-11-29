import httpx
import pytest

import pipeline_outage


@pytest.fixture(autouse=True)
def _clean():
    pipeline_outage.reset()
    yield
    pipeline_outage.reset()


def test_first_failure_alerts_and_repeats_stay_quiet():
    exc = httpx.ConnectError("All connection attempts failed")
    assert pipeline_outage.note_failure(exc, now=0) is not None
    assert pipeline_outage.note_failure(exc, now=60) is None
    assert pipeline_outage.note_failure(exc, now=120) is None
    assert pipeline_outage.note_failure(exc, now=180) is None


def test_a_different_failure_is_its_own_outage():
    assert pipeline_outage.note_failure(httpx.ConnectError("down"), now=0) is not None
    assert pipeline_outage.note_failure(ValueError("bad judge answer"), now=10) is not None
    assert pipeline_outage.note_failure(ValueError("bad judge answer"), now=20) is None


def test_same_error_type_from_different_hosts_is_separate():
    a = httpx.ConnectError("connect to http://192.168.2.154:8009/classify failed")
    b = httpx.ConnectError("connect to http://192.168.2.20:8009/classify failed")
    assert pipeline_outage.note_failure(a, now=0) is not None
    assert pipeline_outage.note_failure(b, now=1) is not None


def test_long_outage_reminds_once_per_interval():
    exc = httpx.ConnectError("down")
    pipeline_outage.note_failure(exc, now=0)
    assert pipeline_outage.note_failure(exc, now=pipeline_outage.REMIND_AFTER_SECONDS - 1) is None
    reminder = pipeline_outage.note_failure(exc, now=pipeline_outage.REMIND_AFTER_SECONDS)
    assert reminder is not None and "6 hours" in reminder
    assert pipeline_outage.note_failure(exc, now=pipeline_outage.REMIND_AFTER_SECONDS + 1) is None


def test_success_reports_recovery_once_and_a_new_failure_alerts_again():
    exc = httpx.ConnectError("down")
    pipeline_outage.note_failure(exc, now=0)
    pipeline_outage.note_failure(exc, now=60)
    recovered = pipeline_outage.note_success(now=600)
    assert recovered is not None and "10 minutes" in recovered and "2 failed" in recovered
    assert pipeline_outage.note_success(now=700) is None
    assert pipeline_outage.note_failure(exc, now=800) is not None


def test_success_with_no_outage_is_silent():
    assert pipeline_outage.note_success(now=5) is None
