import unittest

import httpx

import pipeline_outage


class PipelineOutageTests(unittest.TestCase):
    def setUp(self):
        pipeline_outage.reset()
        self.addCleanup(pipeline_outage.reset)

    def test_first_failure_alerts_and_repeats_stay_quiet(self):
        exc = httpx.ConnectError("All connection attempts failed")
        self.assertIsNotNone(pipeline_outage.note_failure(exc, now=0))
        self.assertIsNone(pipeline_outage.note_failure(exc, now=60))
        self.assertIsNone(pipeline_outage.note_failure(exc, now=120))
        self.assertIsNone(pipeline_outage.note_failure(exc, now=180))

    def test_a_different_failure_is_its_own_outage(self):
        self.assertIsNotNone(pipeline_outage.note_failure(httpx.ConnectError("down"), now=0))
        self.assertIsNotNone(pipeline_outage.note_failure(ValueError("bad judge answer"), now=10))
        self.assertIsNone(pipeline_outage.note_failure(ValueError("bad judge answer"), now=20))

    def test_same_error_type_from_different_hosts_is_separate(self):
        a = httpx.ConnectError("connect to http://192.168.2.154:8009/classify failed")
        b = httpx.ConnectError("connect to http://192.168.2.20:8009/classify failed")
        self.assertIsNotNone(pipeline_outage.note_failure(a, now=0))
        self.assertIsNotNone(pipeline_outage.note_failure(b, now=1))

    def test_long_outage_reminds_once_per_interval(self):
        exc = httpx.ConnectError("down")
        interval = pipeline_outage.REMIND_AFTER_SECONDS
        pipeline_outage.note_failure(exc, now=0)
        self.assertIsNone(pipeline_outage.note_failure(exc, now=interval - 1))
        reminder = pipeline_outage.note_failure(exc, now=interval)
        self.assertIsNotNone(reminder)
        self.assertIn("6 hours", reminder)
        self.assertIsNone(pipeline_outage.note_failure(exc, now=interval + 1))

    def test_success_reports_recovery_once_and_a_new_failure_alerts_again(self):
        exc = httpx.ConnectError("down")
        pipeline_outage.note_failure(exc, now=0)
        pipeline_outage.note_failure(exc, now=60)
        recovered = pipeline_outage.note_success(now=600)
        self.assertIsNotNone(recovered)
        self.assertIn("10 minutes", recovered)
        self.assertIn("2 failed", recovered)
        self.assertIsNone(pipeline_outage.note_success(now=700))
        self.assertIsNotNone(pipeline_outage.note_failure(exc, now=800))

    def test_mail_host_failures_are_one_outage_and_only_a_delivery_closes_it(self):
        kind = pipeline_outage.DELIVERY_KIND
        self.assertIsNotNone(pipeline_outage.note_failure_kind(kind, now=0))
        self.assertIsNone(pipeline_outage.note_failure_kind(kind, now=60))
        self.assertIsNone(pipeline_outage.note_failure_kind(kind, now=120))
        # A message that never touches the mailbox says nothing about the host.
        self.assertIsNone(pipeline_outage.note_success(now=300))
        self.assertIsNone(pipeline_outage.note_failure_kind(kind, now=360))
        recovered = pipeline_outage.note_delivery_success(now=600)
        self.assertIn("delivering mail again", recovered)
        self.assertIn("10 minutes", recovered)
        self.assertIn("4 failed", recovered)
        self.assertIsNone(pipeline_outage.note_delivery_success(now=700))
        self.assertIsNotNone(pipeline_outage.note_failure_kind(kind, now=800))

    def test_a_delivery_does_not_close_a_pipeline_outage(self):
        pipeline_outage.note_failure(httpx.ConnectError("down"), now=0)
        self.assertIsNone(pipeline_outage.note_delivery_success(now=60))
        self.assertIsNotNone(pipeline_outage.note_success(now=120))

    def test_success_with_no_outage_is_silent(self):
        self.assertIsNone(pipeline_outage.note_success(now=5))


if __name__ == "__main__":
    unittest.main()
