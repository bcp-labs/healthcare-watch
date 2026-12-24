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


# Lines taken from a public CMS article (MM14694). The code example is invented.
ARTICLE_TEXT = """mlnmatters MM14694
Effective Date: January 1, 2027 Implementation Date: January 4, 2027
Affected Providers
\u2022 Rural health clinics (RHCs)
\u2022 Physicians
Action Needed
Make sure your billing staff knows about these payment rates for CY 2027:
\u2022 All-inclusive rate (AIR) payment limit
Page 1 of 3
Key Updates
For CY 2027:
\u2022 Payment limit per visit for independent and provider-based RHCs in hospitals with 50 or more beds
is $178.00
\u2022 Specified provider-based RHC payment limit is the greater of the:
o CY 2026 payment limit per visit increased by a Medicare Economic Index (MEI) of 2.6%
o RHC payment limit per visit of $178.00
Background
\u2022 Not a key figure: $1.00
"""


class Article(unittest.TestCase):
    def test_dates_and_figures_are_copied_whole(self):
        found = cms.cms_article.facts(ARTICLE_TEXT)
        self.assertEqual(found["effective_on"], "2027-01-01")
        self.assertEqual(found["affected"], "Rural health clinics (RHCs); Physicians")
        self.assertEqual(len(found["figures"]), 2)
        self.assertIn("50 or more beds is $178.00", found["figures"][0])
        self.assertIn("greater of the: CY 2026", found["figures"][1])

    def test_headings_and_sub_bullets_read_cleanly(self):
        block = ("\u2022 Part A coinsurance: \no $444.00 a day\n"
                 "2027 Part B \u2013 Supplementary Medical Insurance")
        self.assertEqual(cms.cms_article.bullets(block), ["Part A coinsurance: $444.00 a day"])

    def test_exceptions_and_codes_are_held_back(self):
        text = ARTICLE_TEXT.replace("January 1, 2027", "January 1, 2027*").replace(
            "For CY 2027:", "For CY 2027:\n\u2022 G9999 made-up service pays $5.00")
        found = cms.cms_article.facts(text)
        self.assertIsNone(found["effective_on"])
        self.assertEqual(found["dates"][0], "Effective Date: January 1, 2027*")
        self.assertEqual(found["figures"], [])

    def test_only_cms_articles_are_followed(self):
        good = "/files/document/mm14694-rural-health-clinic-update.pdf"
        self.assertEqual(cms.cms_article.link([good], cms.CMS), cms.CMS + good)
        self.assertIsNone(cms.cms_article.link(
            ["https://example.com/files/document/mm14694-x.pdf", "/files/document/other.pdf"],
            cms.CMS))


if __name__ == "__main__":
    unittest.main()
