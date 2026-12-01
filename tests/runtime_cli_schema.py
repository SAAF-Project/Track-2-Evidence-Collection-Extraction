"""Verify the ordinary CLI verdict against its published JSON Schema."""

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from jsonschema import Draft202012Validator, FormatChecker

from synthetic_pdf import intake_pdf, policy_pdf


ROOT = Path(__file__).resolve().parents[1]


class CLIVerdictSchemaTest(unittest.TestCase):
    question = "What does this synthetic policy require?"

    def run_cli(self, pdf, evidence):
        proposal = json.dumps({
            "status": "Voldaan",
            "confidence": 95,
            "evidence": evidence,
            "ai_reasoning": "The synthetic policy states the requirement.",
        })
        client = Mock()
        client.messages.create.return_value = SimpleNamespace(
            stop_reason="end_turn", content=[SimpleNamespace(type="text", text=proposal)],
        )
        stdout = StringIO()
        cli = ROOT / "compliance_qa.py"
        with TemporaryDirectory() as directory:
            source = Path(directory) / "policy.pdf"
            source.write_bytes(pdf)
            log = Path(directory) / "audit.jsonl"
            with (
                patch.dict(os.environ, {"ANTHROPIC_API_KEY": "synthetic-only"}, clear=True),
                patch("anthropic.Anthropic", return_value=client),
                patch.object(sys, "argv", [str(cli), str(source), self.question, "--log", str(log)]),
                redirect_stdout(stdout),
                self.assertRaises(SystemExit) as exited,
            ):
                runpy.run_path(str(cli), run_name="__main__")
            self.assertEqual(exited.exception.code, 0)
            verdict = json.loads(stdout.getvalue())
            self.assertEqual(verdict, json.loads(log.read_text(encoding="utf-8")))

        client.messages.create.assert_called_once()
        request = client.messages.create.call_args.kwargs["messages"][0]["content"]
        schema = json.loads((ROOT / "schemas/compliance-qa-schema.json").read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        validator.validate(verdict)
        return verdict, request, validator

    def test_cli_writes_schema_valid_verdict_without_a_session_id(self):
        clause = "Synthetic policy requires approval."
        verdict, request, validator = self.run_cli(
            policy_pdf(clause), [{"exact_quote": clause, "page": 1}],
        )
        self.assertIn(f"[Page 1]\n{clause}", request)
        self.assertEqual(verdict["question"], self.question)
        self.assertTrue(verdict["evidence"][0]["verified"])
        self.assertTrue(verdict["evidence"][0]["page_verified"])
        self.assertIsNone(verdict["session_id"])
        validator.validate(dict(verdict, session_id="synthetic-session"))
        without_session_id = dict(verdict)
        del without_session_id["session_id"]
        validator.validate(without_session_id)
        for value in (True, 7, 1.5, ["synthetic-session"], {"id": "synthetic-session"}):
            with self.subTest(value=value):
                errors = list(validator.iter_errors(dict(verdict, session_id=value)))
                self.assertEqual([(list(error.path), error.validator) for error in errors],
                                 [(["session_id"], "type")])

    def test_cli_checks_physical_pages_through_blank_pages_and_printed_labels(self):
        verdict, request, validator = self.run_cli(intake_pdf("page-reference"), [
            {"exact_quote": "control   b", "page": 3, "page_verified": False},
            {"exact_quote": "Control B", "page": 1, "page_verified": True},
            {"exact_quote": "Control B", "page": 2},
            {"exact_quote": "Control B", "page": 4},
            {"exact_quote": "First page only", "page": 1},
            {"exact_quote": "First page only", "page": 3},
            {"exact_quote": "[Page 2]", "page": 2},
            {"exact_quote": "Shared words", "page": 3},
            {"exact_quote": "Shared words", "page": 2},
            {"exact_quote": "Missing text", "page": 1, "quote_on_multiple_pages": True},
        ])
        self.assertIn("[Page 2]\n\n\n[Page 3]\nControl B", request)
        self.assertIn("Control A\n[Page 3]\nFirst page only", request)
        self.assertEqual(
            [(quote["verified"], quote.get("page_verified"), quote.get("quote_on_multiple_pages"))
             for quote in verdict["evidence"]],
            [(True, True, False), (True, False, False), (True, False, False), (True, False, False),
             (True, True, False), (True, False, False), (True, False, False),
             (True, True, True), (True, False, True), (False, False, False)],
        )
        legacy_evidence = [
            {key: value for key, value in quote.items()
             if key not in {"page_verified", "quote_on_multiple_pages"}}
            for quote in verdict["evidence"]
        ]
        validator.validate(dict(verdict, evidence=legacy_evidence))
