"""Exercise the local export boundary using fictional identifiers and dates."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from restore_evidence import evaluate


ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC_SCOPE_SHA256 = "db996a05b7771b2df13a8a0e2de7343a29d953b38f8c71af1830a606c11c9a42"


BACKUPS = "job_id,system_id,finished_on,result\nJOB-1,DEMO-A,2026-11-01,passed\n"
HEADER = "test_id,job_id,system_id,finished_on,result\n"
TEST = "RESTORE-1,JOB-1,DEMO-A,2026-11-05,passed\n"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


class RestoreEvidenceTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.scope = self.root / "scope.json"
        self.backups = self.root / "backups.csv"
        self.restores = self.root / "restores.csv"

    def export(self, restores=TEST, backups=BACKUPS, reviewed="RESTORE-1", decision="accepted", **scope_changes):
        self.backups.write_text(backups, encoding="utf-8")
        self.restores.write_text(HEADER + restores, encoding="utf-8")
        scope = {
            "format": "saaf.restore-evidence-scope/v1",
            "system_id": "DEMO-A",
            "as_of": "2026-11-30",
            "restore_cadence_days": 30,
            "policy_reference": "synthetic-policy:restore-1",
            "backup_sha256": digest(self.backups),
            "restore_sha256": digest(self.restores),
            "review": None,
        }
        if reviewed is not None:
            scope["review"] = {
                "test_id": reviewed, "decision": decision, "review_reference": "synthetic-review:1",
                "backup_sha256": scope["backup_sha256"], "restore_sha256": scope["restore_sha256"],
            }
        self.scope.write_text(json.dumps({**scope, **scope_changes}), encoding="utf-8")
        return digest(self.scope)

    def result(self, selection):
        return evaluate(self.scope, selection, self.backups, self.restores)

    def cli(self, selection):
        return subprocess.run(
            [sys.executable, "-B", str(ROOT / "restore_evidence.py"),
             "--scope", str(self.scope), "--scope-sha256", selection,
             "--backups", str(self.backups), "--restores", str(self.restores)],
            capture_output=True, text=True, timeout=10, cwd=self.root,
            env={"PATH": os.defpath},
        )

    def test_documented_synthetic_exports_can_run_from_a_different_directory(self):
        fixture = ROOT / "tests/fixtures/restore-evidence"
        self.scope = fixture / "scope.json"
        self.backups = fixture / "backup.csv"
        self.restores = fixture / "restore.csv"
        run = self.cli(SYNTHETIC_SCOPE_SHA256)
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(run.stdout)
        self.assertEqual(result["status"], "supports_review")
        self.assertEqual(result["system_id"], "SYS-DEMO")
        self.assertEqual(result["sources_sha256"]["scope"], SYNTHETIC_SCOPE_SHA256)
        self.assertEqual(result["review_reference"], "fictional-review:TEST-A")

    def test_passed_backup_without_restore_remains_open(self):
        selection = self.export(restores="", reviewed=None)
        result = self.result(selection)
        self.assertEqual(result["successful_backup_count"], 1)
        self.assertEqual((result["status"], result["reason"]), ("review_required", "no_test_in_export"))
        self.assertIsNone(result["restore_test"])
        run = self.cli(selection)
        self.assertEqual(run.returncode, 1)
        self.assertEqual(json.loads(run.stdout), result)

    def test_reviewed_restore_supports_only_selected_system(self):
        additional_backup = "JOB-2,DEMO-B,2026-11-02,passed\n"
        additional_restore = "RESTORE-2,JOB-2,DEMO-B,2026-11-25,failed\n"
        selection = self.export(restores=TEST + additional_restore, backups=BACKUPS + additional_backup)
        result = self.result(selection)
        self.assertEqual((result["status"], result["reason"]), ("supports_review", "reviewed_test_in_cadence"))
        self.assertEqual(result["restore_test"]["backup_job_id"], "JOB-1")
        self.assertEqual(result["review_reference"], "synthetic-review:1")
        self.assertEqual(result["sources_sha256"]["scope"], selection)
        self.assertEqual(result["restore_tests_in_cadence"], 1)
        run = self.cli(selection)
        self.assertEqual(run.returncode, 0)
        self.assertEqual(json.loads(run.stdout), result)

    def test_restore_outside_cadence_or_as_of_is_not_current(self):
        for when, cadence in (("2026-11-04", 25), ("2026-12-01", 30)):
            with self.subTest(when=when, cadence=cadence):
                selection = self.export(restores=TEST.replace("2026-11-05", when), restore_cadence_days=cadence)
                self.assertEqual(self.result(selection)["reason"], "no_test_in_cadence")
        boundary = self.export(restore_cadence_days=25)
        self.assertEqual(self.result(boundary)["status"], "supports_review")

    def test_current_failed_backup_or_restore_cannot_support_review(self):
        for backups, restores in ((BACKUPS.replace(",passed", ",failed"), TEST),
                                  (BACKUPS, TEST.replace(",passed", ",failed"))):
            with self.subTest(backups=backups, restores=restores):
                result = self.result(self.export(backups=backups, restores=restores))
                self.assertEqual((result["status"], result["reason"]), ("review_required", "test_or_backup_failed"))

    def test_newer_failed_or_unreviewed_test_is_not_hidden(self):
        for status, reason in (("failed", "test_or_backup_failed"), ("passed", "test_not_accepted")):
            with self.subTest(status=status):
                latest = f"RESTORE-2,JOB-1,DEMO-A,2026-11-20,{status}\n"
                result = self.result(self.export(restores=TEST + latest))
                self.assertEqual(result["reason"], reason)
                self.assertEqual(result["restore_test"]["test_id"], "RESTORE-2")

    def test_missing_rejected_or_order_ambiguous_review_remains_open(self):
        for review in ({"reviewed": None}, {"decision": "rejected"}):
            self.assertEqual(self.result(self.export(**review))["reason"], "test_not_accepted")
        result = self.result(self.export(restores=TEST + TEST.replace("RESTORE-1", "RESTORE-2")))
        self.assertEqual(result["reason"], "test_order_ambiguous")
        self.assertIsNone(result["restore_test"])

    def test_wrong_system_missing_job_or_impossible_temporal_join_refused(self):
        alternatives = (TEST.replace("DEMO-A", "DEMO-B"), TEST.replace("JOB-1", "MISSING"),
                        TEST.replace("2026-11-05", "2026-10-30"))
        for restore in alternatives:
            with self.subTest(restore=restore), self.assertRaisesRegex(ValueError, "same system"):
                self.result(self.export(restores=restore))
        with self.assertRaisesRegex(ValueError, "approved system scope"):
            self.result(self.export(system_id="DEMO-C"))

    def test_duplicated_or_malformed_export_rows_refused(self):
        for restore in (TEST * 2, TEST.replace(",passed", ""), TEST.replace(",passed", ",passed,extra"),
                        TEST.replace("2026-11-05", "2026-11-31")):
            with self.subTest(restore=restore), self.assertRaises(ValueError):
                self.result(self.export(restores=restore))

    def test_same_name_replacement_or_crossed_review_digest_is_refused(self):
        selection = self.export()
        self.backups.write_text(BACKUPS.replace("2026-11-01", "2026-11-02"), encoding="utf-8")
        run = self.cli(selection)
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stdout, "")
        selection = self.export(review={
            "test_id": "RESTORE-1", "decision": "accepted", "review_reference": "synthetic-review:1",
            "backup_sha256": "0" * 64, "restore_sha256": "0" * 64,
        })
        with self.assertRaisesRegex(ValueError, "both exact exports"):
            self.result(selection)
        with self.assertRaisesRegex(ValueError, "approved snapshot"):
            self.result("0" * 64)

    def test_nonregular_and_symbolic_exports_refused_before_read(self):
        selection = self.export()
        original = self.root / "real-backups.csv"
        self.backups.rename(original)
        self.backups.symlink_to(original)
        with self.assertRaises(OSError):
            self.result(selection)
        self.backups.unlink()
        os.mkfifo(self.backups)
        run = self.cli(selection)
        self.assertEqual(run.returncode, 2)
        self.assertIn("regular export file", run.stderr)
        self.assertEqual(run.stdout, "")

    def test_deep_malformed_scope_has_the_distinct_refusal_exit(self):
        self.export()
        self.scope.write_text("[" * 1200 + "0" + "]" * 1200, encoding="utf-8")
        run = self.cli(digest(self.scope))
        self.assertEqual(run.returncode, 2)
        self.assertIn(run.stderr.strip(), {"Invalid review scope nesting", "Invalid review scope fields"})
        self.assertEqual(run.stdout, "")


if __name__ == "__main__":
    unittest.main()
