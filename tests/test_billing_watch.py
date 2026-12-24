import datetime
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import billing_watch as billing  # noqa: E402
import cms_watch as cms  # noqa: E402
import watch  # noqa: E402

TODAY = datetime.date(2026, 12, 24)

# Field labels match the live feed. Text is shortened.
FEED = b"""<?xml version="1.0"?><rss><channel>
<item><title>R14071OTN</title><pubDate>2026-12-07T13:35:10-0500</pubDate>
<description>CR #: 14517
Implementation Date: 2027-01-04
MM Article #: NA
Related CR Release Date: NA
Reduction of Payment for Separately Identifiable Services
Transmittal #: R14071OTN</description></item>
<item><title>R14066CP</title><pubDate>Thu, 03 Dec 2026 11:13:02 -0500</pubDate>
<description>&lt;p&gt;CR #: 14694&lt;/p&gt; MM Article #: MLN Matters Article MM14694
Related CR Release Date: NA
Rural Health Clinic rates
Transmittal #: R14066CP</description></item></channel></rss>"""

# Invented wording in the layout of a real transmittal.
PDF_TEXT = """CMS Manual System
SUBJECT: Made-up Payment Reduction for Visits
I. SUMMARY OF CHANGES: Contractors shall apply a made-up reduction. The lower service is paid
at 80 percent. Codes 99202-99205 are subject to a 20% cut. CMS had proposed a 50% cut before.
EFFECTIVE DATE: January 1, 2027
*Unless otherwise specified, the effective date is the date of service.
IMPLEMENTATION DATE: January 4, 2027
"""

NOTICE_PAGE = """<h1>Notices</h1><h2><strong>December 15, 2026</strong></h2>
<p><strong>Extension of Web Form Availability</strong></p>
<p>The forms stay available until 9 P.M. ET on February 16, 2027.</p>
<h2><strong>November 4, 2026</strong></h2><h2>Older Notice</h2><p>Text.</p>"""

REPORT_PAGE = """<h1>Medicare Improperly Paid for a Made-up Service</h1>
<p>Issued on 12/21/2026 | Posted on 12/22/2026</p>
<h2>Why OIG Did This Audit</h2><p>From January 1, 2022, through December 31, 2023 (audit period).</p>
<h2>What OIG Found</h2><ul><li>Medicare paid $1.00 improperly.</li></ul>
<h2>What OIG Recommends</h2><p>Not a finding: $2.00.</p>"""


def sample(n=0, **extra):
    base = {"effective_on": "2027-01-01", "summary": "A made-up change.", "also": [f"R{n}CP"]}
    base.update(extra)
    return billing.item(f"cr:{n}", billing.TRANSMITTAL, f"Item {n}", billing.PDF.format(number="r1cp"),
                        "2026-12-10", **base)


class Parsing(unittest.TestCase):
    def test_feed(self):
        first, second = billing.feed_entries(FEED)
        self.assertEqual((first["cr"], first["mm"]), ("14517", None))
        self.assertEqual(first["subject"], "Reduction of Payment for Separately Identifiable Services")
        self.assertEqual((second["mm"], second["published"]), ("14694", datetime.date(2026, 12, 3)))

    def test_feed_refuses_entities(self):
        with self.assertRaises(ValueError):
            billing.feed_entries(b"<!DOCTYPE x><rss/>")

    def test_transmittal_dates_and_figures(self):
        found = billing.pdf_facts(PDF_TEXT)
        self.assertEqual(found["effective_on"], "2027-01-01")
        self.assertEqual(found["dated"], ["EFFECTIVE DATE: January 1, 2027",
                                          "IMPLEMENTATION DATE: January 4, 2027",
                                          "*" + billing.FOOTNOTE])
        self.assertEqual(found["figures"], ["The lower service is paid at 80 percent."])
        self.assertNotIn("99202", json.dumps(found))
        self.assertNotIn("proposed", json.dumps(found))

    def test_no_countdown_for_a_date_with_conditions(self):
        text = PDF_TEXT.replace("January 1, 2027\n", "January 1, 2027 - for claims received after\n")
        found = billing.pdf_facts(text)
        self.assertIsNone(found["effective_on"])
        self.assertIn("for claims received after", found["dated"][0])

    def test_code_lists_never_reach_the_ai(self):
        entry = dict(billing.feed_entries(FEED)[0], subject="Remittance Advice Remark Code Update")
        found = billing.transmittal_item(entry, billing.pdf_facts(PDF_TEXT))
        self.assertTrue(found["no_ai"])
        self.assertEqual((found["summary"], found["figures"]), ("", []))
        with mock.patch.object(cms, "run_claude") as claude:
            billing.add_draft(found, TODAY)
        claude.assert_not_called()

    def test_notices(self):
        newest = billing.notice_items(NOTICE_PAGE)[0]
        self.assertEqual(newest["title"], "Extension of Web Form Availability")
        self.assertIsNone(newest["effective_on"])
        self.assertIn("February 16, 2027", newest["dated"][0])

    def test_audit_report(self):
        found = billing.report_item(billing.REPORTS + "2026/x/", REPORT_PAGE)
        self.assertEqual(found["dated"][0], "Issued on 12/21/2026")
        self.assertIn("audit period", found["dated"][1])
        self.assertEqual(found["figures"], ["Medicare paid $1.00 improperly."])
        card = billing.format_card(dict(found, ai=None), TODAY)
        self.assertIn("not a new rule", card["description"])

    def test_refuses_other_hosts(self):
        with self.assertRaises(SystemExit):
            billing.get("https://x12.org/codes")

    def test_broken_page_fails_loudly(self):
        for read in (billing.notice_items, billing.report_links):
            with self.assertRaises(ValueError):
                read("<p>new design</p>")


