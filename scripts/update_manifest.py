#!/usr/bin/env python3
"""Track CAYAMA posts locally. This module makes no requests to social platforms."""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse, parse_qs

IDENTITIES = {"facebook": "cayamahair", "linkedin": "144286659"}


def load_manifest(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if (data.get("skill") != "lanke-social-publisher"
            or data.get("mode") not in {"dry-run", "live"}
            or set(data.get("channels", {})) != set(IDENTITIES)
            or any(data["channels"][k].get("identity_id") != v for k, v in IDENTITIES.items())):
        raise ValueError("Expected a CAYAMA two-channel manifest with the correct identities")
    return data


def write_manifest(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     prefix=f".{path.name}.", delete=False) as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        temp = stream.name
    os.replace(temp, path)


def validate_post_url(channel, value):
    p = urlparse(value or "")
    if p.scheme != "https" or p.netloc != f"www.{channel}.com" or p.params or p.fragment:
        raise ValueError("Use the exact public HTTPS platform hostname and post URL")
    query = parse_qs(p.query, keep_blank_values=True)
    if channel == "facebook":
        valid = re.fullmatch(r"/cayamahair/posts/(?:pfbid[A-Za-z0-9]+|[0-9]+)/?", p.path, re.I)
        if "id" in query and query["id"] != [IDENTITIES[channel]]:
            raise ValueError("Unexpected Facebook identity")
    elif channel == "linkedin":
        valid = re.fullmatch(r"/feed/update/urn:li:(?:activity|share):[0-9]+/?|/posts/[^/]+-activity-[0-9]+-[^/]+/?", p.path)
        if "actorCompanyId" in query and query["actorCompanyId"] != [IDENTITIES[channel]]:
            raise ValueError("Wrong LinkedIn company")
    else:
        raise ValueError("Unknown channel")
    if not valid:
        raise ValueError("Expected a verified public post permalink")
    return value


def parse_time(value):
    if not isinstance(value, str):
        raise ValueError("Timestamp is required")
    stamp = datetime.fromisoformat(value.removesuffix("Z") + ("+00:00" if value.endswith("Z") else ""))
    if stamp.tzinfo is None:
        raise ValueError("Timestamp requires a time zone")
    return stamp


def read_evidence(path, channel, url, started_at, verified_at):
    proof = json.loads(Path(path).read_text(encoding="utf-8"))
    if (proof.get("identity_id") != IDENTITIES[channel] or proof.get("url") != url
            or "".join(proof.get("author", "").lower().split()) != "cayamahair" or not proof.get("observed_at")
            or proof.get("copy_matched") is not True or proof.get("image_matched") is not True):
        raise ValueError("Public post evidence must confirm publisher, URL, text and image")
    if not isinstance(proof.get("disclosure"), str) or not proof["disclosure"].strip():
        raise ValueError("Record disclosure controls, including if none were displayed")
    if not parse_time(started_at) <= parse_time(proof["observed_at"]) <= parse_time(verified_at):
        raise ValueError("Observation time must fall between submission and verification")
    return proof


def update_reporting(path, data, status, now, evidence, error):
    """Write only local audit state under the caller's manifest lock."""
    from validate_completion import expected_row, validate_completion, verified_sheet
    reporting = data.setdefault("reporting", {})
    old = reporting.get("google_sheet", {})
    if status == "reported" and not error:
        record = verified_sheet(data, evidence, now, path)
    elif status == "blocked" and error and not evidence:
        expected_row(data)
        record = {"status": "blocked", "error": str(error)[:2000]}
    else:
        raise ValueError("Sheet reporting needs --status reported --evidence or --status blocked --error")
    if old.get("status") == "reported":
        validate_completion(data, path)
        if record.get("url") != old["url"]:
            raise ValueError("Preserve the previously verified Google Sheets row")
        return data
    record["updated_at"] = now
    reporting["google_sheet"] = record
    data.setdefault("history", []).append({"channel": "google_sheet", **record})
    data["updated_at"] = now
    write_manifest(path, data)
    return data


def update_manifest(path, channel, status, *, url=None, error=None, submission_started=False,
                    evidence=None, identity_id=None):
    path = Path(path).resolve()
    with (path.parent / ".publish.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = load_manifest(path)
        now = datetime.now(timezone.utc).isoformat()
        if channel == "google_sheet":
            if submission_started or identity_id or url:
                raise ValueError("Sheet reporting does not submit a post or accept a manual URL")
            return update_reporting(path, data, status, now, evidence, error)
        old = data["channels"][channel]
        if old["status"] == "published":
            raise ValueError("Already verified. Skip this channel.")
        record = {**old, "status": status, "updated_at": now}
        if submission_started or status == "published":
            if data["mode"] != "live":
                raise ValueError("Dry runs cannot record submissions or live results")
            if channel == "linkedin" and data["channels"]["facebook"]["status"] != "published":
                raise ValueError("Verify Facebook before LinkedIn")
        if submission_started:
            if status != "pending" or old.get("submission_started_at"):
                raise ValueError("Already attempted or invalid submission. Reconcile before proceeding.")
            from validate_campaign import validate_campaign
            validation = validate_campaign(data, submitting=channel)
            audit = validation["disclosure_review"][channel]
            record["disclosure_review"] = {k: audit[k] for k in ("status", "basis", "preview")}
            record["submission_started_at"] = now
            data.setdefault("publishing_started_at", now)
        elif status == "published":
            if not old.get("submission_started_at") or identity_id != IDENTITIES[channel]:
                raise ValueError("Submission marker and verified publisher are required")
            validate_post_url(channel, url)
            if not evidence:
                raise ValueError("Save verified public evidence first")
            read_evidence(evidence, channel, url, old["submission_started_at"], now)
            record.update(url=url, evidence=str(Path(evidence).resolve()), verified_at=now)
            record.pop("error", None)
        elif status in {"blocked", "failed"} and error:
            record["error"] = str(error)[:2000]
        else:
            raise ValueError("Provide a failure reason, a submission marker, or a verified outcome")
        data["channels"][channel] = record
        data.setdefault("history", []).append({"channel": channel, **record})
        states = {v["status"] for v in data["channels"].values()}
        data["status"] = ("published" if states == {"published"} else "partial" if "published" in states
                          else "blocked" if "blocked" in states else "failed" if "failed" in states else "pending")
        data["updated_at"] = now
        write_manifest(path, data)
        return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--channel", choices=[*IDENTITIES, "google_sheet"], required=True)
    parser.add_argument("--status", choices=["pending", "published", "failed", "blocked", "reported"], required=True)
    for key in ["url", "error", "evidence", "identity-id"]:
        parser.add_argument("--" + key)
    parser.add_argument("--submission-started", action="store_true")
    args = vars(parser.parse_args())
    result = update_manifest(args.pop("manifest"), **args)
    output = {"status": result["status"]}
    if args["channel"] == "google_sheet":
        output["google_sheet"] = result["reporting"]["google_sheet"]["status"]
    print(json.dumps(output))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, RuntimeError) as exc:
        sys.exit(f"error: {exc}")
