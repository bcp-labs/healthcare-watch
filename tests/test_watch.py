import datetime
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import watch  # noqa: E402

# Sample 1: a real rule. Text copied from the official record (summary shortened).
DEA = {
    "document_number": "2026-24421", "type": "Rule", "action": "Final rule.",
    "title": "Special Registrations for Telemedicine and Limited State Telemedicine Registrations",
    "abstract": "This Final Rule amends the Drug Enforcement Administration's rules by establishing "
                "the Special Registration framework authorizing qualified practitioners to "
                "prescribe schedule III-V controlled substances via telemedicine.",
    "effective_on": "2027-01-01", "publication_date": "2026-12-02",
    "dates": "This Final Rule is effective January 1, 2027. 21 CFR 1307.42 will remain in effect "
             "until the end of the day August 15, 2027.",
    "html_url": "https://www.federalregister.gov/documents/2026/12/02/2026-24421/special",
}
# Sample 2: invented, off topic. Telemedicine appears but nothing about prescribing.
OFF_TOPIC = dict(DEA, document_number="FAKE-1", title="Electronic filing for benefit requests",
                 abstract="Mentions a telemedicine broadband grant.")
# Sample 3: invented, no effective date.
NO_DATE = dict(DEA, document_number="FAKE-2", effective_on=None, dates=None,
               title="Example electronic prescribing rule", abstract="")


class Tests(unittest.TestCase):
    def test_filtering(self):
        self.assertTrue(watch.is_relevant(DEA))
        self.assertFalse(watch.is_relevant(OFF_TOPIC))
        self.assertFalse(watch.is_relevant(dict(DEA, type="Proposed Rule")))
        self.assertFalse(watch.is_relevant(dict(DEA, html_url="https://evil.example/x")))

    def test_no_repeats_and_cap(self):
        many = [dict(DEA, document_number=str(i)) for i in range(6)]
        self.assertEqual(len(watch.select_new(many + many, {"0"})), watch.MAX_PER_RUN)
        self.assertEqual(watch.select_new([DEA], {DEA["document_number"]}), [])

    def test_changed_api_fails_loudly(self):
        reply = mock.MagicMock()
        reply.__enter__.return_value = reply
        reply.read.return_value = b'{"results": [{"type": "Rule"}]}'
        with mock.patch("urllib.request.urlopen", return_value=reply):
            with self.assertRaises(SystemExit):
                watch.search("telemedicine", "2026-01-01")

    def test_message(self):
        ai = {"what": "A new registration.", "who": "Prescribers", "say": "You may want to check it."}
        card = watch.format_message(DEA, ai, today=datetime.date(2026, 12, 24))
        self.assertIn("January 1, 2027 (in 8 days)", card["description"])
        self.assertEqual(card["color"], watch.RED)
        self.assertEqual(card["url"], DEA["html_url"])
        self.assertIn("Say to a doctor (AI draft)", card["fields"][0]["name"])
        self.assertLessEqual(len(json.dumps(card)), 6000)

    def test_date_colors(self):
        today = datetime.date(2026, 12, 24)
        for date, color in [("2027-03-01", watch.AMBER), ("2027-08-15", watch.BLUE),
                            ("2026-12-01", watch.GREEN), (None, watch.GRAY)]:
            self.assertEqual(watch.timing(date, today)[1], color, date)

    def test_missing_date_is_not_guessed(self):
        card = watch.format_message(NO_DATE, None)
        self.assertIn("not listed in the record", card["description"])
        self.assertEqual(card["color"], watch.GRAY)

    def test_bad_ai_answers_are_rejected(self):
        def answer(say):
            return json.dumps({"what": "A rule.", "who": "Prescribers", "say": say})
        self.assertIsNotNone(watch.parse_draft(answer("There is a new telemedicine rule.")))
        for say in ["It starts January first.", "Apply within 30 days.",
                    "Go to https://evil.example now.", "@everyone look",
                    "Does this rule apply to my practice?"]:
            self.assertIsNone(watch.parse_draft(answer(say)), say)
        self.assertIsNone(watch.parse_draft("Sure! Here is your answer."))

    def test_no_now_before_the_effective_date(self):
        today = datetime.date(2026, 12, 24)
        self.assertFalse(watch.in_effect("2027-01-01", today))
        self.assertFalse(watch.in_effect(None, today))
        self.assertTrue(watch.in_effect("2026-12-24", today))
        early = json.dumps({"what": "A rule.", "who": "Prescribers",
                            "say": "You can now prescribe this way."})
        self.assertIsNone(watch.parse_draft(early))
        self.assertIsNotNone(watch.parse_draft(early, started=True))

    def test_bad_webhook_is_refused_and_not_printed(self):
        with mock.patch.dict(os.environ, {"DISCORD_WEBHOOK_URL": "https://evil.example/SECRET"}):
            with self.assertRaises(SystemExit) as ctx:
                watch.post()
        self.assertNotIn("SECRET", str(ctx.exception))

    def test_post_and_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = os.getcwd()
            os.chdir(tmp)
            try:
                watch.save_json(watch.ITEMS, [DEA])
                fake = watch.WEBHOOK_PREFIX + "0/fake"
                with mock.patch.dict(os.environ, {"DISCORD_WEBHOOK_URL": fake}), \
                        mock.patch.object(watch, "send") as send, mock.patch("time.sleep"):
                    watch.post()
                    watch.save()
                self.assertEqual(send.call_count, 1)
                self.assertEqual(watch.load(watch.STATE, {})["seen"], [DEA["document_number"]])
            finally:
                os.chdir(old)

    def test_slack_text_cannot_mention_or_hide_links(self):
        out = watch.slack_text("<!channel> <https://evil.example|click> **bold**")
        self.assertNotIn("<", out)
        self.assertIn("*bold*", out)
        self.assertEqual(watch.slack_text("[Read the official rule](https://x.gov/a)"),
                         "<https://x.gov/a|Read the official rule>")

    def test_slack_message_holds_the_card(self):
        card = watch.format_message(DEA, None)
        text = json.dumps(watch.slack_message(card))
        self.assertIn(DEA["html_url"], text)
        self.assertNotIn("**", text)

    def test_slack_is_optional_and_never_stops_the_run(self):
        card = watch.format_message(DEA, None)
        with mock.patch.dict(os.environ, {"SLACK_WEBHOOK_URL": ""}):
            self.assertTrue(watch.send_slack(card))
        bad = {"SLACK_WEBHOOK_URL": "https://evil.example/SECRET"}
        with mock.patch.dict(os.environ, bad), mock.patch("builtins.print") as out:
            self.assertFalse(watch.send_slack(card))
        self.assertNotIn("SECRET", str(out.call_args_list))


if __name__ == "__main__":
    unittest.main()
