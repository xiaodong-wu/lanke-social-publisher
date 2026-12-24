"""Check consumer copy and selection safeguards without contacting a platform."""
import tempfile
import unittest
from pathlib import Path

from update_manifest import write_manifest
from validate_campaign import (
    check_artwork, check_disclosure, consumer_check, current_selection, hashtag_count,
)


class ContentTests(unittest.TestCase):
    def test_consumer_message(self):
        consumer_check("CAYAMA C07 has three brightness settings. Ask us about the controls.", "C07")

    def test_only_reviewed_reference_generation_is_accepted(self):
        product = {"model": "C07", "hero_image_url": "https://www.cayamahair.com/c07.webp"}
        generation = {"tool": "image_gen", "model": "C07", "reference_url": product["hero_image_url"],
                      "photorealistic": True, "adult_wearing_device": True, "worn_correctly": True,
                      "design_matches": True, "visible_in_export": True}
        record = {"asset_type": "product_reference_generation", "generation": generation,
                  "alt_text": "A man reading at home while wearing a C07 cap."}
        check_artwork(record, product)
        for kind in ("illustration", "cartoon", "wearer_photo", "brand_original", "product_only"):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                check_artwork({**record, "asset_type": kind}, product)
        for change in ({"model": "C09"}, {"reference_url": "https://www.cayamahair.com/c09.webp"},
                       {"tool": "download"}, {"worn_correctly": 1}, {"photorealistic": False}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_artwork({**record, "generation": {**generation, **change}}, product)
        for field in generation:
            with self.subTest(field=field), self.assertRaises(ValueError):
                check_artwork({**record, "generation": {**generation, field: None}}, product)
        for alt in ("AI-generated scene", "Four-panel illustration"):
            with self.subTest(alt=alt), self.assertRaises(ValueError):
                check_artwork({**record, "alt_text": alt}, product)

    def test_draft_and_publication_disclosure_checks(self):
        check_disclosure({}, live=False)
        entry = {"status": "not_required", "basis": "Test rule", "preview": "no_label"}
        for status in ("unknown", None, "", [], True):
            audit = {"facebook": entry, "linkedin": {**entry, "status": status}}
            check_disclosure({"disclosure_review": audit}, live=False)
            with self.subTest(status=status), self.assertRaises(ValueError):
                check_disclosure({"disclosure_review": audit}, live=True)
        for bad in ({}, {"facebook": entry}, {"facebook": entry, "linkedin": {**entry, "basis": ""}}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check_disclosure({"disclosure_review": bad}, live=True)
        audit = {"facebook": entry, "linkedin": {**entry, "preview": None}}
        review = {"disclosure_review": audit}
        check_disclosure(review, live=True, submitting="facebook")
        with self.assertRaises(ValueError):
            check_disclosure(review, live=True, submitting="linkedin")
        audit["linkedin"]["preview"] = "automatic"
        with self.assertRaisesRegex(ValueError, "conflicting linkedin preview"):
            check_disclosure(review, live=True, submitting="facebook")

    def test_platform_rules_are_independent(self):
        states = {"required": "label_enabled", "not_required": "no_label", "automatic": "automatic"}
        for fb in states:
            for li in states:
                audit = {channel: {"status": status, "basis": "Test rule", "preview": states[status]}
                         for channel, status in (("facebook", fb), ("linkedin", li))}
                for channel in audit:
                    with self.subTest(facebook=fb, linkedin=li, channel=channel):
                        checked = check_disclosure({"disclosure_review": audit}, live=True, submitting=channel)
                        self.assertEqual(checked[channel], audit[channel])

    def test_enforce_actual_preview_only_at_submission(self):
        cases = {"required": "label_enabled", "not_required": "no_label", "automatic": "automatic"}
        for status, expected in cases.items():
            entry = {"status": status, "basis": "Platform test fixture"}
            review = {"disclosure_review": {"facebook": entry, "linkedin": dict(entry)}}
            check_disclosure(review, live=True)
            for preview in (None, "label_enabled", "no_label", "automatic", "unknown", True):
                if preview == expected:
                    continue
                entry["preview"] = preview
                with self.subTest(status=status, preview=preview), self.assertRaisesRegex(ValueError, "preview"):
                    check_disclosure(review, live=True, submitting="facebook")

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
