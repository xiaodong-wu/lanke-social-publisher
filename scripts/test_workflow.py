"""Offline tests for publication markers, verification and Sheets reporting."""
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from update_manifest import IDENTITIES, load_manifest, update_manifest, validate_post_url, write_manifest
from validate_completion import expected_row, validate_completion

FB, LI = "facebook", "linkedin"
POSTS = {
    FB: "https://www.facebook.com/cayamahair/posts/pfbidTest123",
    LI: "https://www.linkedin.com/feed/update/urn:li:activity:1234567890123456789/",
}


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "campaign-runs" / "sample" / "manifest.json"
        self.config = Path(tmp.name) / ".lanke-reporting.json"
        self.sheet = {"spreadsheet_id": "example-sheet", "sheet_name": "工作表1"}
        self.readback = self.path.with_name("sheet-readback.json")
        settings = patch.dict(os.environ, {"LANKE_SHEET_CONFIG": ""})
        settings.start()
        self.addCleanup(settings.stop)
        write_manifest(self.config, self.sheet)
        self.data = {
            "skill": "lanke-social-publisher", "mode": "live", "status": "prepared",
            "artifacts": {"product_json": str(self.path.with_name("product.json"))},
            "channels": {c: {"status": "pending", "identity_id": i} for c, i in IDENTITIES.items()},
            "history": [], "reporting": {},
        }
        write_manifest(self.path, self.data)

    def start(self, channel=FB):
        audit = {"status": "not_required", "basis": "Offline rule", "preview": "no_label"}
        validation = {"disclosure_review": {channel: audit}}
        with patch("validate_campaign.validate_campaign", return_value=validation) as review:
            result = update_manifest(self.path, channel, "pending", submission_started=True)
            review.assert_called_once()
            self.assertEqual(review.call_args.kwargs["submitting"], channel)
            self.assertEqual(result["history"][-1]["disclosure_review"], audit)
            return result

    def verify(self, channel=FB, *, publisher=None, **overrides):
        proof = self.path.with_name(channel + ".json")
        write_manifest(proof, {
            "author": "Cayama Hair", "identity_id": IDENTITIES[channel], "url": POSTS[channel],
            "observed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "disclosure": "No prompt in the test fixture",
            "copy_matched": True, "image_matched": True, **overrides,
        })
        return update_manifest(self.path, channel, "published", url=POSTS[channel],
                               identity_id=publisher or IDENTITIES[channel], evidence=proof)

    def both_posts(self):
        for channel in (FB, LI):
            self.start(channel)
            self.verify(channel)
        return load_manifest(self.path)

    def save_readback(self, **changes):
        proof = {**self.sheet, "row": 8, "sheet_id": 0, "matching_rows": 1,
                 "facebook_rows": [8], "linkedin_rows": [8],
                 "values": expected_row(load_manifest(self.path)), **changes}
        write_manifest(self.readback, proof)

    def report(self):
        return update_manifest(self.path, "google_sheet", "reported", evidence=self.readback)

    def test_two_verified_posts_and_stable_reporting_row(self):
        self.start()
        first = self.verify()
        self.assertEqual(first["status"], "partial")
        with self.assertRaises(ValueError):
            expected_row(first)
        self.start(LI)
        both = self.verify(LI)
        self.assertEqual(both["status"], "published")
        with self.assertRaises(ValueError):
            validate_completion(both)
        self.save_readback()
        complete = self.report()
        self.assertEqual(validate_completion(complete)["status"], "complete")
        when = datetime.fromisoformat(both["channels"][LI]["verified_at"])
        local_time = when.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")
        self.assertEqual(expected_row(load_manifest(self.path)),
                         ["cayamahair.com", local_time, "不适用（仅社媒）", POSTS[FB], POSTS[LI]])
        write_manifest(self.path.with_name("facebook.json"), {})
        with self.assertRaises(ValueError):
            validate_completion(complete)

    def test_reporting_repair_preserves_posts_and_history(self):
        both = self.both_posts()
        stopped = update_manifest(self.path, "google_sheet", "blocked", error="Uncertain append")
        self.assertEqual(stopped["channels"], both["channels"])
        with self.assertRaises(ValueError):
            validate_completion(stopped)
        self.save_readback()
        result = self.report()
        self.assertEqual(result["channels"], both["channels"])
        self.assertEqual(self.report(), result)
        self.assertEqual([e["status"] for e in result["history"][-2:]], ["blocked", "reported"])
        self.assertEqual(validate_completion(result)["google_sheet"]["row"], 8)
        with self.assertRaises(ValueError):
            update_manifest(self.path, "google_sheet", "blocked", error="Do not reset")
        self.save_readback(facebook_rows=[8, 9])
        with self.assertRaises(ValueError):
            validate_completion(result)

    def test_no_sheet_writes_before_verification(self):
        for mode in ("live", "dry-run"):
            write_manifest(self.path, {**self.data, "mode": mode})
            with self.assertRaises(ValueError):
                self.report()
            with self.assertRaises(ValueError):
                update_manifest(self.path, "google_sheet", "blocked", error="No posts")
        write_manifest(self.path, self.data)
        self.start()
        self.verify()
        with self.assertRaises(ValueError):
            self.report()

    def test_destination_must_be_configured(self):
        both = self.both_posts()
        self.save_readback(sheet_id=25)
        alternate = self.config.with_name("alternate.json")
        self.config.rename(alternate)
        with self.assertRaises(FileNotFoundError):
            self.report()
        self.assertEqual(load_manifest(self.path), both)
        with patch.dict(os.environ, {"LANKE_SHEET_CONFIG": str(alternate)}):
            reported = self.report()
            self.assertIn("#gid=25&range=A8:E8", validate_completion(reported)["google_sheet"]["url"])
        write_manifest(self.config, {**self.sheet, "spreadsheet_id": "different"})
        with self.assertRaises(ValueError):
            validate_completion(reported)

    def test_wrong_or_duplicate_readback_is_rejected(self):
        both = self.both_posts()
        values = expected_row(both)
        for changes in ({"spreadsheet_id": "wrong"}, {"sheet_name": "other"},
                        {"sheet_id": -1}, {"sheet_id": False}, {"row": 1}, {"row": "8"},
                        {"matching_rows": 2}, {"matching_rows": True}, {"facebook_rows": []},
                        {"linkedin_rows": [8, 10]}, {"facebook_rows": [9]}, {"linkedin_rows": [8.0]},
                        {"observed_at": "2001-01-01T09:00:00Z"}, {"values": values[:4]},
                        {"values": [values[0], "wrong time", *values[2:]]}):
            self.save_readback(**changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.report()
        self.assertEqual(load_manifest(self.path), both)

    def test_wrong_order_and_missing_submission_marker(self):
        with self.assertRaises(ValueError):
            self.start(LI)
        with self.assertRaises(ValueError):
            self.verify()
        self.assertEqual(load_manifest(self.path), self.data)

    def test_dry_run_and_wrong_identity(self):
        wrong_page = {**self.data["channels"][FB], "identity_id": "wrong-page"}
        for change in ({"mode": "dry-run"}, {"channels": {**self.data["channels"], FB: wrong_page}}):
            write_manifest(self.path, {**self.data, **change})
            with self.assertRaises(ValueError):
                self.start()
            with self.assertRaises(ValueError):
                self.verify()

    def test_uncertain_submit_can_only_be_reconciled_once(self):
        initial = self.start()
        update_manifest(self.path, FB, "blocked", error="Connection lost")
        with self.assertRaises(ValueError):
            self.start()
        result = self.verify()
        self.assertEqual(result["channels"][FB]["submission_started_at"],
                         initial["channels"][FB]["submission_started_at"])
        self.assertEqual([event["status"] for event in result["history"]],
                         ["pending", "blocked", "published"])
        with self.assertRaises(ValueError):
            self.start()
        with self.assertRaises(ValueError):
            self.verify()
        self.assertEqual(load_manifest(self.path), result)

    def test_preflight_failure_leaves_no_marker(self):
        with patch("validate_campaign.validate_campaign", side_effect=ValueError("Invalid copy")):
            with self.assertRaises(ValueError):
                update_manifest(self.path, FB, "pending", submission_started=True)
        self.assertEqual(load_manifest(self.path), self.data)

    def test_missing_and_mismatched_evidence(self):
        initial = self.start()
        with self.assertRaises(ValueError):
            update_manifest(self.path, FB, "published", url=POSTS[FB], identity_id=IDENTITIES[FB])
        for field, value in [("url", POSTS[LI]), ("publisher", "wrong-page"), ("identity_id", "wrong-page"),
                             ("author", ""), ("author", "Personal account"), ("observed_at", ""),
                             ("observed_at", "2026-01-01T12:00:00"), ("copy_matched", False),
                             ("image_matched", "true")]:
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                self.verify(**{field: value})
        self.assertEqual(load_manifest(self.path), initial)

    def test_evidence_must_be_current_and_record_disclosure(self):
        self.start()
        for change in ({"disclosure": ""}, {"observed_at": "2001-01-01T09:00:00Z"},
                       {"observed_at": "2099-01-01T09:00:00Z"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.verify(**change)

    def test_bad_post_links(self):
        for channel, url in [(FB, "https://www.facebook.com/cayamahair"),
                             (FB, POSTS[FB].replace("cayamahair", "wrong-page")),
                             (FB, POSTS[FB].replace("https:", "http:")),
                             (FB, POSTS[FB].replace(".com/", ".com.example.org/")),
                             (LI, "https://www.linkedin.com/company/144286659/admin/dashboard/"),
                             (LI, POSTS[LI] + "?actorCompanyId=wrong-company")]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_post_url(channel, url)


if __name__ == "__main__":
    unittest.main()
