"""Offline tests for publication markers, verification and local reporting."""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from update_manifest import IDENTITIES, load_manifest, update_manifest, validate_post_url, write_manifest

FB, LI = "facebook", "linkedin"
POSTS = {
    FB: "https://www.facebook.com/cayamahair/posts/pfbidTest123",
    LI: "https://www.linkedin.com/feed/update/urn:li:activity:1234567890123456789/",
}


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "manifest.json"
        self.data = {
            "skill": "lanke-social-publisher", "mode": "live", "status": "prepared",
            "channels": {c: {"status": "pending", "identity_id": i} for c, i in IDENTITIES.items()},
            "history": [], "reporting": {},
        }
        write_manifest(self.path, self.data)

    def start(self, channel=FB):
        with patch("validate_campaign.validate_campaign") as review:
            result = update_manifest(self.path, channel, "pending", submission_started=True)
            review.assert_called_once()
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

    def test_two_verified_posts_and_stable_reporting_row(self):
        from validate_completion import expected_row, validate_completion

        self.start()
        first = self.verify()
        self.assertEqual(first["status"], "partial")
        with self.assertRaises(ValueError):
            expected_row(first)
        self.start(LI)
        both = self.verify(LI)
        self.assertEqual(both["status"], "published")
        self.assertEqual(validate_completion(both)["status"], "complete")
        when = datetime.fromisoformat(both["channels"][LI]["verified_at"])
        local_time = when.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")
        self.assertEqual(expected_row(load_manifest(self.path)),
                         ["cayamahair.com", local_time, "不适用（仅社媒）", POSTS[FB], POSTS[LI]])
        write_manifest(self.path.with_name("facebook.json"), {})
        with self.assertRaises(ValueError):
            validate_completion(both)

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