class RealTextProblems(unittest.TestCase):
    def test_list_fragments_are_not_quoted(self):
        text = ("Codes will be reduced in the following ways: Example 1: E/M: 100%. "
                "Each surgical code: reduced 50%. The IOP payment rate is $539.62. 2.")
        self.assertEqual(billing.figures_from(text, payments_only=True)[0],
                         ["The IOP payment rate is $539.62."])

    def test_time_of_day_does_not_split_a_sentence(self):
        text = "Forms stay open until 9 P.M. ET on February 16, 2027."
        self.assertEqual(billing.split_sentences(text), [text])

    def test_long_date_conditions_are_kept(self):
        text = ("EFFECTIVE DATE: November 13, 2026\n*Unless otherwise specified, the effective "
                "date is the date of service.\nIMPLEMENTATION DATE: November 14, 2026 - For all "
                "other requirements; no later than 10 days\nfrom receipt of the files.\n \nMore.")
        dated = billing.pdf_facts(text)["dated"]
        self.assertTrue(dated[1].endswith("10 days from receipt of the files."))
        self.assertIn(billing.FOOTNOTE, dated[2])


class FeedRollOff(unittest.TestCase):
    def test_waiting_transmittal_is_still_read_after_leaving_the_feed(self):
        old = billing.transmittal_item(billing.feed_entries(FEED)[0], None)
        old.update(published="2026-10-01")
        waiting = [billing.pointer(dict(old, also=["R1CP"]))]
        with mock.patch.object(billing, "newsletter_articles", return_value=set()), \
                mock.patch.object(billing, "get", return_value=FEED), \
                mock.patch.object(billing, "read_pdf", return_value=None):
            found = billing.transmittals(TODAY, {"R14071OTN", "R14066CP"}, waiting)
        self.assertEqual([f["also"] for f in found], [["R1CP"]])
        self.assertEqual(found[0]["dated"], ["Implementation Date: 2027-01-04"])


