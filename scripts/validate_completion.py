#!/usr/bin/env python3
"""Verify both public posts and their single Google Sheets readback."""
import argparse
import json
import os
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

from update_manifest import IDENTITIES, load_manifest, read_evidence, validate_post_url, parse_time


def expected_row(manifest):
    if manifest["mode"] != "live":
        raise ValueError("A dry run has no public posts")
    times, urls = [], []
    for channel, identity in IDENTITIES.items():
        record = manifest["channels"][channel]
        if (record["status"] != "published" or record["identity_id"] != identity
                or not record.get("submission_started_at")):
            raise ValueError(f"Missing {channel} publication")
        url = validate_post_url(channel, record["url"])
        read_evidence(record["evidence"], channel, url, record["submission_started_at"], record["verified_at"])
        timestamp = parse_time(record["verified_at"])
        times.append(timestamp)
        urls.append(url)
    stamp = max(times).astimezone(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M:%S")
    return ["cayamahair.com", stamp, "不适用（仅社媒）", *urls]


def sheet_destination(manifest, manifest_path=None):
    """Resolve private configuration from an explicit file or the campaign's project."""
    override = os.environ.get("LANKE_SHEET_CONFIG")
    if override:
        path = Path(override).expanduser()
        if not path.is_absolute():
            raise ValueError("LANKE_SHEET_CONFIG must be an absolute path")
    else:
        anchor = manifest_path or manifest.get("artifacts", {}).get("product_json")
        if not anchor:
            raise ValueError("Cannot locate the project. Set LANKE_SHEET_CONFIG")
        runs = Path(anchor).resolve().parent.parent
        if runs.name != "campaign-runs":
            raise ValueError("Expected campaign-runs in the project. Set LANKE_SHEET_CONFIG")
        path = runs.parent / ".lanke-reporting.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(config, dict) or config.get("sheet_name") != "工作表1"
            or not isinstance(config.get("spreadsheet_id"), str)
            or not re.fullmatch(r"[A-Za-z0-9_-]+", config["spreadsheet_id"])):
        raise ValueError("Invalid Google Sheets reporting configuration")
    return config["spreadsheet_id"], config["sheet_name"]


def verified_sheet(manifest, evidence, verified_at, manifest_path=None):
    values = expected_row(manifest)
    if manifest["status"] != "published":
        raise ValueError("Both channels need verified posts")
    if not evidence:
        raise ValueError("Save Google Sheets readback evidence first")
    sheet, name = sheet_destination(manifest, manifest_path)
    path = Path(evidence).resolve()
    proof = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(proof, dict):
        raise ValueError("Expected a Google Sheets readback object")
    row, gid = proof.get("row"), proof.get("sheet_id")
    if (proof.get("spreadsheet_id") != sheet or proof.get("sheet_name") != name
            or type(gid) is not int or gid < 0 or type(row) is not int or row < 2
            or proof.get("values") != values or type(proof.get("matching_rows")) is not int
            or proof["matching_rows"] != 1):
        raise ValueError("Readback must match the configured sheet and one exact five-cell row")
    for channel in IDENTITIES:
        hits = proof.get(channel + "_rows")
        if hits != [row] or type(hits[0]) is not int:
            raise ValueError(f"Expected a unique {channel} permalink in row {row}")
    last_post = max(parse_time(r["verified_at"]) for r in manifest["channels"].values())
    observed_at = parse_time(proof.get("observed_at", verified_at))
    if not last_post <= observed_at <= parse_time(verified_at):
        raise ValueError("Sheet verification must follow both post verifications")
    url = f"https://docs.google.com/spreadsheets/d/{sheet}/edit#gid={gid}&range=A{row}:E{row}"
    return {"status": "reported", "url": url, "row": row, "spreadsheet_id": sheet,
            "sheet_name": name, "sheet_id": gid, "values": values,
            "verified_at": verified_at, "evidence": str(path)}


def validate_completion(manifest, manifest_path=None):
    record = manifest.get("reporting", {}).get("google_sheet", {})
    if record.get("status") != "reported":
        raise ValueError("Google Sheets reporting pending. Do not resubmit published posts.")
    checked = verified_sheet(manifest, record.get("evidence"), record.get("verified_at"), manifest_path)
    if any(record.get(key) != value for key, value in checked.items()):
        raise ValueError("Google Sheets record disagrees with the readback")
    row = checked["values"]
    return {"status": "complete", "facebook": row[3], "linkedin": row[4],
            "verified_at_shanghai": row[1], "website": "not_applicable",
            "google_sheet": {k: checked[k] for k in ("status", "url", "row")}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest")
    parser.add_argument("--row-only", action="store_true")
    args = parser.parse_args()
    data = load_manifest(args.manifest)
    result = expected_row(data) if args.row_only else validate_completion(data, args.manifest)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError) as exc:
        sys.exit(f"error: {exc}")
