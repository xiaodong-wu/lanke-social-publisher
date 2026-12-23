"""Offline checks for the CAYAMA catalog, product evidence, and reselection limits."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import scrape_product as catalog


def parsed(source):
    parser = catalog.CayamaHTMLParser()
    parser.feed(source)
    parser.close()
    return parser


def listing(model):
    return f"""
        <a href="/products/c88-related.html">Unrelated</a>
        <div class="product-grid">
          <article class="product-card">
            <a href="/products/{model}-led-cap.html">{model}</a>
            <h2><a href="/products/{model}-led-cap.html">LED Cap</a></h2>
            <a href="https://shop.example/products/c20-other.html">Shop</a>
          </article>
        </div>
        <a href="/products/1.html">Start</a>
        <a href="/products/2.html">Next</a>"""


DETAIL = """
    <link rel="canonical" href="/products/c99-led-cap.html">
    <div class="product-gallery">
      <img id="main-product-image" src="/images/c99-1.webp">
      <a class="gallery-thumb" data-gallery-src="/images/c99-2.webp"></a>
    </div>
    <div class="product-summary">
      <h1>LED Cap</h1><p class="lead">Test device</p>
      <div class="device-specs">
        <div class="spec-row"><dt>Light technology</dt><dd>LED</dd></div>
        <div class="spec-row"><dt>Controls</dt><dd>On cap</dd></div>
        <div class="spec-row"><dt>Power supply</dt><dd>Integrated</dd></div>
      </div>
    </div>
    <div class="model-overview">
      <div class="model-guide" data-product-story="C99">
        <article class="model-feature">Built-in panel</article>
        <div class="model-note">Power button</div>
        <div class="model-partners">Wholesale orders</div>
      </div>
    </div>
    <section class="model-faq">Other product comparison</section>
    <section class="model-recommendations">Another product</section>
"""


class CatalogTests(unittest.TestCase):
    def test_complete_and_deduplicated(self):
        pages = [parsed(listing("c99")), parsed(listing("c98"))]
        with patch.object(catalog, "fetch_html", side_effect=pages) as fetch:
            audit = {}
            items = catalog.discover_candidates(audit)
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(audit["page_count"], 2)
        self.assertEqual([item["title"] for item in items], ["LED Cap", "LED Cap"])
        self.assertEqual([item["url"] for item in items],
                         [catalog.PRODUCTS_URL + name + "-led-cap.html" for name in ("c99", "c98")])

    def test_incomplete_pool_fails(self):
        count = '<nav class="category-tabs"><a href="/products/"><span class="category-count">3</span></a></nav>'
        with patch.object(catalog, "fetch_html", return_value=parsed(count + listing("c98"))):
            with self.assertRaisesRegex(RuntimeError, "All devices"):
                catalog.discover_candidates()

    def test_host_scope(self):
        self.assertEqual(catalog.normalize_url("https://cayamahair.com/products/"), catalog.PRODUCTS_URL)
        for bad in ("https://not.example/", "https://www.cayamahair.com:3001/", "//user@www.cayamahair.com/"):
            with self.assertRaises(ValueError):
                catalog.normalize_url(bad)

    def test_product_isolation(self):
        with patch.object(catalog, "fetch_html", return_value=parsed(DETAIL)):
            item = catalog.extract_product(catalog.PRODUCTS_URL + "c99-led-cap.html")
        self.assertEqual(item["model"], "C99")
        self.assertEqual(item["facts"]["declared"]["power_supply"], "Integrated")
        self.assertEqual(len(item["gallery_image_urls"]), 2)
        source = json.dumps(item["source_sections"])
        self.assertIn("Built-in panel", source)
        self.assertIn("Power button", source)
        for unrelated in ("Wholesale orders", "Other product comparison", "Another product"):
            self.assertNotIn(unrelated, source)

    def test_wrong_model_or_canonical(self):
        for marker in ("c99-led-cap", "C99", "c99-1.webp"):
            changed = parsed(DETAIL.replace(marker, marker.replace("99", "98")))
            with patch.object(catalog, "fetch_html", return_value=changed):
                with self.assertRaises(ValueError):
                    catalog.extract_product(catalog.PRODUCTS_URL + "c99-led-cap.html")

    def test_unresolved_specifications(self):
        facts = catalog.extract_facts([
            ("Intensity", "3 levels"), ("Intensity", "4 levels"),
            ("Wavelengths", "The table lists 660 nm. Confirm the full set."),
        ])
        self.assertEqual(set(facts["conflicts"]), {"intensity", "wavelengths"})
        self.assertFalse(facts["declared"])

    def test_reselection_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path, ledger = catalog.new_selection(root, targeted=False)
            candidates = [{"url": f"/products/c{i}-led-cap.html"} for i in range(15)]
            with patch.object(catalog, "extract_product", side_effect=ValueError("Missing image")):
                with self.assertRaisesRegex(RuntimeError, "Candidate limit reached"):
                    catalog.select_candidate(candidates, root, path, ledger)
            saved = json.loads(path.read_text())
            self.assertEqual(len(saved["attempts"]), 10)
            self.assertTrue(all(t["status"] == "rejected" for t in saved["attempts"]))

    def test_submission_prevents_reselection(self):
        with self.assertRaises(ValueError):
            catalog.ensure_unsubmitted({"history": [{"submission_started_at": "recorded"}]})


if __name__ == "__main__":
    unittest.main()