class Queue(unittest.TestCase):
    def run_day(self, items, ai="off"):
        watch.save_json(billing.ITEMS, items)
        env = {"AI_DRAFTS": ai, "DISCORD_WEBHOOK_URL": watch.WEBHOOK_PREFIX + "0/fake"}
        with mock.patch.dict(os.environ, env), mock.patch.object(watch, "send") as send, \
                mock.patch("time.sleep"):
            billing.draft()
            billing.post()
            billing.save()
        return send, watch.load(billing.STATE, {})

    def setUp(self):
        self.old = os.getcwd()
        self.tmp = tempfile.TemporaryDirectory()
        os.chdir(self.tmp.name)

    def tearDown(self):
        os.chdir(self.old)
        self.tmp.cleanup()

    def test_extra_items_wait_and_never_age_out(self):
        many = [sample(n) for n in range(5)]
        send, state = self.run_day(many)
        self.assertEqual(send.call_count, billing.MAX_PER_RUN)
        self.assertEqual([w["id"] for w in state["waiting"]], ["cr:3", "cr:4"])
        self.assertNotIn("summary", state["waiting"][0])
        send, state = self.run_day(many[3:])
        self.assertEqual(send.call_count, 2)
        self.assertEqual(state["waiting"], [])
        self.assertIn("R4CP", state["seen"])

    def test_one_slot_is_kept_for_undated_items(self):
        many = [sample(n) for n in range(4)] + [sample(9, effective_on=None)]
        picked = billing.todays_cards(many, TODAY)
        self.assertEqual([c["id"] for c in picked], ["cr:0", "cr:1", "cr:9"])

    def test_failed_post_stays_in_line(self):
        watch.save_json(billing.ITEMS, [sample(1)])
        with mock.patch.dict(os.environ, {"AI_DRAFTS": "off"}):
            billing.draft()
        billing.save()  # nothing was posted
        state = watch.load(billing.STATE, {})
        self.assertEqual([w["id"] for w in state["waiting"]], ["cr:1"])
        self.assertEqual(state["seen"], [])

    def test_cms_watch_skips_what_billing_sent(self):
        item = {"article": cms.CMS + "/files/document/mm14694-rates.pdf"}
        self.assertTrue(cms.sent_by_billing(item, {"14694"}))
        self.assertFalse(cms.sent_by_billing(item, {"14517"}))
        self.assertFalse(cms.sent_by_billing({"article": None}, {"14694"}))


