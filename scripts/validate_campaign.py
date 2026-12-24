#!/usr/bin/env python3
"""Validate a complete CAYAMA campaign directory before any publishing."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import hashlib
from PIL import Image, ImageChops, ImageOps, ImageStat
from optimize_image import validate as validate_webp, inspect_metadata, crop_to_ratio
from update_manifest import IDENTITIES, load_manifest
from scrape_product import normalize_url, is_product_path
from urllib.parse import urlparse


WORD_RE = re.compile(r"[A-Za-z]+(?:[-'][A-Za-z]+)*")
HASHTAG_RE = re.compile(r"(?<!\w)#[A-Za-z][A-Za-z0-9_]*")
WEBSITE_LINK_RE = re.compile(
    r"https?://|(?<![\w@.-])(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}\b",
    re.I,
)


def word_count(value: str) -> int:
    return len(WORD_RE.findall(value))


def hashtag_count(value: str) -> int:
    tags = HASHTAG_RE.findall(value.lower())
    if len(tags) != len(set(tags)):
        raise ValueError("Duplicate hashtags")
    return len(tags)


def is_feature_line(line: str) -> bool:
    stripped = line.strip()
    if len(stripped) < 5:
        return False
    first = stripped[0]
    return first in {"🧢","📚","💡","⏱","⏲","🔋","⚡","✨","💻","🛋","🏠","📖","⌛","🔌","🔴","⏰","🎛","✅","☕","📱","🎧","🕒","⚙","🔆","💬","🔘","🪖","🪮"}



def is_linkedin_bullet(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith(("- ", "• ", "▪ ", "‣ "))


def validate_no_website_links(value: str) -> None:
    if WEBSITE_LINK_RE.search(value):
        raise ValueError("Social copy must not contain website links or bare domains")


def validate_facebook(value: str) -> dict[str, int]:
    validate_no_website_links(value)
    count = word_count(value)
    if not 80 <= count <= 150:
        raise ValueError(f"Facebook copy must be 80–150 English words; received {count}")
    lines = [line for line in value.splitlines() if line.strip()]
    features = sum(is_feature_line(line) for line in lines[:4])
    if features != 4:
        raise ValueError(f"Facebook copy must begin with four emoji feature lines; received {features}")
    hashtags = hashtag_count(value)
    if not 8 <= hashtags <= 12:
        raise ValueError(f"Facebook copy must contain 8–12 unique hashtags; received {hashtags}")
    return {"words": count, "feature_lines": features, "hashtags": hashtags}


def validate_linkedin(value: str) -> dict[str, int]:
    validate_no_website_links(value)
    count = word_count(value)
    if not 150 <= count <= 250:
        raise ValueError(f"LinkedIn copy must be 150–250 English words; received {count}")
    lines = [line for line in value.splitlines() if line.strip()]
    bullets = sum(is_linkedin_bullet(line) for line in lines)
    if not 3 <= bullets <= 5:
        raise ValueError(f"LinkedIn copy must contain 3–5 feature bullets; received {bullets}")
    hashtags = hashtag_count(value)
    if not 3 <= hashtags <= 5:
        raise ValueError(f"LinkedIn copy must contain 3–5 unique hashtags; received {hashtags}")
    return {"words": count, "feature_bullets": bullets, "hashtags": hashtags}


def artifact_path(manifest: dict[str, Any], key: str) -> Path:
    value = manifest.get("artifacts", {}).get(key)
    if not value:
        raise ValueError(f"Manifest artifact is missing: {key}")
    return Path(value)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_transport(path):
    if path.stat().st_size > 750 * 1024:
        raise ValueError("Transport image exceeds 750 KiB")
    metadata = inspect_metadata(path)
    if not metadata['metadata_removed']:
        raise ValueError('Transport still has embedded metadata')
    with Image.open(path) as im:
        im.verify()
    with Image.open(path) as im:
        if im.format != "JPEG" or im.width != im.height or im.width < 960:
            raise ValueError("Transport must be square JPEG, at least 960 x 960")
        return {"format":"JPEG", "size":list(im.size), "bytes":path.stat().st_size, "metadata":metadata}


REVIEW_KEYS = ("product_json", "content_plan", "source_hero", "facebook_copy",
               "linkedin_copy", "social_image", "social_upload")
UNSUPPORTED = re.compile(
    r"\b(?:wholesale\w*|retailers?|resellers?|distributors?|oem|odm|moq|b2b|private[ -]?label|"
    r"bulk orders?|fda\w*|clinically\w*|guarantee\w*|treat(?:ment|s|ed)?|cures?|"
    r"regrow\w*|reverse\w* hair loss|hair[ -]?growth|hair[ -]?regrowth|"
    r"free shipping|money[ -]?back|guaranteed results|risk[ -]?free)\b|"
    r"#\w*(?:regrowth|hairgrowth|wholesale|hairloss|hairrestoration|treatment|cure|fda)\w*",
    re.I,
)


LABEL_RE = re.compile(
    r"(?<![a-z])(?:ai\b|ai[-_ ]?(?:generated|created|content|art\b|illustration|image|label|made)|"
    r"artificial intelligence\b|made with ai\b)", re.I
)


def check_artwork(review, model):
    if review.get("asset_type") != "wearer_photo":
        raise ValueError("Every campaign needs a verified photograph of a real adult wearing this model")
    wearer = review.get("wearer")
    if not isinstance(wearer, dict) or wearer.get("model") != model:
        raise ValueError("Check the photographed device against the selected model")
    for flag in ("real_adult", "worn_correctly", "visible_in_export", "authorized"):
        if wearer.get(flag) is not True:
            raise ValueError(f"Missing wearer review: {flag}")
    for key in ("source", "verification", "file", "sha256"):
        if not isinstance(wearer.get(key), str) or not wearer[key].strip():
            raise ValueError(f"Missing wearer evidence: {key}")
    if wearer.get("region") not in ("full", "top_left", "top_right", "bottom_left", "bottom_right"):
        raise ValueError("Identify the wearer photograph in the final layout")
    audit = review.get("disclosure_review")
    if (not isinstance(audit, dict) or audit.get("required") is not False
            or not isinstance(audit.get("basis"), str) or not audit["basis"].strip()):
        raise ValueError("Check both platforms and use an asset that needs no disclosure label")
    alt = review.get("alt_text", "")
    if LABEL_RE.search(alt) or re.search(r"\b(?:illustration|cartoon|drawing|rendering)\b", alt, re.I):
        raise ValueError("Describe only the visible photograph in optional alternative text")


def check_wearer_files(manifest, wearer):
    """Detect missing or swapped assets. The reviewer verifies who and what the photo shows."""
    folder = (artifact_path(manifest, "product_json").parent / "source").resolve()
    relative = Path(wearer["file"])
    photo = (folder / relative).resolve()
    if (relative.is_absolute() or folder not in photo.parents or not photo.is_file()
            or digest(photo) != wearer["sha256"]):
        raise ValueError("Save the reviewed wearer photograph in source/ and verify its SHA-256")
    with Image.open(photo) as original:
        reference = crop_to_ratio(ImageOps.exif_transpose(original).convert("RGB"), 1.0)
        reference = reference.resize((96, 96), Image.Resampling.LANCZOS)
    for key in ("social_image", "social_upload"):
        with Image.open(artifact_path(manifest, key)) as exported:
            area = exported.convert("RGB")
            region = wearer["region"]
            if region != "full":
                w, h = area.width // 2, area.height // 2
                x = w if region.endswith("right") else 0
                y = h if region.startswith("bottom") else 0
                area = area.crop((x, y, x + w, y + h))
            sample = area.resize(reference.size, Image.Resampling.LANCZOS)
            error = ImageStat.Stat(ImageChops.difference(reference, sample)).mean
            if max(error) > 8:
                raise ValueError(f"Reviewed wearer photograph does not match {key} at {region}")


def consumer_check(value, model):
    validate_no_website_links(value)
    if LABEL_RE.search(value):
        raise ValueError("Use consumer copy without optional AI labels")
    if re.search(r"[\u3400-\u9fff]", value):
        raise ValueError("Write in American English")
    if UNSUPPORTED.search(value):
        raise ValueError("Remove unsupported claims, medical promises or wholesale language")
    models = set(re.findall(r"\bC\d{2,}\b", value.upper()))
    if models != {model} or not re.search(r"\bcayama\b", value, re.I):
        raise ValueError("Name CAYAMA and only the selected model in each post")


def source_texts(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, (list, dict)):
        for item in node.values() if isinstance(node, dict) else node:
            yield from source_texts(item)


def current_selection(manifest, product_url):
    ledger = json.loads(artifact_path(manifest, "selection_log").read_text(encoding="utf-8"))
    attempts = ledger.get("attempts", [])
    selected = attempts[-1] if attempts else {}
    if (ledger.get("status") != "selected" or ledger.get("mode") != manifest["mode"]
            or selected.get("status") != "selected" or selected.get("canonical_url") != product_url
            or Path(selected["manifest"]).parent.name != manifest["run_id"]
            or manifest["selection"]["attempt"] != len(attempts)):
        raise ValueError("Only the current selected product can be submitted")


def validate_campaign(manifest):
    for channel, identity in IDENTITIES.items():
        if manifest["channels"][channel].get("identity_id") != identity:
            raise ValueError("Target identity mismatch")
    product_url = manifest["product"]["canonical_url"]
    if (normalize_url(product_url) != product_url or urlparse(product_url).query
            or not is_product_path(urlparse(product_url).path)):
        raise ValueError("Expected a canonical CAYAMA product URL")
    current_selection(manifest, product_url)
    product = json.loads(artifact_path(manifest, "product_json").read_text(encoding="utf-8"))
    if (product["canonical_url"] != product_url or product["facts"]["conflicts"]
            or product["model"] != manifest["product"]["model"]):
        raise ValueError("Product source mismatch or unresolved conflicts")
    fb = artifact_path(manifest, "facebook_copy").read_text(encoding="utf-8").strip()
    li = artifact_path(manifest, "linkedin_copy").read_text(encoding="utf-8").strip()
    for value in (fb, li):
        consumer_check(value, product["model"])
    if fb == li:
        raise ValueError("Write platform-specific copy")
    plan = json.loads(artifact_path(manifest, "content_plan").read_text(encoding="utf-8"))
    if plan.get("source_url") != product_url or not plan.get("core_keyword"):
        raise ValueError("Check content plan source and model")
    review = json.loads(artifact_path(manifest, "review").read_text(encoding="utf-8"))
    check_artwork(review, product["model"])
    check_wearer_files(manifest, review["wearer"])
    checks = ("source_review", "copy_review", "image_review", "lifestyle_review")
    if (review.get("product_url") != product_url or review.get("material_issues")
            or any(review.get(k) != "passed" for k in checks) or not review.get("scene")):
        raise ValueError("Review evidence, copy, product image and lifestyle casting first")
    claims = review.get("claims", [])
    if len({c.get("quote") for c in claims}) < 4:
        raise ValueError("Trace at least four different facts to product-specific quotes")
    evidence = list(source_texts(product["source_sections"]))
    for claim in claims:
        quote = claim.get("quote")
        if (not claim.get("claim") or not quote or not quote.strip()
                or not any(quote in line for line in evidence)):
            raise ValueError("Claim quotation missing from product-specific evidence")
    for key in REVIEW_KEYS:
        if review.get("sha256", {}).get(key) != digest(artifact_path(manifest, key)):
            raise ValueError(f"Missing or stale review for {key}. Inspect the final assets.")
    social = validate_webp(artifact_path(manifest, "social_image"), "social", 750 * 1024)
    upload = validate_transport(artifact_path(manifest, "social_upload"))
    if upload["size"] != [social["width"], social["height"]]:
        raise ValueError("The final WebP and upload JPEG dimensions differ")
    return {"status": "validated", "mode": manifest["mode"],
            "facebook": validate_facebook(fb), "linkedin": validate_linkedin(li),
            "social": social, "transport": upload, "editorial_review": "recorded"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--hashes", action="store_true", help="Print hashes without approving content")
    args = parser.parse_args()
    manifest = load_manifest(args.manifest)
    result = ({key: digest(artifact_path(manifest, key)) for key in REVIEW_KEYS}
              if args.hashes else validate_campaign(manifest))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError, KeyError) as exc:
        sys.exit(f"error: {exc}")
