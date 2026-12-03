"""Assess a reviewed restore-test record from two approved export snapshots."""
import argparse
import csv
from datetime import date
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import stat
import sys


BACKUP_COLUMNS = ("job_id", "system_id", "finished_on", "result")
RESTORE_COLUMNS = ("test_id", "job_id", "system_id", "finished_on", "result")
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}")
SHA256 = re.compile(r"[a-f0-9]{64}")
MAX_EXPORT_BYTES = 2_000_000


def identifier(value, name):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError(f"Invalid {name}")
    return value


def observed_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Invalid evidence date")
    return date.fromisoformat(value)


def exact_fields(row, fields, label):
    if not isinstance(row, dict) or set(row) != set(fields):
        raise ValueError(f"Invalid {label} fields")
    return row


def unique_json(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return row


def read_bound(path, digest):
    if not isinstance(digest, str) or not SHA256.fullmatch(digest):
        raise ValueError("Invalid expected source digest")
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("Expected an available regular export file")
        raw = stream.read(MAX_EXPORT_BYTES + 1)
    if len(raw) > MAX_EXPORT_BYTES or sha256(raw).hexdigest() != digest:
        raise ValueError("Export bytes differ from the approved snapshot")
    return raw.decode("utf-8")


def index_export(path, digest, columns):
    rows = csv.DictReader(io.StringIO(read_bound(path, digest), newline=""), strict=True)
    if rows.fieldnames != list(columns):
        raise ValueError("Export columns differ from the accepted contract")
    records = {}
    for row in rows:
        key = identifier(row[columns[0]], columns[0])
        identifier(row["system_id"], "system_id")
        if None in row or key in records or row["result"] not in {"passed", "failed"}:
            raise ValueError("Duplicate or malformed export row")
        if columns[0] != "job_id":
            identifier(row["job_id"], "job_id")
        records[key] = dict(row, finished_on=observed_date(row["finished_on"]))
    return records


def evaluate(scope_path, scope_digest, backup_path, restore_path):
    try:
        scope_data = json.loads(read_bound(scope_path, scope_digest), object_pairs_hook=unique_json)
    except RecursionError as error:
        raise ValueError("Invalid review scope nesting") from error
    scope = exact_fields(scope_data,
                         ("format", "system_id", "as_of", "restore_cadence_days", "policy_reference",
                          "backup_sha256", "restore_sha256", "review"), "review scope")
    if scope["format"] != "saaf.restore-evidence-scope/v1":
        raise ValueError("Unsupported review scope")
    system = identifier(scope["system_id"], "system_id")
    end = observed_date(scope["as_of"])
    cadence = scope["restore_cadence_days"]
    if type(cadence) is not int or not 0 < cadence <= 3660:
        raise ValueError("Invalid confirmed restore cadence")
    identifier(scope["policy_reference"], "policy_reference")
    review = scope["review"]
    if review is not None:
        exact_fields(review, ("test_id", "backup_sha256", "restore_sha256", "decision", "review_reference"), "review")
        identifier(review["test_id"], "reviewed test")
        identifier(review["review_reference"], "review_reference")
        if (review["restore_sha256"] != scope["restore_sha256"] or review["backup_sha256"] != scope["backup_sha256"]
                or review["decision"] not in ("accepted", "rejected")):
            raise ValueError("Review does not identify both exact exports and the decision")

    backups = index_export(backup_path, scope["backup_sha256"], BACKUP_COLUMNS)
    restores = index_export(restore_path, scope["restore_sha256"], RESTORE_COLUMNS)
    for item in restores.values():
        backup = backups.get(item["job_id"])
        if backup is None or backup["system_id"] != item["system_id"] or backup["finished_on"] > item["finished_on"]:
            raise ValueError("Restore test lacks a backup for the same system on or before its date")
    if review is not None and (review["test_id"] not in restores or restores[review["test_id"]]["system_id"] != system):
        raise ValueError("Reviewed restore test is unavailable in the approved system scope")

    in_scope = sorted((item for item in restores.values() if item["system_id"] == system),
                      key=lambda item: (item["finished_on"], item["test_id"]))
    cutoff = date.fromordinal(max(1, end.toordinal() - cadence))
    current = [item for item in in_scope if cutoff <= item["finished_on"] <= end]
    latest = current[-1] if current else None
    if latest is None:
        reason = "no_test_in_cadence" if in_scope else "no_test_in_export"
    elif len(current) > 1 and current[-2]["finished_on"] == latest["finished_on"]:
        reason = "test_order_ambiguous"
        latest = None
    elif latest["result"] != "passed" or backups[latest["job_id"]]["result"] != "passed":
        reason = "test_or_backup_failed"
    elif review is None or review["test_id"] != latest["test_id"] or review["decision"] != "accepted":
        reason = "test_not_accepted"
    else:
        reason = "reviewed_test_in_cadence"

    return {
        "format": "saaf.restore-evidence-result/v1",
        "system_id": system,
        "as_of": end.isoformat(),
        "restore_cadence_days": cadence,
        "policy_reference": scope["policy_reference"],
        "status": "supports_review" if reason == "reviewed_test_in_cadence" else "review_required",
        "reason": reason,
        "successful_backup_count": sum(row["system_id"] == system and row["result"] == "passed" and
                                       row["finished_on"] <= end for row in backups.values()),
        "restore_tests_in_cadence": len(current),
        "restore_test": None if latest is None else {
            "test_id": latest["test_id"], "backup_job_id": latest["job_id"],
            "finished_on": latest["finished_on"].isoformat(), "result": latest["result"],
        },
        "review_reference": review["review_reference"] if reason == "reviewed_test_in_cadence" else None,
        "sources_sha256": {"scope": scope_digest, "backups": scope["backup_sha256"], "restores": scope["restore_sha256"]},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", type=Path, required=True)
    parser.add_argument("--scope-sha256", required=True)
    parser.add_argument("--backups", type=Path, required=True)
    parser.add_argument("--restores", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = evaluate(args.scope, args.scope_sha256, args.backups, args.restores)
    except (ValueError, OSError, csv.Error) as error:
        print(str(error), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] == "supports_review" else 1


if __name__ == "__main__":
    sys.exit(main())
