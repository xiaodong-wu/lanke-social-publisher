#!/usr/bin/env python3
"""Select and extract one CAYAMA product into an auditable run directory."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from collections import deque
from datetime import datetime, timezone
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin, urlparse, urlunparse
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

from PIL import Image
from zoneinfo import ZoneInfo

from content_plan import build_content_plan
from update_manifest import IDENTITIES, load_manifest, write_manifest, update_manifest


BASE_URL = "https://www.cayamahair.com"
PRODUCTS_URL = f"{BASE_URL}/products/"
ALLOWED_HOSTS = {"cayamahair.com", "www.cayamahair.com"}
USER_AGENT = "Mozilla/5.0 (compatible; CAYAMAProductPublisher/1.0)"
MAX_CANDIDATES = 10
SPACE_RE = re.compile(r"\s+")
VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}


def clean_text(value: str) -> str:
    return SPACE_RE.sub(" ", value or "").strip()


class CayamaHTMLParser(HTMLParser):
    """Collect device cards and model-specific evidence from the English catalog."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.anchors = []
        self.catalog_count = None
        self.canonical_url = self.raw_html = ""
        self.h1 = self.summary = self.model = self.hero = ""
        self.specs = []
        self.highlights = []
        self.design_notes = []
        self.gallery_images = []
        self.breadcrumbs = []
        self.template_seen = False
        self._stack = []

    def _has(self, cls):
        return any(cls in n["classes"] for n in self._stack)

    def handle_starttag(self, tag, attrs):
        attrs = {k: v or "" for k, v in attrs}
        classes = set(attrs.get("class", "").split())
        if tag == "link" and "canonical" in attrs.get("rel", "").split():
            self.canonical_url = attrs.get("href", "")
        if "device-specs" in classes and self._has("product-summary"):
            self.template_seen = True
        if "model-guide" in classes and self._has("model-overview"):
            self.model = attrs.get("data-product-story", "").upper()
        if self._has("product-gallery"):
            if tag == "img" and attrs.get("id") == "main-product-image":
                self.hero = attrs.get("src", "")
            if tag == "a" and "gallery-thumb" in classes:
                self.gallery_images.append(attrs.get("data-gallery-src") or attrs.get("href", ""))
        if tag not in VOID_TAGS:
            self._stack.append({"tag": tag, "attrs": attrs, "classes": classes, "parts": []})

    def handle_data(self, data):
        if any(n["tag"] in {"script", "style", "noscript"} for n in self._stack):
            return
        value = clean_text(data)
        if value:
            for n in self._stack:
                n["parts"].append(value)

    def handle_endtag(self, tag):
        for i in range(len(self._stack) - 1, -1, -1):
            if self._stack[i]["tag"] == tag:
                while len(self._stack) > i:
                    self._finish(self._stack.pop())
                break

    def _finish(self, node):
        tag, classes = node["tag"], node["classes"]
        text = clean_text(" ".join(node["parts"]))
        if tag == "a":
            href = node["attrs"].get("href", "")
            self.anchors.append({"href": href, "text": text,
                                 "title": text if self._stack and self._stack[-1]["tag"] == "h2" else "",
                                 "product_card": self._has("product-card") and self._has("product-grid")})
            if self._has("breadcrumbs") and text:
                self.breadcrumbs.append({"label": text, "href": href})
        elif "category-count" in classes and text.isdigit() and self._has("category-tabs"):
            if any(n["tag"] == "a" and n["attrs"].get("href") == "/products/" for n in self._stack):
                self.catalog_count = int(text)
        elif tag == "h1" and self._has("product-summary"):
            self.h1 = text
        elif tag == "p" and "lead" in classes and self._has("product-summary"):
            self.summary = text
        elif tag in {"dt", "dd"} and self._has("device-specs") and self._has("spec-row"):
            if tag == "dt":
                self._stack[-1]["fact_key"] = text
            else:
                key = self._stack[-1].get("fact_key")
                if key and text:
                    self.specs.append((key, text))
        elif self._has("model-guide") and text:
            if "model-feature" in classes:
                self.highlights.append(text)
            if "model-note" in classes:
                self.design_notes.append(text)

    def close(self):
        super().close()
        while self._stack:
            self._finish(self._stack.pop())