class PlainCards(unittest.TestCase):
    ANSWER = {"headline": "Same-day visit may be paid less", "plain": "Once this starts, one service pays less.",
              "example": "Say a patient has two services. One could be paid less.", "who": "Office clinicians",
              "say": "Your modifier visits on zero-day global days will be ranked."}

    def card(self, **extra):
        base = sample(1, summary="Modifier 25 on a 0-day global procedure.")
        base["ai"] = billing.parse_billing_draft(json.dumps(self.ANSWER), False)
        base.update(extra)
        return billing.format_card(base, TODAY)

    def test_plain_layout(self):
        card = self.card()
        names = " ".join(f["name"] for f in card["fields"])
        self.assertEqual(card["title"], self.ANSWER["headline"])
        for part in ("plain English", "Example (made up", "Say to a clinician", "Words to know"):
            self.assertIn(part, names)
        self.assertIn("Official title: Item 1", card["fields"][-1]["value"])
        self.assertNotIn("Do this", names)

    def test_bad_extras_are_dropped_and_core_is_kept(self):
        answer = dict(self.ANSWER, headline="Cut by 50%", example="It is now paid less.")
        out = billing.parse_billing_draft(json.dumps(answer), False)
        self.assertEqual((out["headline"], out["example"]), ("", ""))
        self.assertIn("pays less", out["what"])
        self.assertIsNone(billing.parse_billing_draft("no json", False))

    def test_do_this_quotes_provider_steps_only(self):
        text = ("Physicians must postmark changes before December 31. "
                "Contractors shall notify providers no later than November 1. "
                "Payment changes next year.")
        self.assertEqual(billing.actions_from(text),
                         ["Physicians must postmark changes before December 31."])

    def test_contractor_timeline_is_shortened_and_flagged(self):
        line = "IMPLEMENTATION DATE: November 14, 2026 - no later than 10 days for BRs related to files"
        self.assertEqual(billing.date_quote(line), "IMPLEMENTATION DATE: November 14, 2026 "
                         "(first date listed; more contractor timelines in the source)")
        plain = "IMPLEMENTATION DATE: January 4, 2027"
        self.assertEqual(billing.date_quote(plain), plain)

    def test_glossary_ignores_text_not_on_the_card(self):
        card = self.card(summary="Contractors and MACs shall test the file.")
        words = [f["value"] for f in card["fields"] if "Words to know" in f["name"]][0]
        self.assertNotIn("MAC", words)

    def test_unstated_who_is_hidden(self):
        base = sample(1)
        base["ai"] = billing.parse_billing_draft(
            json.dumps(dict(self.ANSWER, who="Not stated in the source")), False)
        names = " ".join(f["name"] for f in billing.format_card(base, TODAY)["fields"])
        self.assertNotIn("Who it affects", names)

    def test_thin_policy_reads_the_background(self):
        text = ("SUBJECT: Made-up Enrollment Change\nI. SUMMARY OF CHANGES: Updates a chapter.\n"
                "EFFECTIVE DATE: January 4, 2027\nII. GENERAL INFORMATION\n"
                "A. Background: Providers can lose enrollment back to an earlier day.\n"
                "B. Policy: Made-up final rule.\nIII. BUSINESS REQUIREMENTS TABLE")
        facts = billing.pdf_facts(text)
        self.assertIn("lose enrollment", facts["detail"])
        self.assertNotIn("lose enrollment", facts["summary"])

    def test_request_numbers_are_not_billing_codes(self):
        self.assertTrue(billing.quotable("This update goes with Change Request (CR) 14464."))
        self.assertTrue(billing.quotable("Edits follow CR 14464."))
        self.assertFalse(billing.quotable("CR 14464 adds code 99213."))
        self.assertFalse(billing.quotable("Code A9598 is added."))
        # Through the whole reader, with wording shaped like the real document.
        text = ("SUMMARY OF CHANGES: The purpose is to update a manual to match the updates in CR\n"
                "14464, October 2026. Code 99213 is added.\nEFFECTIVE DATE: January 11, 2027\n")
        self.assertEqual(billing.pdf_facts(text)["summary"],
                         "The purpose is to update a manual to match the updates in CR 14464, October 2026.")

    def test_rule_name_is_hidden_from_the_ai(self):
        base = sample(1, summary="Changes from the CY 2027 HH PPS final rule.")
        base["title"] = ("Enrollment Changes - Calendar Year (CY) 2027 Home Health Prospective "
                         "Payment System (HH PPS) Final Rule")
        with mock.patch.object(cms, "run_claude", return_value=None) as run:
            billing.add_draft(base, TODAY)
        prompt = run.call_args[0][0].split("<<<DATA")[1]
        self.assertNotIn("Home Health", prompt)
        self.assertNotIn("HH PPS", prompt)
        self.assertIn("a recent final rule", prompt)
        # Ordinary sentences that mention a year and a rule are left alone.
        kept = "For CY 2027 the amounts were set in the final rule."
        self.assertEqual(billing.RULE_NAME.sub("x", kept), kept)

    def test_no_concrete_change_becomes_a_heads_up(self):
        base = sample(1)
        base["ai"] = billing.parse_billing_draft(
            json.dumps({"concrete": False, "headline": "Coding update for coverage decisions"}), False)
        card = billing.format_card(base, TODAY)
        names = " ".join(f["name"] for f in card["fields"])
        self.assertIn("Heads-up", names)
        for part in ("Example", "Say to a clinician", "plain English"):
            self.assertNotIn(part, names)
        self.assertEqual(card["title"], "Coding update for coverage decisions")
        self.assertIn("may apply to earlier dates", card["description"])
        self.assertNotIn("in 8 days", card["description"])

    def test_empty_summary_becomes_a_heads_up(self):
        card = billing.format_card(sample(1, summary=""), TODAY)
        self.assertIn("Heads-up", card["fields"][0]["name"])

    def test_penalties_are_never_stated_as_certain(self):
        bad = dict(self.ANSWER, example="A clinic will lose its enrollment.",
                   say="Once this takes effect, you will be subject to retroactive revocations.")
        good = dict(self.ANSWER, example="Say Medicare revokes a clinic. It could owe money back.",
                    say="Once this takes effect, Medicare can revoke enrollment retroactively.")
        out = billing.parse_billing_draft(json.dumps(bad), False)
        self.assertEqual((out["say"], out["example"]), ("", ""))
        self.assertEqual(billing.parse_billing_draft(json.dumps(good), False)["say"], good["say"])
        # A failed line gets one more try, and is left off if it fails again.
        base = sample(1)
        with mock.patch.object(cms, "run_claude", side_effect=[json.dumps(bad), json.dumps(good)]):
            billing.add_draft(base, TODAY)
        self.assertEqual(base["ai"]["say"], good["say"])
        base = sample(1)
        with mock.patch.object(cms, "run_claude", return_value=json.dumps(bad)):
            billing.add_draft(base, TODAY)
        names = " ".join(f["name"] for f in billing.format_card(base, TODAY)["fields"])
        self.assertIn("plain English", names)
        self.assertNotIn("Say to a clinician", names)

    def test_no_policy_change_is_quoted(self):
        line = "This CR does not involve any changes to policy."
        text = ("SUMMARY OF CHANGES: Updates a chapter.\nEFFECTIVE DATE: January 4, 2027\n"
                f"A. Background: Made-up.\nB. Policy: {line} \nIII. BUSINESS REQUIREMENTS TABLE")
        self.assertEqual(billing.pdf_facts(text)["no_policy"], line)
        base = sample(1, no_policy=line)
        base["ai"] = {"heads_up": True, "headline": ""}
        card = billing.format_card(base, TODAY)
        self.assertIn(f'CMS says: "{line}"', card["fields"][0]["value"])
        self.assertIn("CR (change request)", card["fields"][1]["value"])
        self.assertEqual(billing.pdf_facts(text.replace(line, "Coverage changes."))["no_policy"], "")

    def test_future_duties_are_not_stated_as_current(self):
        for bad in ("You must have an IDR Gateway account to take part, because after the cutoff "
                    "only one form stays available.", "You need an account to take part."):
            self.assertTrue(billing.too_soon(bad), bad)
            out = billing.parse_billing_draft(json.dumps(dict(self.ANSWER, say=bad)), False)
            self.assertEqual(out["say"], "")
        for good in ("After the cutoff, you must have a Gateway account.",
                     "You can use the old forms until the cutoff, and after it you will need an account.",
                     "You must postmark changes by the deadline."):
            self.assertFalse(billing.too_soon(good), good)
        plain = dict(self.ANSWER, plain="You must have an account.")
        self.assertIsNone(billing.parse_billing_draft(json.dumps(plain), False))
        self.assertTrue(billing.parse_billing_draft(json.dumps(plain), False, audit=True))

    def test_unfinished_example_is_dropped(self):
        answer = dict(self.ANSWER, example="Say Medicare revokes a clinic and sets it to an earlier day.")
        self.assertEqual(billing.parse_billing_draft(json.dumps(answer), False)["example"], "")

    def test_step_that_says_this_date_brings_the_date(self):
        date = "After 9 P.M. ET on February 16, 2027, the process moves."
        step = "Beginning on this date, parties must have an account."
        self.assertEqual(billing.actions_from(f"{date} {step}"), [f"{date} {step}"])
        self.assertEqual(billing.actions_from(step), [])
        # A dropped sentence in between means the date may belong to something else.
        self.assertEqual(billing.actions_from(f"{date} Code 99213 starts May 1, 2027. {step}"), [])
        base = sample(1, effective_on=None, dated=[date], todo=[f"{date} {step}"])
        names = " ".join(f["name"] for f in billing.format_card(base, TODAY)["fields"])
        self.assertNotIn("Dates, quoted", names)

    def test_title_date_leads_when_there_is_no_effective_date(self):
        base = sample(1, effective_on=None)
        base["title"] = "Extension of Web Form Availability Through 9 P.M. ET on 2/16/2027"
        self.assertIn("Date in the official title: 9 P.M. ET on 2/16/2027",
                      billing.format_card(base, TODAY)["description"])
        base["title"] = "Change from 1/15/2027 to 2/16/2027"
        self.assertNotIn("official title", billing.format_card(base, TODAY)["description"])

    def test_manual_text_adds_a_caution(self):
        cover = ("II. CHANGES IN MANUAL INSTRUCTIONS: (N/A if manual is not updated)\nIII. FUNDING:\n"
                 "IV. ATTACHMENTS:\n%s\nAttachment - Business Requirements")
        self.assertTrue(billing.pdf_facts(cover % "Business Requirements\nManual Instruction")["manual_text"])
        self.assertFalse(billing.pdf_facts(cover % "Recurring Update Notification")["manual_text"])
        def names(**extra):
            return " ".join(f["name"] for f in self.card(**extra)["fields"])
        self.assertIn("Before you rely on this", names(manual_text=True))
        self.assertNotIn("Before you rely on this", names())

    def test_glossary_is_well_formed(self):
        for entry in watch.load(billing.GLOSSARY, []):
            billing.re.compile(entry["match"])
            self.assertTrue(entry["source"].startswith(billing.CMS + "/"))


if __name__ == "__main__":
    unittest.main()
