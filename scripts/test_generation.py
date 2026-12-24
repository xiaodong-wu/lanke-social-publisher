"""Offline selection-to-submission tests. Solid-color files stand in for tool outputs."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import scrape_product as catalog
from test_catalog import DETAIL, parsed
from update_manifest import load_manifest, update_manifest, write_manifest
from validate_campaign import REVIEW_KEYS, artifact_path, digest, validate_campaign


class GenerationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        hero = io.BytesIO()
        Image.new("RGB", (960, 960), "navy").save(hero, format="WEBP")
        ledger, log = catalog.new_selection(root, targeted=True)
        log["mode"] = "live"
        with patch.object(catalog, "fetch_html", return_value=parsed(DETAIL)), \
             patch.object(catalog, "fetch_bytes", return_value=(hero.getvalue(), "image/webp")):
            result = catalog.select_candidate([{"url": "/products/c99-led-cap.html"}], root, ledger, log)
        self.path = Path(result["manifest"])
        self.data = load_manifest(self.path)
        self.files = {k: artifact_path(self.data, k) for k in self.data["artifacts"]}
        self.assertEqual(str(self.files["source_hero"]), result["product_reference"])
        self.assertEqual(self.files["image_prompt"].read_text().strip(),
                         json.loads(self.files["content_plan"].read_text())["image_prompt"])
        self.assertNotIn("wearer_photo", self.data["artifacts"])
        self.files["facebook_copy"].write_text(
            "📖 CAYAMA C99 cap\n💡 Light controls\n🏠 At home\n🔘 Power button\n"
            + "A book on the couch. " * 15 + "#One #Two #Three #Four #Five #Six #Seven #Eight")
        self.files["linkedin_copy"].write_text(
            "CAYAMA C99\n• A cap\n• A button\n• A panel\n"
            + "A book on the couch. " * 31 + "#One #Two #Three")
        proxy = Image.new("RGB", (960, 960), "teal")
        for name in ("social_master", "social_image", "social_upload"):
            proxy.save(self.files[name])
        self.review = {
            "product_url": self.data["product"]["canonical_url"],
            "asset_type": "product_reference_generation",
            "generation": {
                "model": "C99", "tool": "image_gen",
                "reference_url": catalog.BASE_URL + "/images/c99-1.webp",
                "photorealistic": True, "adult_wearing_device": True,
                "worn_correctly": True, "design_matches": True, "visible_in_export": True,
            },
            "scene": "Simulated wearer review for an offline test.",
            "source_review": "passed", "image_review": "passed",
            "copy_review": "passed", "lifestyle_review": "passed", "material_issues": [],
            "claims": [{"claim": value, "quote": value}
                       for value in ("LED Cap", "Built-in panel", "Power button", "Test device")],
            "disclosure_review": {k: {"status": "not_required", "basis": "Offline test fixture"}
                                  for k in self.data["channels"]},
        }
        self.save_review()

    def save_review(self):
        self.review["sha256"] = {k: digest(self.files[k]) for k in REVIEW_KEYS}
        write_manifest(self.files["review"], self.review)

    def start(self):
        return update_manifest(self.path, "facebook", "pending", submission_started=True)

    def test_reference_to_submission_without_a_wearer_photo(self):
        self.assertEqual(validate_campaign(self.data)["status"], "validated")
        with self.assertRaisesRegex(ValueError, "preview"):
            self.start()
        self.assertEqual(load_manifest(self.path), self.data)
        self.review["disclosure_review"]["facebook"]["preview"] = "no_label"
        self.save_review()
        self.assertTrue(self.start()["channels"]["facebook"]["submission_started_at"])

    def test_replaced_product_reference_fails_even_after_hash_refresh(self):
        Image.new("RGB", (960, 960), "white").save(self.files["source_hero"])
        self.save_review()
        with self.assertRaisesRegex(ValueError, "original product reference"):
            validate_campaign(self.data)

    def test_swapped_export_and_product_only_master_fail(self):
        for key in ("social_image", "social_upload", "social_master"):
            path = self.files[key]
            original = path.read_bytes()
            Image.new("RGB", (960, 960), "navy").save(path)
            self.save_review()
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "match|replace"):
                validate_campaign(self.data)
            path.write_bytes(original)

    def test_mixed_prompt_models_fail(self):
        self.files["image_prompt"].write_text("Show C99 and C09 in one image.")
        self.save_review()
        with self.assertRaisesRegex(ValueError, "selected CAYAMA model"):
            validate_campaign(self.data)

    def test_draft_works_without_platform_access(self):
        self.review.pop("disclosure_review")
        self.save_review()
        with self.assertRaisesRegex(ValueError, "disclosure"):
            self.start()
        self.assertEqual(load_manifest(self.path), self.data)
        ledger = json.loads(self.files["selection_log"].read_text())
        ledger["mode"] = self.data["mode"] = "dry-run"
        write_manifest(self.files["selection_log"], ledger)
        self.assertEqual(validate_campaign(self.data)["mode"], "dry-run")
