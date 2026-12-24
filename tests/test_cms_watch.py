import datetime
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import cms_watch as cms  # noqa: E402
import watch  # noqa: E402

TODAY = datetime.date(2026, 12, 24)
URL = cms.LISTING + "/mln-connects-newsletter-december-17-2026"
# Layout matches the live page. Item text is shortened from real CMS newsletters,
# except the code item and the funding item, which are invented.
PAGE = """<nav><h3>Menu</h3></nav>
<div class="x field--name-body"><ul><li><a href="#_Toc1">Jump link</a></li></ul>
<h2><span>News</span></h2>
<h3><span>Participating in Medicare for CY 2027</span></h3>
<p>As you plan for 2027, we wish to remind you of the importance of being a participating provider.</p>
<h3>Qualified Medicare Beneficiaries &amp; Loss of Medicaid Enrollment</h3>
<p>Before billing or assessing cost sharing, providers should verify:</p>
<ul><li>Current Medicaid eligibility status</li><li>Current QMB eligibility status</li></ul>
<h3>Iowa: $209M to Expand Advanced Medical Care</h3><p>Funding.</p>
<h3>Example Code Item</h3>
<p>Use G9999 for this made-up service. Starting January 1, 2027, the made-up rule applies.</p>
<hr><h2>Events</h2><h3>Quarterly Stakeholder Meeting</h3><p>Join us.</p>
<div><p>Footer block</p></div></div><h3>Outside the body</h3>"""


def items():
    return cms.newsletter_items(URL, datetime.date(2026, 12, 17), PAGE)


class Tests(unittest.TestCase):
    def test_parsing_and_skips(self):
        self.assertEqual([i["title"] for i in items()], [
            "Participating in Medicare for CY 2027",
            "Qualified Medicare Beneficiaries & Loss of Medicaid Enrollment",
            "Example Code Item"])
        self.assertIn("Current QMB eligibility status", items()[1]["text"])

    def test_codes_never_leave(self):
        card = cms.make_card(items()[2], False, TODAY)
        self.assertNotIn("G9999", json.dumps(card))
        self.assertEqual(card["dated"], ["Starting January 1, 2027, the made-up rule applies."])

    def test_no_guessed_dates(self):
        card = cms.format_card(cms.make_card(items()[1], False, TODAY), TODAY)
        self.assertIn("No effective date listed", card["description"])
        self.assertEqual(card["color"], watch.GRAY)

    def test_issue_links(self):
        html = ('<a href="/training-education/medicare-learning-network/newsletter/'
                'mln-connects-newsletter-december-17-2026">a</a><a href="/training-education/'
                'medicare-learning-network/newsletter/mln-connects-newsletter-october-1-2026">b</a>')
        self.assertEqual([u for u, _ in cms.issue_urls(html, TODAY)], [URL])

    def test_changed_layout_fails_loudly(self):
        with self.assertRaises(SystemExit):
            cms.issue_urls("<a href='/elsewhere'>x</a>", TODAY)
        with self.assertRaises(SystemExit):
            cms.newsletter_items(URL, TODAY, "<div>new design</div>")

    def test_refuses_other_hosts(self):
        with self.assertRaises(SystemExit):
            cms.get("https://www.cms.gov.evil.example/x")

    def test_triage_only_returns_known_ids(self):
        found = items()
        reply = json.dumps([found[1]["id"], "made-up", found[1]["id"]])
        with mock.patch.object(cms, "run_claude", return_value=reply):
            self.assertEqual(cms.triage(found, []), [found[1]["id"]])
        with mock.patch.object(cms, "run_claude", return_value=None):
            with self.assertRaises(SystemExit):
                cms.triage(found, [])

    def test_cap_post_and_save(self):
        many = [dict(items()[0], id=str(n), title=f"Item {n}") for n in range(5)]
        with tempfile.TemporaryDirectory() as tmp:
            old = os.getcwd()
            os.chdir(tmp)
            try:
                watch.save_json(cms.ITEMS, [{"id": i["id"]} for i in many])
                fake = watch.WEBHOOK_PREFIX + "0/fake"
                with mock.patch.object(cms, "collect", return_value=many), \
                        mock.patch.dict(os.environ, {"AI_DRAFTS": "off", "DISCORD_WEBHOOK_URL": fake}), \
                        mock.patch.object(watch, "send") as send, mock.patch("time.sleep"):
                    cms.draft()
                    cms.post()
                    cms.save()
                self.assertEqual(send.call_count, cms.MAX_PER_RUN)
                self.assertEqual(watch.load(cms.STATE, {})["seen"], ["0", "1", "2"])
                self.assertLessEqual(len(json.dumps(send.call_args[0][1])), 6000)
            finally:
                os.chdir(old)


class Backlog(unittest.TestCase):
    def test_waiting_items_stay_in_reach(self):
        later = datetime.date(2026, 12, 28)
        old = datetime.date(2026, 12, 10)
        with mock.patch.object(watch, "load", return_value={}):
            self.assertFalse(cms.recent(old, later))
        with mock.patch.object(watch, "load", return_value={"waiting_since": "2026-12-10"}):
            self.assertTrue(cms.recent(old, later))
            self.assertFalse(cms.recent(old, datetime.date(2027, 1, 20)))  # capped


if __name__ == "__main__":
    unittest.main()