def normalize_url(value: str, base: str = BASE_URL) -> str:
    absolute = urljoin(base, value)
    parsed = urlparse(absolute)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if scheme not in {"http", "https"} or host not in ALLOWED_HOSTS or parsed.netloc.lower() != host or parsed.params:
        raise ValueError("Expected a CAYAMA URL without credentials or custom ports")
    path = re.sub(r"/{2,}", "/", parsed.path or "/")
    path = quote(path, safe="/%:@!$&'()*+,;=-._~")
    return urlunparse(("https", "www.cayamahair.com", path, "", parsed.query, ""))


class CatalogRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        normalize_url(newurl, req.full_url)
        if urlparse(newurl).scheme != "https":
            raise RuntimeError("Unexpected non-HTTPS redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_bytes(url: str, timeout: int = 25) -> tuple[bytes, str]:
    request = Request(normalize_url(url), headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    try:
        with build_opener(CatalogRedirects).open(request, timeout=timeout) as response:
            normalize_url(response.url)
            return response.read(), response.headers.get("Content-Type", "")
    except (HTTPError, URLError, TimeoutError) as exc:
        raise RuntimeError(f"Failed to fetch {url}: {exc}") from exc


def fetch_html(url: str) -> CayamaHTMLParser:
    body, content_type = fetch_bytes(url)
    charset_match = re.search(r"charset=([\w-]+)", content_type, re.I)
    charset = charset_match.group(1) if charset_match else "utf-8"
    text = body.decode(charset, errors="replace")
    parser = CayamaHTMLParser()
    parser.raw_html = text
    parser.feed(text)
    parser.close()
    return parser


def is_listing_path(path: str) -> bool:
    return bool(
        path.rstrip("/") == "/products"
        or re.fullmatch(r"/products/(?:index|\d+)\.html", path, re.I)
    )


def is_product_path(path: str) -> bool:
    return bool(re.fullmatch(r"/products/[a-z]+[0-9]+(?:-[a-z0-9]+)+\.html", path, re.I))


def normalize_listing_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.path.lower().rstrip("/") in {"/products", "/products/index.html", "/products/1.html"}:
        return urlunparse(parsed._replace(path="/products/"))
    return url


def discover_candidates(audit: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Collect every linked product-list page before sampling any product."""
    if audit is None:
        audit = {}
    audit.update(version=1, catalog_url=PRODUCTS_URL, status="scanning",
                 started_at=datetime.now(timezone.utc).isoformat(), pages=[])
    listing_queue = deque([PRODUCTS_URL])
    queued_listings = {PRODUCTS_URL}
    by_url: dict[str, dict[str, Any]] = {}

    while listing_queue:
        listing_url = listing_queue.popleft()
        page: dict[str, Any] = {"url": listing_url, "status": "checking"}
        audit["pages"].append(page)
        try:
            parser = fetch_html(listing_url)
        except RuntimeError as exc:
            cause = exc.__cause__
            if listing_url != PRODUCTS_URL and isinstance(cause, HTTPError) and cause.code in {404, 410}:
                # A stale pager link is evidence of a missing page, not an unread page.
                page.update(status="not_found", http_status=cause.code)
                continue
            page.update(status="failed", error=str(exc))
            audit.update(status="blocked", error=f"Cannot read catalog page: {listing_url}")
            raise RuntimeError(audit["error"]) from exc
        if listing_url == PRODUCTS_URL and parser.catalog_count is not None:
            audit["advertised_count"] = parser.catalog_count
        page_products: set[str] = set()
        page_links: set[str] = set()
        for anchor in parser.anchors:
            href = anchor.get("href", "")
            if not href:
                continue
            try:
                url = normalize_url(href, listing_url)
            except ValueError:
                continue
            path = urlparse(url).path
            title = clean_text(anchor.get("title", "") or anchor.get("text", ""))
            if is_listing_path(path) and not urlparse(url).query:
                url = normalize_listing_url(url)
                page_links.add(url)
                if url not in queued_listings:
                    queued_listings.add(url)
                    listing_queue.append(url)
            elif anchor.get("product_card") and is_product_path(path) and not urlparse(url).query:
                page_products.add(url)
                existing = by_url.get(url)
                if existing is None:
                    existing = {"url": url, "title": title, "listing_pages": []}
                    by_url[url] = existing
                elif anchor.get("title") or (not existing["title"] and title):
                    existing["title"] = title
                if listing_url not in existing["listing_pages"]:
                    existing["listing_pages"].append(listing_url)
        page.update(product_count=len(page_products), product_urls=sorted(page_products),
                    pagination_urls=sorted(page_links))
        if not page_products:
            page.update(status="failed", error="No product cards found")
            audit.update(status="blocked", error=f"No product cards found on catalog page: {listing_url}")
            raise RuntimeError(audit["error"])
        page["status"] = "fetched"

    candidates = list(by_url.values())
    if "advertised_count" in audit and len(candidates) != audit["advertised_count"]:
        audit.update(status="blocked", error="Parsed catalog size disagrees with the All devices count")
        raise RuntimeError(audit["error"])
    audit.update(status="complete", completed_at=datetime.now(timezone.utc).isoformat(),
                 page_count=sum(p["status"] == "fetched" for p in audit["pages"]),
                 missing_page_count=sum(p["status"] == "not_found" for p in audit["pages"]),
                 candidate_count=len(candidates), candidates=candidates)
    return candidates


def discover_selection_catalog(log_path: Path, log: dict[str, Any]) -> list[dict[str, Any]]:
    audit: dict[str, Any] = {}
    catalog_path = log_path.parent / "catalog.json"
    try:
        return discover_candidates(audit)
    except Exception as exc:
        log.update(status="blocked", reason=f"Catalog discovery failed: {exc}")
        raise
    finally:
        write_manifest(catalog_path, audit)
        log["catalog"] = {"path": str(catalog_path), "status": audit.get("status", "blocked"),
                          "page_count": audit.get("page_count"),
                          "candidate_count": audit.get("candidate_count")}
        write_manifest(log_path, log)


def extract_facts(pairs):
    declared, conflicts = {}, {}
    for label, value in pairs:
        key = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
        # Some specifications explicitly note a disagreement between table and description.
        if re.search(r"\bconfirm\b", value, re.I) and re.search(r"\b(?:table|description)\b", value, re.I):
            conflicts[key] = [value]
        elif key in declared and declared[key].casefold() != value.casefold():
            conflicts.setdefault(key, [declared[key]]).append(value)
        else:
            declared[key] = value
    for key in conflicts:
        declared.pop(key, None)
    return {"declared": declared, "conflicts": conflicts, "corroborated": {}, "variations": {}}


def extract_product(url: str) -> dict[str, Any]:
    url = normalize_url(url)
    if not is_product_path(urlparse(url).path) or urlparse(url).query:
        raise ValueError("Target must be a product detail URL, not a category")
    try:
        parser = fetch_html(url)
    except RuntimeError as exc:
        if isinstance(exc.__cause__, HTTPError) and exc.__cause__.code in {404, 410}:
            raise ValueError("Product page no longer exists") from exc
        raise
    if not parser.template_seen or not parser.specs:
        raise RuntimeError("CAYAMA product template not recognized; inspect raw HTML before continuing")
    title = clean_text(parser.h1)
    if not title:
        raise ValueError("Product page has no usable product H1 title")
    if not parser.canonical_url:
        raise ValueError("Missing device canonical URL")
    canonical = normalize_url(parser.canonical_url, url)
    if canonical != url:
        raise ValueError("Device URL differs from its clean canonical URL")
    model = parser.model
    slug_model = urlparse(url).path.split("/")[-1].split("-")[0].upper()
    if model != slug_model:
        raise ValueError("Missing or mismatched detail-page model")
    if not parser.hero:
        raise ValueError("Missing main product image")
    hero = normalize_url(parser.hero, url)
    hero_model = re.match(r"([a-z]+[0-9]+)-", Path(urlparse(hero).path).name, re.I)
    if hero_model and hero_model.group(1).upper() != model:
        raise ValueError("Main image filename points to a different device")
    gallery = [hero]
    for source in parser.gallery_images:
        if not source:
            continue
        try:
            image_url = normalize_url(source, url)
        except ValueError:
            continue
        if image_url not in gallery:
            gallery.append(image_url)
    detail_text = clean_text(" ".join(parser.highlights + parser.design_notes))
    product = {
        "source_url": url,
        "canonical_url": canonical,
        "source_canonical_url": parser.canonical_url,
        "title": title,
        "model": model,
        "summary": parser.summary,
        "facts": extract_facts(parser.specs),
        "breadcrumbs": parser.breadcrumbs,
        "product_detail_text": detail_text,
        "source_sections": {
            "model": model, "title": title, "summary": parser.summary,
            "specifications": parser.specs, "highlights": parser.highlights,
            "design_notes": parser.design_notes,
        },
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "raw_html": parser.raw_html,
        "hero_image_url": hero,
        "gallery_image_urls": gallery,
    }
    return product


def slugify(value: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return value[:60] or "product"


def resolve_output_root(requested: str | None) -> Path:
    if requested:
        root = Path(requested).expanduser().resolve()
    else:
        root = Path.cwd() / "campaign-runs"
    skill_root = Path(__file__).resolve().parents[1]
    if root.resolve() == skill_root or skill_root in root.resolve().parents:
        raise ValueError("Generated campaign files must be outside the installed skill directory")
    try:
        root.mkdir(parents=True, exist_ok=True)
        probe = root / f".write-test-{uuid4().hex}"
        probe.touch(exist_ok=False)
        probe.unlink()
        return root
    except OSError:
        if requested:
            raise
        fallback = Path.home() / ".codex" / "outputs" / "lanke-social-publisher"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def image_suffix(url: str, content_type: str) -> str:
    suffix = Path(urlparse(url).path).suffix.lower()
    if suffix in {".jpg", ".jpeg", ".png", ".webp"}:
        return suffix
    if "png" in content_type:
        return ".png"
    if "webp" in content_type:
        return ".webp"
    return ".jpg"


def create_run(product: dict[str, Any], output_root: Path, plan: dict[str, Any], mode: str) -> Path:
    try:
        image_body, content_type = fetch_bytes(product["hero_image_url"])
    except RuntimeError as exc:
        if isinstance(exc.__cause__, HTTPError) and exc.__cause__.code in {404, 410}:
            raise ValueError("Product hero no longer exists") from exc
        raise
    try:
        with Image.open(BytesIO(image_body)) as im:
            if min(im.size) < 300:
                raise ValueError("Hero is below 300 pixels on its shorter side")
            im.verify()
    except (OSError, SyntaxError) as exc:
        raise ValueError("Hero is not a decodable image") from exc
    timestamp = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d-%H%M%S")
    run_dir = output_root / f"{timestamp}-{slugify(product['model'] or product['title'])}-{uuid4().hex[:6]}"
    source_dir = run_dir / "source"
    source_dir.mkdir(parents=True)
    (run_dir / "evidence").mkdir()
    hero_path = source_dir / f"hero{image_suffix(product['hero_image_url'], content_type)}"
    hero_path.write_bytes(image_body)
    (source_dir / "product.html").write_text(product.pop("raw_html", ""), encoding="utf-8")
    write_manifest(run_dir / "product.json", product)
    write_manifest(run_dir / "content-plan.json", plan)
    # Save the starting prompt. The operator updates it to the final tool input.
    prompt_path = run_dir / "evidence" / "image-prompt.txt"
    prompt_path.write_text(plan["image_prompt"].strip() + "\n", encoding="utf-8")
    now = datetime.now(timezone.utc).isoformat()
    manifest = {
        "version": 2, "skill": "lanke-social-publisher", "mode": mode,
        "reference_sha256": hashlib.sha256(image_body).hexdigest(),
        "run_id": run_dir.name, "created_at": now, "updated_at": now, "status": "prepared",
        "product": {k: product[k] for k in ("title", "model", "source_url", "canonical_url")},
        "artifacts": {
            "product_json": str(run_dir / "product.json"), "content_plan": str(run_dir / "content-plan.json"),
            "source_hero": str(hero_path), "facebook_copy": str(run_dir / "facebook.txt"),
            "image_prompt": str(prompt_path), "social_master": str(run_dir / "social-master.png"),
            "linkedin_copy": str(run_dir / "linkedin.txt"), "social_image": str(run_dir / "social.webp"),
            "social_upload": str(run_dir / "social-upload.jpg"), "review": str(run_dir / "evidence/review.json"),
        },
        "channels": {channel: {"status": "pending", "identity_id": identity}
                     for channel, identity in IDENTITIES.items()},
        "reporting": {},
        "history": [],
    }
    write_manifest(run_dir / "manifest.json", manifest)
    return run_dir


def source_quality_issues(product: dict[str, Any]) -> list[str]:
    """Conservative screening; a passing result still requires editorial source review."""
    facts = product.get("facts", {})
    issues = [f"Conflicting or unresolved {key}: {values}" for key, values in facts.get("conflicts", {}).items()]
    usable = {**facts.get("declared", {}), **facts.get("corroborated", {})}
    if len(usable) < 3 or not product.get("hero_image_url"):
        issues.append("Missing hero image or fewer than three usable specifications")
    return issues


def ensure_unsubmitted(manifest: dict[str, Any]) -> None:
    records = list(manifest.get("channels", {}).values()) + manifest.get("history", [])
    if manifest.get("publishing_started_at") or any(
        item.get("submission_started_at") or item.get("status") in {"published", "failed"}
        for item in records
    ):
        raise ValueError("Cannot reselect after a publishing attempt, including an uncertain result")
    if any(item.get("status") not in {"pending", "blocked"}
           for item in manifest.get("channels", {}).values()):
        raise ValueError("Cannot reselect with an unknown channel state")


def new_selection(output_root: Path, *, targeted: bool) -> tuple[Path, dict[str, Any]]:
    log_dir = output_root / ("selection-" + datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:8])
    log_dir.mkdir()
    log_path = log_dir / "selection.json"
    log = {"version": 1, "created_at": datetime.now(timezone.utc).isoformat(),
           "output_root": str(output_root), "max_candidates": 1 if targeted else MAX_CANDIDATES,
           "targeted": targeted, "status": "selecting", "attempts": []}
    write_manifest(log_path, log)
    return log_path, log


def retry_selection(manifest_path: Path, reason: str,
                    requested_root: str | None = None) -> tuple[Path, dict[str, Any]]:
    old = load_manifest(manifest_path)
    ensure_unsubmitted(old)
    selection = old.get("selection", {})
    if not selection.get("log_path"):
        raise ValueError("Run has no selection ledger; do not silently resume a legacy run")
    log_path = Path(selection["log_path"])
    log = json.loads(log_path.read_text(encoding="utf-8"))
    if old.get("mode") != log.get("mode"):
        raise ValueError("Selection mode mismatch")
    if requested_root and Path(requested_root).expanduser().resolve() != Path(log["output_root"]):
        raise ValueError("Reselection must keep the same output root")
    if log.get("targeted"):
        raise ValueError("An explicitly targeted run cannot change products without authorization")
    attempts = log.get("attempts", [])
    if not attempts or attempts[-1].get("status") != "selected" or (
        Path(attempts[-1].get("manifest", "")).resolve() != manifest_path.resolve()
    ):
        raise ValueError("Only the current selected candidate can be rejected once")
    for channel in ("facebook", "linkedin"):
        update_manifest(manifest_path, channel, "blocked", error="Product rejected before submission: " + reason)
    attempts[-1].update(status="rejected", reason=reason)
    log["status"] = "selecting"
    write_manifest(log_path, log)
    return log_path, log


def select_candidate(candidates: list[dict[str, Any]], output_root: Path,
                     log_path: Path, log: dict[str, Any]) -> dict[str, Any]:
    tried = {normalize_url(item["url"]) for item in log["attempts"]}
    tried.update(item["canonical_url"] for item in log["attempts"] if item.get("canonical_url"))
    for candidate in candidates:
        if len(log["attempts"]) >= log["max_candidates"]:
            break
        url = normalize_url(candidate["url"])
        if url in tried:
            continue
        tried.add(url)
        record = {"url": url, "title": candidate.get("title", ""), "status": "checking"}
        if candidate.get("listing_pages"):
            record["listing_pages"] = candidate["listing_pages"]
        log["attempts"].append(record)
        write_manifest(log_path, log)
        try:
            product = extract_product(url)
            record["title"] = product["title"]
            canonical = normalize_url(product["canonical_url"])
            record["canonical_url"] = canonical
            product_path = log_path.parent / f"candidate-{len(log['attempts']):02d}.json"
            write_manifest(product_path, {k: v for k, v in product.items() if k != "raw_html"})
            record["product_json"] = str(product_path)
            issues = source_quality_issues(product)
            if issues:
                raise ValueError("; ".join(issues))
            # Content-plan evidence failures reject only this candidate.
            plan = build_content_plan(product)
            run_dir = create_run(product, output_root, plan, log["mode"])
        except ValueError as exc:
            record.update(status="rejected", reason=str(exc))
            write_manifest(log_path, log)
            continue
        except (RuntimeError, OSError) as exc:
            record.update(status="blocked", reason=str(exc))
            log.update(status="blocked", reason="Tool, network or filesystem failure")
            write_manifest(log_path, log)
            raise
        manifest_path = run_dir / "manifest.json"
        record.update(status="selected", manifest=str(manifest_path))
        log["status"] = "selected"
        write_manifest(log_path, log)
        manifest = load_manifest(manifest_path)
        manifest["selection"] = {"log_path": str(log_path), "attempt": len(log["attempts"]),
                                 "max_candidates": log["max_candidates"],
                                 "editorial_review": "required"}
        manifest["artifacts"]["selection_log"] = str(log_path)
        if log.get("catalog", {}).get("path"):
            manifest["artifacts"]["catalog_snapshot"] = log["catalog"]["path"]
        write_manifest(manifest_path, manifest)
        return {"run_dir": str(run_dir), "manifest": str(manifest_path),
                "product_json": str(run_dir / "product.json"),
                "image_prompt": manifest["artifacts"]["image_prompt"],
                "product_reference": manifest["artifacts"]["source_hero"],
                "content_plan": str(run_dir / "content-plan.json"),
                "core_keyword": plan["core_keyword"], "selected_product": product["title"],
                "source_url": product["source_url"], "selection_log": str(log_path),
                "skipped_candidates": len(log["attempts"]) - 1}
    log["status"] = "blocked"
    log["reason"] = "Candidate limit reached" if len(log["attempts"]) >= log["max_candidates"] else "No untried candidates remain"
    write_manifest(log_path, log)
    raise RuntimeError(f"No qualified product: {log['reason']}. Selection log: {log_path}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--product-url",
        help="Select this exact CAYAMA product instead of random selection",
    )
    parser.add_argument("--output-root", help="Root directory for timestamped runs")
    parser.add_argument("--allow-reselect", action="store_true",
                        help="Allow replacing an explicitly targeted product when authorized")
    parser.add_argument("--retry-from", type=Path,
                        help="Reject this invocation's unsubmitted candidate and use its remaining budget")
    parser.add_argument("--reason", help="Product-specific evidence reason for --retry-from")
    parser.add_argument("--mode", choices=("dry-run", "live"), default="dry-run")
    parser.add_argument("--seed", type=int, help="Deterministic random seed for tests only")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    rng: random.Random = random.Random(args.seed) if args.seed is not None else random.SystemRandom()
    if args.retry_from:
        if args.product_url or args.allow_reselect or not args.reason or not args.reason.strip():
            raise ValueError("--retry-from requires --reason and cannot be combined with a target override")
        log_path, log = retry_selection(args.retry_from, args.reason.strip(), args.output_root)
        output_root = Path(log["output_root"])
        if len(log["attempts"]) >= log["max_candidates"]:
            select_candidate([], output_root, log_path, log)
    else:
        if args.reason:
            raise ValueError("--reason requires --retry-from")
        if args.product_url is not None:
            target = urlparse(normalize_url(args.product_url))
            if not is_product_path(target.path) or target.query:
                raise ValueError("Expected a clean CAYAMA device URL")
        output_root = resolve_output_root(args.output_root)
        log_path, log = new_selection(output_root, targeted=bool(args.product_url and not args.allow_reselect))
        log["mode"] = args.mode
        write_manifest(log_path, log)
    candidates = []
    if not log["targeted"]:
        if args.retry_from:
            catalog = json.loads(Path(log["catalog"]["path"]).read_text(encoding="utf-8"))
            if catalog.get("status") != "complete":
                raise ValueError("Only a complete catalog snapshot can be resumed")
            candidates = catalog["candidates"]
        else:
            candidates = discover_selection_catalog(log_path, log)
        rng.shuffle(candidates)
    if args.product_url:
        candidates.insert(0, {"url": normalize_url(args.product_url), "title": ""})
    result = select_candidate(candidates, output_root, log_path, log)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
