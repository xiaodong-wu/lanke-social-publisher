#!/usr/bin/env python3
"""Verify both posts, optionally print a stable, local-only five-cell audit row."""
import argparse
import json
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from update_manifest import IDENTITIES, load_manifest, read_evidence, validate_post_url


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
        read_evidence(record["evidence"], channel, url)
        timestamp = datetime.fromisoformat(record["verified_at"])
        if timestamp.tzinfo is None:
            raise ValueError("Missing time zone")
        times.append(timestamp)
        urls.append(url)
    stamp = max(times).astimezone(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M:%S")
    return ["cayamahair.com", stamp, "不适用（仅社媒）", *urls]


def validate_completion(manifest):
    row = expected_row(manifest)
    if manifest["status"] != "published":
        raise ValueError("Both channels need verified posts")
    return {"status": "complete", "facebook": row[3], "linkedin": row[4],
            "verified_at_shanghai": row[1], "website": "not_applicable"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest")
    parser.add_argument("--row-only", action="store_true")
    args = parser.parse_args()
    data = load_manifest(args.manifest)
    result = expected_row(data) if args.row_only else validate_completion(data)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError) as exc:
        sys.exit(f"error: {exc}")
