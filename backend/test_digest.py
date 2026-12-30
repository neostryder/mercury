import asyncio
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import digest


def _iso(hours_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()


class DigestGatherTests(unittest.TestCase):
    def _fake_get(self, pages: dict[str, list[dict]]):
        calls = []

        async def fake_get(client, base_url, path):
            calls.append(path)
            route, _, query = path.partition("?")
            if route == "/dashboard/api/summary":
                return {"last24h": {"total": 3}, "last7d": {"ruleChanges": 1}}
            if route == "/dashboard/api/filtering":
                return {
                    "sender_lists": {"blacklist": ["a.example"], "whitelist": ["b.example", "c.example"]},
                    "blacklist_patterns": ["spam.*"],
                    "semantic_rules": {"550": ["scam"], "421": []},
                    "custom_actions": [{"selector": "d.example"}],
                }
            params = dict(p.split("=") for p in query.split("&"))
            offset, limit = int(params["offset"]), int(params["limit"])
            rows = pages.get(route, [])
            return {"rows": rows[offset:offset + limit], "hasMore": offset + limit < len(rows)}

        return fake_get, calls

    def test_reads_paginated_rows_and_stops_past_the_window(self):
        messages = [
            {"received_at": _iso(h), "verdict": "CLEAN", "category": "OTHER", "enforced_disposition": "250"}
            for h in (1, 2, 3, 30, 31, 32)
        ]
        fake_get, calls = self._fake_get({"/dashboard/api/messages": messages})
        with (
            patch.object(digest, "_get", fake_get),
            patch.object(digest, "PAGE_SIZE", 3),
            patch.object(digest, "WORKER_LOG_URL", "https://mercury.example.com/log"),
            patch.object(digest, "CF_ACCESS_CLIENT_ID", "test-id"),
            patch.object(digest, "CF_ACCESS_CLIENT_SECRET", "test-value"),
        ):
            stats = asyncio.run(digest.gather_stats())

        self.assertEqual(len(stats["recent_messages"]), 3)
        self.assertFalse(stats["messages_capped"])
        self.assertEqual(stats["rule_count"], 6)
        message_calls = [c for c in calls if c.startswith("/dashboard/api/messages")]
        self.assertEqual(len(message_calls), 2)

    def test_marks_the_window_capped_when_pages_run_out(self):
        messages = [
            {"received_at": _iso(0.1), "verdict": "CLEAN", "category": "OTHER", "enforced_disposition": "250"}
            for _ in range(10)
        ]
        fake_get, _ = self._fake_get({"/dashboard/api/messages": messages})
        with (
            patch.object(digest, "_get", fake_get),
            patch.object(digest, "PAGE_SIZE", 2),
            patch.object(digest, "MAX_PAGES", 3),
            patch.object(digest, "WORKER_LOG_URL", "https://mercury.example.com/log"),
            patch.object(digest, "CF_ACCESS_CLIENT_ID", "test-id"),
            patch.object(digest, "CF_ACCESS_CLIENT_SECRET", "test-value"),
        ):
            stats = asyncio.run(digest.gather_stats())

        self.assertTrue(stats["messages_capped"])
        self.assertEqual(len(stats["recent_messages"]), 6)



class AccessCredentialTests(unittest.TestCase):
    def test_strips_the_header_label_copied_with_the_value(self):
        cases = {
            "CF-Access-Client-Id: abc.access": "abc.access",
            "cf-access-client-secret:xyz": "xyz",
            "  plain-value \t": "plain-value",
        }
        for raw, want in cases.items():
            with self.subTest(raw=raw), patch.dict("os.environ", {"MERCURY_DIGEST_TEST": raw}):
                self.assertEqual(digest._access_credential("MERCURY_DIGEST_TEST"), want)

    def test_missing_stays_missing(self):
        with patch.dict("os.environ", {}, clear=False):
            self.assertIsNone(digest._access_credential("MERCURY_DIGEST_UNSET_NAME"))


class LinkFilterTests(unittest.TestCase):
    def _stats(self):
        message = {
            "received_at": None,
            "alert_level": "STANDARD",
            "from_display": "Deals <promo@spam-shop.example>",
            "subject": "Win at https://modelconventions.example/offer",
            "reasoning": "Bulk mail linking to modelconventions.example, a known lure.",
        }
        return {
            "summary": {},
            "recent_messages": [message],
            "messages_capped": False,
            "rule_count": 0,
            "verdict_counts": digest.Counter(),
            "category_counts": digest.Counter(),
            "hard_bounces": [],
            "action_required": [message],
            "ledger": [{"at": None, "kind": "Rule add", "detail": "Block *@spam-shop.example"}],
            "generated_at": datetime.now(timezone.utc),
        }

    def test_quoted_hostnames_are_defanged_in_the_rendered_digest(self):
        body = digest.render_html(self._stats(), "Mail from modelconventions.example spiked.")
        self.assertNotIn("modelconventions.example", body)
        self.assertIn("modelconventions[.]example", body)
        self.assertNotIn("spam-shop.example", body)
        self.assertIn("https://mercury.rpgm.tools/", body)

    def test_a_blocked_hostname_is_defanged_and_the_send_retried(self):
        error = digest.smtplib.SMTPDataError(
            554, b"Link hostname of lure.example was detected by Cloudflare's Family DNS"
        )
        with (
            patch.object(digest.smtplib, "SMTP_SSL") as smtp_ssl,
            patch.object(digest, "SMTP_USER", "u"),
            patch.object(digest, "SMTP_PASSWORD", "p"),
        ):
            server = smtp_ssl.return_value.__enter__.return_value
            server.send_message.side_effect = [error, None]
            digest.send_email("Digest", "<p>see lure.example</p>")

        self.assertEqual(server.send_message.call_count, 2)
        retried = server.send_message.call_args_list[1].args[0].as_string()
        self.assertNotIn("lure.example", retried)

    def test_an_unrelated_rejection_is_raised(self):
        with (
            patch.object(digest.smtplib, "SMTP_SSL") as smtp_ssl,
            patch.object(digest, "SMTP_USER", "u"),
            patch.object(digest, "SMTP_PASSWORD", "p"),
        ):
            server = smtp_ssl.return_value.__enter__.return_value
            server.send_message.side_effect = digest.smtplib.SMTPDataError(554, b"Message rejected")
            with self.assertRaises(digest.smtplib.SMTPDataError):
                digest.send_email("Digest", "<p>hello</p>")
        self.assertEqual(server.send_message.call_count, 1)


class DigestDeliveryTests(unittest.TestCase):
    def test_daily_digest_can_still_send_email_when_enabled(self):
        stats = {"generated_at": datetime(2026, 11, 19, tzinfo=timezone.utc)}
        with (
            patch.object(digest, "gather_stats", AsyncMock(return_value=stats)),
            patch.object(digest, "build_insights", AsyncMock(return_value="All quiet.")),
            patch.object(digest, "render_html", return_value="<p>All quiet.</p>"),
            patch.object(digest, "DIGEST_EMAIL_ENABLED", True, create=True),
            patch.object(digest, "send_email") as smtp,
            patch.object(digest.cresset_mirror, "send_digest", AsyncMock()) as mirror,
        ):
            asyncio.run(digest.run_digest_once(None))
        smtp.assert_called_once()
        mirror.assert_awaited_once()

    def test_daily_digest_reaches_cresset_without_sending_email(self):
        async def post(path, payload):
            smtp.assert_not_called()
            self.assertEqual(path, "/v1/events")
            self.assertEqual(payload["fingerprint"], "mercury-digest-2026-11-19")
            return True

        stats = {"generated_at": datetime(2026, 11, 19, tzinfo=timezone.utc)}
        with (
            patch.object(digest, "gather_stats", AsyncMock(return_value=stats)),
            patch.object(digest, "build_insights", AsyncMock(return_value="All quiet.")),
            patch.object(digest, "render_html", return_value="<p>All quiet.</p>"),
            patch.object(digest, "send_email") as smtp,
            patch.object(digest, "DIGEST_EMAIL_ENABLED", False, create=True),
            patch.object(digest.cresset_mirror, "delivery_mode", AsyncMock(return_value="cresset")),
            patch.object(digest.cresset_mirror, "_post", AsyncMock(side_effect=post)) as send_copy,
        ):
            asyncio.run(digest.run_digest_once(None))
        send_copy.assert_awaited_once()

    def test_digest_does_not_require_smtp_credentials(self):
        with (
            patch.object(digest, "WORKER_LOG_URL", "https://example.test/log"),
            patch.object(digest, "CF_ACCESS_CLIENT_ID", "id"),
            patch.object(digest, "CF_ACCESS_CLIENT_SECRET", "secret"),
            patch.object(digest, "SMTP_USER", None),
            patch.object(digest, "SMTP_PASSWORD", None),
            patch.object(digest, "DIGEST_EMAIL_ENABLED", False, create=True),
        ):
            self.assertEqual(digest._digest_enabled(), (True, ""))


class DigestInsightOutputTests(unittest.TestCase):
    """The paragraph that comes back is checked, not just the prompt."""

    def _stats(self) -> dict:
        return {
            "summary": {
                "last24h": {"total": 18, "hardBounces": 7, "urgent": 0, "actions": 10},
                "last7d": {"ruleChanges": 0},
            },
            "recent_messages": [],
            "hard_bounces": [],
            "rule_count": 59,
            "verdict_counts": {"LEGIT": 11, "SPAM": 7},
            "category_counts": {"OTHER": 18},
            "action_required": [],
        }

    def _paragraph(self, text: str) -> str:
        class _Judge:
            async def ask(self, prompt: str) -> str:
                return text

        return asyncio.run(digest.build_insights(self._stats(), _Judge()))

    def test_a_false_ranking_is_removed(self):
        out = self._paragraph(
            "Hard bounces were the largest category this window, outnumbering "
            "legitimate mail. The mix is unremarkable otherwise."
        )
        self.assertNotIn("largest", out.lower())
        self.assertNotIn("outnumbering", out.lower())
        self.assertIn("unremarkable", out)

    def test_a_false_correspondence_is_removed(self):
        out = self._paragraph(
            "The action count tracks the hard-bounce rate, which reflects how "
            "the filtering rules are performing."
        )
        self.assertNotIn("tracks", out.lower())
        self.assertNotIn("reflects", out.lower())

    def test_a_paragraph_with_only_claim_sentences_falls_back_without_restating(self):
        # CORRECTED 2026-11-27.  This test used to assert that the fallback
        # RESTATES the figures ("18", "7").  That assertion encoded a defect:
        # the stat cards and the breakdown tables already carry those counts,
        # directly above and below the insights box, so a fallback that
        # repeats them is the forbidden restatement the brief bans.  The
        # remedy that closed the exemption leak traded a forbidden claim for
        # a forbidden restatement, and this is where that trade showed up.
        #
        # The fallback must still be a NON-EMPTY paragraph -- the email
        # always ships one -- but it must name NO figure and assert NO
        # comparison.
        out = self._paragraph("Hard bounces were the largest share of all messages.")
        self.assertNotIn("largest", out.lower())
        self.assertTrue(out.strip(), "the fallback must still ship a paragraph")
        self.assertNotIn("18", out)
        self.assertNotIn("7", out)

    def test_the_fallback_is_scanned_by_the_guard(self):
        # The fallback used to BYPASS the guard: build_insights returned
        # `cleaned or _safe_insights(stats)`, so the one path to the mailbox
        # the guard never read was the one that shipped when the judge's
        # paragraph was entirely stripped.  It is scanned now.
        out = self._paragraph("Hard bounces were the largest share of all messages.")
        self.assertEqual(digest._claim_violations(out, digest._stat_numbers(self._stats())), [])

    def test_every_tense_of_run_ahead_of_is_a_rank_claim(self):
        # "run ahead of" is IRREGULAR: (?:s|ed|ing)? on "ran" yields
        # rans/raned/raning and misses "runs ahead of".  The forms are
        # enumerated, and the object of "ahead of" must be a COUNTER so the
        # English idiom ("ahead of schedule") is not dropped.
        for sentence in (
            "The bounce rate ran ahead of the message volume.",
            "The bounce rate runs ahead of the message volume.",
            "The bounce rate is running ahead of the message volume.",
            "The bounce rate ahead of the message volume.",
        ):
            with self.subTest(sentence=sentence):
                self.assertTrue(digest._claim_violations(sentence, digest._stat_numbers(self._stats())))

    def test_the_idiom_ahead_of_schedule_is_not_a_rank_claim(self):
        # A matcher that over-fires is a defect too: it removes an honest
        # sentence from the email.  "ahead of schedule" names no counter, so
        # it is not a comparison of counters.
        for sentence in (
            "The filter was running ahead of schedule.",
            "The new rule is running ahead of the curve.",
        ):
            with self.subTest(sentence=sentence):
                violations = digest._claim_violations(sentence, digest._stat_numbers(self._stats()))
                self.assertFalse([v for v in violations if "rank claim" in v], violations)

    def test_an_honest_paragraph_survives_untouched(self):
        text = "Two senders accounted for the new rules; the rest of the window was uneventful."
        out = self._paragraph(text)
        self.assertEqual(out, text)

    def test_a_numeric_bound_is_not_treated_as_a_ranking(self):
        text = "At least 10 rules applied during this window, and the day was uneventful."
        out = self._paragraph(text)
        self.assertEqual(out, text)

    def test_prose_without_a_counter_is_not_scoped_in(self):
        text = "Most tools in the pipeline are uneventful, which is worth noting."
        out = self._paragraph(text)
        self.assertEqual(out, text)

    def test_an_inflected_correspondence_is_removed(self):
        out = self._paragraph(
            "The action count reflect the hard-bounce rate, which track how "
            "the filtering rules are performing."
        )
        self.assertNotIn("reflect", out.lower())
        self.assertNotIn("track", out.lower())

    def test_an_inflected_ranking_is_removed(self):
        out = self._paragraph(
            "Hard bounces exceed the message count, and two senders shares "
            "the new rules. The mix is unremarkable otherwise."
        )
        self.assertNotIn("exceed", out.lower())
        self.assertNotIn("shares", out.lower())
        self.assertIn("unremarkable", out)

    def test_a_correspondence_word_without_a_counter_is_not_scoped_in(self):
        text = "The tool will explain the result and track each change."
        out = self._paragraph(text)
        self.assertEqual(out, text)

    def test_an_inflection_does_not_strip_honest_prose(self):
        text = "Two senders accounted for the new rules; the rest of the window was uneventful."
        out = self._paragraph(text)
        self.assertEqual(out, text)


class DigestInsightRuleCoverageTests(unittest.TestCase):
    """Every rule in the insights prompt has a matcher: trend, cause, advice,
    and restatement as well as ranking and correspondence."""

    _stats = DigestInsightOutputTests._stats
    _paragraph = DigestInsightOutputTests._paragraph

    def test_a_trend_claim_is_removed(self):
        for sentence in (
            "Hard bounces spiked in this window.",
            "The message count dropped compared with yesterday.",
            "Spam verdicts rose in this window.",
            "Actions taken were up from the baseline.",
            "There was an uptick in sender activity.",
            "Mail volume is trending toward fewer messages.",
        ):
            out = self._paragraph(sentence + " The rest of the window was uneventful.")
            self.assertEqual(out, "The rest of the window was uneventful.", sentence)

    def test_a_cause_claim_is_removed(self):
        for sentence in (
            "The reason for the hard bounces is a stale sender list.",
            "The bounce count stems from a few dead domains.",
            "Spam messages are attributable to one sender.",
            "That is why the filter acted on ten messages.",
        ):
            out = self._paragraph(sentence + " The rest of the window was uneventful.")
            self.assertEqual(out, "The rest of the window was uneventful.", sentence)

    def test_advice_is_removed(self):
        for sentence in (
            "You should review the standing rules.",
            "It is worth reviewing the sender list.",
            "Consider pruning the rule list.",
            "I recommend a cleanup of the filters.",
        ):
            out = self._paragraph(sentence + " The rest of the window was uneventful.")
            self.assertEqual(out, "The rest of the window was uneventful.", sentence)

    def test_a_restatement_of_the_tables_is_removed(self):
        out = self._paragraph(
            "The window held 18 messages, 7 hard bounces, and 10 actions. "
            "Two senders accounted for the new rules."
        )
        self.assertEqual(out, "Two senders accounted for the new rules.")

    def test_a_sentence_with_one_figure_is_kept(self):
        text = "Every one of the 18 messages was read; nothing else stood out."
        self.assertEqual(self._paragraph(text), text)

    def test_small_numbers_are_not_a_restatement(self):
        text = "One sender and zero urgent alerts made the window uneventful."
        self.assertEqual(self._paragraph(text), text)

    def test_an_honest_nothing_stands_out_sentence_survives(self):
        text = "Nothing unusual stands out in this window."
        self.assertEqual(self._paragraph(text), text)

    def test_a_trend_word_without_a_counter_is_not_scoped_in(self):
        text = "The weather was nice and the coffee dropped on the floor."
        self.assertEqual(self._paragraph(text), text)


class DigestInsightNegationTests(unittest.TestCase):
    _stats = DigestInsightOutputTests._stats
    _paragraph = DigestInsightOutputTests._paragraph

    def test_without_explaining_keeps_the_whole_paragraph(self):
        text = (
            "The window was uneventful. Two senders accounted for the new rules. "
            "The digest reports message counts WITHOUT EXPLAINING them. "
            "The tables carry the details. Nothing unusual stands out."
        )
        self.assertEqual(self._paragraph(text), text)

    def test_negated_claims_are_kept(self):
        for sentence in (
            "The rule count does not explain the action count.",
            "These rule counts do not explain the action count.",
            "The filter doesn't explain the verdicts.",
            "The filters don't explain the verdicts.",
            "The filter did not explain the verdicts.",
            "The filter didn't explain the verdicts.",
            "No cause is implied by these message counts.",
            "Nothing here suggests a cause for these message counts.",
            "The message count was not caused by the new rule.",
            "The message count cannot be attributed to the new rule.",
            "The message count can't be attributed to the new rule.",
            "The filter never explains the verdicts.",
            "None of these counts explains the verdicts.",
            "Neither count explains the message verdicts.",
            "The digest neither tracks nor explains the message counts.",
            "There is no way to explain the message counts.",
            "The digest is unable to explain the message counts.",
            "The digest offers no advice to prune the sender list.",
            "The message count is not rising.",
            "The message counts are not rising.",
            "The message count isn't rising.",
            "The message counts aren't rising.",
            "The message count was not rising.",
            "The message count wasn't rising.",
            "The action count does not stem from the rule count.",
            "The action count is not the result of the rule count.",
            "The digest does not recommend pruning the sender list.",
            "The sender list is not worth reviewing.",
            "The digest does not consider pruning the sender list.",
            "No action should prune the sender list.",
            "These rules do not dominate the sender counts.",
            "The message count is not the largest.",
            "The digest does not correlate sender counts.",
            "The digest does not in any way explain the message counts.",
        ):
            with self.subTest(sentence=sentence):
                self.assertEqual(digest._claim_violations(sentence), [])
                self.assertEqual(self._paragraph(sentence), sentence)

    def test_asserted_claims_are_removed(self):
        for sentence in (
            "This explains the rise in message counts.",
            "The messages were caused by the new rule.",
            "You should prune the sender list.",
            "The rule count is the largest.",
            "The rules dominate the sender counts.",
            "The rule count stems from sender activity.",
            "The rule count is attributed to sender activity.",
            "The message count is rising.",
            "I recommend reviewing the sender list.",
            "No outage occurred and the recorded rule activity explains the count.",
            "No outage occurred, and this explains the message count.",
            "No outage occurred; this explains the message count.",
            "No outage occurred: this explains the message count.",
            "No outage occurred but this explains the message count.",
            "No outage occurred however this explains the message count.",
            "The digest not only explains the message count.",
            "The digest not only records mail but also explains the count.",
            "The digest never explains mail, yet explains the action count.",
            "The digest never recommends pruning, yet recommends a rule audit.",
            "The count never rose, but rose in the message window.",
            "The rule count is not the largest, but the action count is the largest.",
            "The count does not stem from mail, but stems from sender activity.",
            "The filter explains the message count without further details.",
            "Without explaining the counts, you should prune the list.",
        ):
            with self.subTest(sentence=sentence):
                self.assertTrue(digest._claim_violations(sentence))
                kept = "The rest of the window was uneventful."
                self.assertEqual(self._paragraph(sentence + " " + kept), kept)

    def test_negation_does_not_exempt_restated_figures(self):
        sentence = "The digest does not explain the 18 messages and 7 hard bounces."
        self.assertEqual(
            digest._claim_violations(sentence, frozenset({"18", "7"})),
            ["restatement of the tables"],
        )
        kept = "The rest of the window was uneventful."
        self.assertEqual(self._paragraph(sentence + " " + kept), kept)


class DigestInsightPromptTests(unittest.TestCase):
    """The insights prompt must not invite a trend, a cause, or a directive."""

    def _stats(self) -> dict:
        return {
            "summary": {
                "last24h": {"total": 31, "hardBounces": 15, "urgent": 0, "actions": 17},
                "last7d": {"ruleChanges": 0},
            },
            "recent_messages": [],
            "hard_bounces": [],
            "rule_count": 59,
            "verdict_counts": {"LEGIT": 15, "SPAM": 13},
            "category_counts": {"OTHER": 31},
            "action_required": [],
        }

    def _prompt(self) -> str:
        captured: dict[str, str] = {}

        class _Judge:
            async def ask(self, prompt: str) -> str:
                captured["prompt"] = prompt
                return "A paragraph."

        asyncio.run(digest.build_insights(self._stats(), _Judge()))
        return captured["prompt"]

    def test_prompt_forbids_trend_cause_and_directive(self):
        prompt = self._prompt()
        lowered = prompt.lower()
        self.assertIn("do not assert a trend", lowered)
        self.assertIn("do not infer a cause", lowered)
        self.assertIn("do not issue maintenance advice", lowered)
        self.assertIn("no prior day, no baseline", lowered)

    def test_prompt_does_not_ask_for_a_spike_or_drop(self):
        lowered = self._prompt().lower()
        self.assertNotIn("a spike or drop in", lowered)

    def test_prompt_still_supplies_the_statistics(self):
        prompt = self._prompt()
        self.assertIn("Messages in the last 24 hours: 31", prompt)
        self.assertIn("Hard bounces: 15", prompt)


class DigestRankMatcherExemptionTests(unittest.TestCase):
    """A comparative bound stating a SHARE of the same counter family is a
    ratio the brief PERMITS, not a ranking claim (locked 2026-11-23).

    The brief says: "The ratio of hard bounces to messages is what this
    window shows."  The guard used to catch "more than a third of what
    arrived hard-bounced" as a rank claim, because "more than" is a rank
    term with no exemption -- while the SAME ratio worded differently
    ("roughly one bounce in three messages") passed cleanly.

    The remedy is a narrow exemption on the MATCHER, never a relaxation
    of the rule.  These controls hold BOTH directions: the permitted form
    survives, and the forbidden rankings still fail.
    """

    _stats = DigestInsightOutputTests._stats
    _paragraph = DigestInsightOutputTests._paragraph

    def test_a_permitted_comparative_ratio_survives(self):
        out = self._paragraph(
            "More than a third of what arrived hard-bounced in this window. "
            "The rest of the window was uneventful."
        )
        self.assertIn("hard-bounced", out.lower())
        self.assertNotEqual(out.strip(),
                            "The rest of the window was uneventful.")

    def test_the_same_ratio_wording_differs_but_also_survives(self):
        out = self._paragraph(
            "Roughly one bounce in three messages was recorded in this "
            "window. The rest of the window was uneventful."
        )
        self.assertIn("one bounce in three", out.lower())

    def test_a_genuine_ranking_is_still_removed(self):
        out = self._paragraph(
            "Spam outnumbered legitimate mail in this window. "
            "The rest of the window was uneventful."
        )
        self.assertNotIn("outnumbered", out.lower())

    def test_a_comparative_bound_naming_a_different_quantity_is_still_removed(self):
        out = self._paragraph(
            "More than half the mail was promotional compared to last week. "
            "The rest of the window was uneventful."
        )
        self.assertNotIn("more than half", out.lower())

    def test_the_other_rank_terms_are_untouched(self):
        out = self._paragraph(
            "The largest category was promotional mail in this window. "
            "The rest of the window was uneventful."
        )
        self.assertNotIn("largest", out.lower())


class DigestRankClaimExemptionScopeTests(unittest.TestCase):
    """A guard's exemption is scoped to the CLAIM it licenses, not to the
    sentence that carries it (locked 2026-11-26).

    Measured 2026-11-26 against the running container: the exemption was
    applied to the whole SENTENCE, so a bound riding alongside any ranking
    waived it.  All four claim forms the advisory named stayed open, and a
    paragraph carrying three forbidden claims shipped to the mailbox owner.

    These controls hold BOTH directions: every breach form is DROPPED, and
    every licensed bound form is KEPT.
    """

    _stats = DigestInsightOutputTests._stats
    _paragraph = DigestInsightOutputTests._paragraph

    _FORMS = (
        ("ran ahead of",
         "At least one third of the mail was hard bounces, and spam ran "
         "ahead of every other verdict in the window.",
         "At least one third of the mail was hard bounces in the window."),
        ("split evenly",
         "At most a fifth of the mail was promotional, and the verdicts split "
         "evenly between spam and legitimate mail.",
         "At most a fifth of the mail was promotional in the window."),
        ("the remainder",
         "At least one third of the mail was hard bounces, and the remainder "
         "was promotional.",
         "At least one third of the mail was hard bounces in the window."),
        ("the largest",
         "At most a fifth of the mail was hard bounces, and spam was the "
         "largest category in the window.",
         "At most a fifth of the mail was hard bounces in the window."),
    )

    def test_every_named_breach_form_is_dropped(self):
        for label, breach, _licensed in self._FORMS:
            with self.subTest(label):
                out = self._paragraph(breach + " The rest of the window was uneventful.")
                # The breach sentence is dropped; the honest tail survives.
                self.assertEqual(out.strip(), "The rest of the window was uneventful.",
                                 "the breach form survived: %s" % label)
                self.assertNotIn(breach[:40].lower(), out.lower(),
                                 "the breach form survived: %s" % label)

    def test_every_named_licensed_form_is_kept(self):
        for label, _breach, licensed in self._FORMS:
            with self.subTest(label):
                out = self._paragraph(licensed + " The rest of the window was uneventful.")
                self.assertIn(licensed, out, "the licensed form was dropped: %s" % label)

    def test_a_bound_alone_is_still_not_a_ranking(self):
        text = ("At least 10 rules applied during this window, and the day "
                "was uneventful.")
        self.assertEqual(self._paragraph(text), text)

    def test_a_share_elsewhere_does_not_license_a_different_comparative(self):
        out = self._paragraph(
            "More than half the mail was promotional, and more than a third "
            "of what arrived hard-bounced. The rest of the window was "
            "uneventful."
        )
        self.assertNotIn("more than half", out.lower())


class DigestComparisonBandAndOperationalConclusionTests(unittest.TestCase):
    """Two rule classes the brief forbids had NO matcher at all
    (measured 2026-11-26: 6 of 8 rule probes were dropped, and the two
    that survived are exactly the forms the shipped paragraph used).

    A comparison of the SPREAD of two breakdowns asserts a relationship
    between counters the statistics do not relate.  A conclusion about the
    PIPELINE's operation is a claim about the window, so it is judged
    before the counter-noun gate.
    """

    _stats = DigestInsightOutputTests._stats
    _paragraph = DigestInsightOutputTests._paragraph

    def test_a_comparison_band_claim_is_removed(self):
        out = self._paragraph(
            "Verdicts settled into a narrow band while the senders behind "
            "them spread across a wider mix of categories. The rest of the "
            "window was uneventful."
        )
        self.assertNotIn("narrow band", out.lower())
        self.assertNotIn("wider mix", out.lower())

    def test_an_operational_conclusion_is_removed(self):
        out = self._paragraph(
            "The pipeline closed the day with an empty queue and no items "
            "awaiting review. The rest of the window was uneventful."
        )
        self.assertNotIn("closed the day", out.lower())

    def test_a_word_form_of_a_restated_figure_is_removed(self):
        out = self._paragraph(
            "The rules doing the filtering changed once over the past week. "
            "The rest of the window was uneventful."
        )
        self.assertNotIn("changed once", out.lower())

    def test_honest_prose_still_survives(self):
        text = ("Two senders accounted for the new rules; the rest of the "
                "window was uneventful.")
        self.assertEqual(self._paragraph(text), text)


if __name__ == "__main__":
    unittest.main()
