"""Check consumer copy and selection safeguards without contacting a platform."""
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from update_manifest import write_manifest
from validate_campaign import (
    check_artwork, check_wearer_files, consumer_check, current_selection, digest, hashtag_count,
)


class ContentTests(unittest.TestCase):
    def test_consumer_message(self):
        consumer_check("CAYAMA C07 has three brightness settings. Ask us about the controls.", "C07")

    def test_artwork_requires_review(self):
        wearer = {"model": "C07", "file": "wearer.jpg", "sha256": "b" * 64,
                  "source": "Approved C07 asset", "verification": "Brand photo shoot record",
                  "region": "full", "real_adult": True, "worn_correctly": True,
                  "visible_in_export": True, "authorized": True}
        record = {"asset_type": "wearer_photo", "wearer": wearer,
                  "disclosure_review": {"required": False, "basis": "Checked both platforms"},
                  "alt_text": "A man reading in a C07 cap."}
        check_artwork(record, "C07")
        for change in ({"asset_type": "illustration"}, {"asset_type": "cartoon"},
                       {"asset_type": "brand_original"}, {"asset_type": "photorealistic_generation"},
                       {"wearer": None}, {"wearer": {**wearer, "model": "C09"}},
                       {"wearer": {**wearer, "region": "unknown"}},
                       {"disclosure_review": {"required": True, "basis": "Realistic generated photo"}},
                       {"disclosure_review": {}}, {"disclosure_review": {"required": False, "basis": ""}},
                       {"alt_text": "AI-generated scene"}, {"alt_text": "Four-panel illustration"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_artwork({**record, **change}, "C07")
        for field in wearer:
            with self.subTest(field=field), self.assertRaises(ValueError):
                check_artwork({**record, "wearer": {**wearer, field: ""}}, "C07")
        for flag in ("real_adult", "worn_correctly", "visible_in_export", "authorized"):
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                check_artwork({**record, "wearer": {**wearer, flag: 1}}, "C07")

    def test_reviewed_source_must_be_present_in_both_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "source").mkdir()
            photo = root / "source" / "frame.png"
            reference = Image.new("RGB", (128, 128), "teal")
            reference.save(photo)
            paths = {"product_json": root / "product.json", "social_image": root / "social.webp",
                     "social_upload": root / "social-upload.jpg"}
            manifest = {"artifacts": paths}
            wearer = {"file": photo.name, "sha256": digest(photo), "region": "full"}
            for key in ("social_image", "social_upload"):
                reference.save(paths[key])
            check_wearer_files(manifest, wearer)
            grid = Image.new("RGB", (256, 256), "white")
            grid.paste(reference, (128, 0))
            for key in ("social_image", "social_upload"):
                grid.save(paths[key])
            with self.assertRaises(ValueError):
                check_wearer_files(manifest, wearer)
            wearer["region"] = "top_right"
            check_wearer_files(manifest, wearer)
            reference.save(root / photo.name)
            for change in ({"region": "bottom_left"}, {"file": "missing.jpg"},
                           {"file": "../frame.png"}, {"sha256": "0" * 64}):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    check_wearer_files(manifest, {**wearer, **change})
            Image.new("RGB", grid.size, "white").save(paths["social_upload"])
            with self.assertRaises(ValueError):
                check_wearer_files(manifest, wearer)

    def test_optional_ai_labels_do_not_belong_in_social_copy(self):
        consumer_check("CAYAMA C07 for your daily routine. #CayamaHair #AtHomeHairCare", "C07")
        for label in ("#AIGenerated", "AI content", "Made with AI", "#AI_Illustration"):
            with self.subTest(label=label), self.assertRaises(ValueError):
                consumer_check("CAYAMA C07 " + label, "C07")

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
