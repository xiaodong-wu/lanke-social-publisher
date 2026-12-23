"""Check consumer copy and selection safeguards without contacting a platform."""
import tempfile
import unittest
from pathlib import Path

from update_manifest import write_manifest
from validate_campaign import consumer_check, current_selection, hashtag_count


class ContentTests(unittest.TestCase):
    def test_consumer_message(self):
        consumer_check("CAYAMA C07 has three brightness settings. Ask us about the controls.", "C07")

    def test_reject_mixed_and_unsupported_content(self):
        for addition in ["Contact us for wholesale pricing.", "FDA cleared", "#HairGrowth",
                         "Visit cayamahair.com", "Available for private label", "Try C09 too."]:
            with self.subTest(addition=addition), self.assertRaises(ValueError):
                consumer_check("CAYAMA C07 " + addition, "C07")
        with self.assertRaises(ValueError):
            hashtag_count("#CayamaHair #cayamahair")

    def test_previous_selection_cannot_be_published(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "selection.json"
            url = "https://www.cayamahair.com/products/c07-true-wireless-led-cap.html"
            selected = {"status": "selected", "canonical_url": url,
                        "manifest": str(path.parent / "current" / "manifest.json")}
            ledger = {"status": "selected", "mode": "live", "attempts": [selected]}
            write_manifest(path, ledger)
            manifest = {"mode": "live", "run_id": "current", "selection": {"attempt": 1},
                        "artifacts": {"selection_log": str(path)}}
            current_selection(manifest, url)
            selected["status"] = "rejected"
            write_manifest(path, ledger)
            with self.assertRaises(ValueError):
                current_selection(manifest, url)


if __name__ == "__main__":
    unittest.main()
