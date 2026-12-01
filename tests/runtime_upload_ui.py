"""Exercise the normal Streamlit upload form with real, generated PDFs."""
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from compliance_qa import ComplianceVerdict
from synthetic_pdf import intake_pdf, policy_pdf


APP = Path(__file__).resolve().parents[1] / "compliance_qa_app.py"


class UploadSessionTest(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        directory = patch.object(tempfile, "tempdir", self.scratch.name)
        directory.start()
        self.addCleanup(directory.stop)

        self.sources = []
        def assess(text, question, **kwargs):
            self.sources.append(text)
            return ComplianceVerdict(question=question, status="Geen antwoord",
                                     confidence=0, ai_reasoning="Synthetic draft")
        ask = patch("compliance_qa.ask", side_effect=assess)
        log = patch("compliance_qa.append_to_log", return_value=Path(self.scratch.name)/"test-log")
        model = patch.dict(os.environ, {"SAAF_TRACK2_MODEL": "synthetic-ui-model"})
        model.start()
        ask.start()
        self.log = log.start()
        self.addCleanup(ask.stop)
        self.addCleanup(log.stop)
        self.addCleanup(model.stop)
        self.app = AppTest.from_file(str(APP)).run()
        self.app.text_area(key="question_input").input("Which clause applies?").run()
        self.original = policy_pdf("Synthetic clause A")
        self.replacement = policy_pdf("Synthetic clause B")
        self.assertEqual(len(self.original), len(self.replacement))

    def select(self, documents):
        self.app.sidebar.file_uploader[0].set_value(documents).run()
        self.assertFalse(self.app.exception)

    def start(self):
        return self.app.sidebar.button[0]

    def load_review(self):
        self.select([("policy.pdf", self.original, "application/pdf")])
        self.start().click().run()
        self.assertIsNotNone(self.app.session_state.verdict)
        self.assertIn("clause A", self.sources[-1])

    def test_same_name_and_size_replace_the_reviewed_document(self):
        self.load_review()
        self.select([("policy.pdf", self.replacement, "application/pdf")])
        self.assertIsNone(self.app.session_state.verdict)
        self.start().click().run()
        self.assertIn("clause B", self.sources[-1])
        self.assertNotIn("clause A", self.sources[-1])

    def test_changed_selection_resets_review_fields_but_stable_input_keeps_them(self):
        self.load_review()
        extra = next(t for t in self.app.text_area if t.key.startswith("additional_info_text_input"))
        judgement = next(t for t in self.app.text_area if t.key.startswith("judgement_input"))
        extra.input("Only applies to clause A")
        judgement.input("Review of clause A").run()
        self.assertIsNotNone(self.app.session_state.verdict)
        self.assertEqual(next(t for t in self.app.text_area if t.key.startswith("judgement_input")).value,
                         "Review of clause A")
        self.select([("policy.pdf", self.replacement, "application/pdf")])
        self.start().click().run()
        for prefix in ("additional_info_text_input", "judgement_input"):
            field = next(t for t in self.app.text_area if t.key.startswith(prefix))
            self.assertEqual(field.value, "")
        self.assertEqual(len(self.sources), 2)

    def test_reordering_a_batch_changes_the_source_order(self):
        a = ("a.pdf", self.original, "application/pdf")
        b = ("b.pdf", self.replacement, "application/pdf")
        self.select([a, b])
        self.start().click().run()
        self.assertEqual(self.app.session_state.verdict.documents, ["a.pdf", "b.pdf"])
        self.select([b, a])
        self.assertIsNone(self.app.session_state.verdict)
        self.start().click().run()
        self.assertEqual(self.app.session_state.verdict.documents, ["b.pdf", "a.pdf"])
        self.assertLess(self.sources[-1].index("clause B"), self.sources[-1].index("clause A"))

    def test_removing_all_files_clears_the_previous_review(self):
        self.load_review()
        self.select(None)
        self.assertTrue(self.start().disabled)
        self.assertIsNone(self.app.session_state.verdict)
        self.assertFalse(self.app.session_state.combined_text)
        self.assertFalse(self.app.session_state.document_names)
        self.assertEqual(len(self.sources), 1)

    def test_partial_replacement_and_failed_extra_document(self):
        self.load_review()
        next(u for u in self.app.file_uploader if u.key and u.key.startswith("extra_files_uploader")).set_value(("bad.pdf", b"unreadable", "application/pdf")).run()
        next(b for b in self.app.button if "herbeoordeel" in b.label).click().run()
        self.assertFalse(self.app.exception)
        self.assertTrue(self.app.error)
        self.assertEqual(len(self.sources), 1)
        self.select([("ok.pdf", self.replacement, "application/pdf"),
                     ("bad.pdf", b"unreadable", "application/pdf")])
        self.assertTrue(self.start().disabled)
        self.assertIsNone(self.app.session_state.verdict)
        self.assertTrue(self.app.error)
        self.assertFalse(self.app.session_state.combined_text)
        self.assertEqual(len(self.sources), 1)
        self.select([("ok.pdf", self.replacement, "application/pdf")])
        self.assertFalse(self.start().disabled)
        self.assertIn("clause B", self.app.session_state.combined_text)

    def test_success_and_parser_failure_leave_no_upload_on_disk(self):
        self.select([("ok.pdf", self.original, "application/pdf")])
        self.assertFalse(list(Path(self.scratch.name).rglob("*.pdf")))
        self.select([("bad.pdf", b"unreadable", "application/pdf")])
        self.assertFalse(list(Path(self.scratch.name).rglob("*.pdf")))

    def test_mixed_pdf_batch_cannot_create_a_partial_review(self):
        self.load_review()
        self.select([("policy.pdf", self.original, "application/pdf"),
                     ("scan.pdf", intake_pdf("image-page"), "application/pdf")])
        self.assertTrue(self.start().disabled)
        self.assertIsNone(self.app.session_state.verdict)
        self.assertFalse(self.app.session_state.combined_text)
        self.assertTrue(self.app.error)
        self.assertEqual(len(self.sources), 1)
        self.assertEqual(self.log.call_count, 1)

    def test_unsupported_supplement_cannot_create_a_second_review(self):
        self.load_review()
        extra = next(u for u in self.app.file_uploader if u.key and u.key.startswith("extra_files_uploader"))
        extra.set_value(("pattern.pdf", intake_pdf("pattern"), "application/pdf")).run()
        next(b for b in self.app.button if "herbeoordeel" in b.label).click().run()
        self.assertFalse(self.app.exception)
        self.assertTrue(self.app.error)
        self.assertEqual(len(self.sources), 1)
        self.assertEqual(self.log.call_count, 1)
        self.assertIsNotNone(self.app.session_state.verdict)

    def test_valid_text_with_blank_middle_page_keeps_numbering(self):
        self.select([("text.pdf", intake_pdf("empty-middle"), "application/pdf")])
        self.assertFalse(self.start().disabled)
        self.start().click().run()
        self.assertEqual(self.log.call_count, 1)
        self.assertIn("[Page 1]\nControl A\n\n[Page 2]\n\n\n[Page 3]\nControl B", self.sources[0])


class PageEvidenceDisplayTest(unittest.TestCase):
    def test_single_pdf_page_results_reach_review_and_log(self):
        response = {
            "status": "Voldaan",
            "confidence": 95,
            "ai_reasoning": "Synthetic draft",
            "evidence": [
                {"exact_quote": "Control B", "page": 3},
                {"exact_quote": "Control B", "page": 2, "verified": True, "page_verified": True},
                {"exact_quote": "Shared words", "page": 3},
            ],
        }
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(os.environ, {"SAAF_TRACK2_MODEL": "Synthetic-UI:v2"}, clear=True),
            patch("compliance_qa.DEFAULT_LOG_PATH", Path(directory) / "audit.jsonl") as log,
            patch("anthropic.Anthropic") as sdk,
        ):
            sdk.return_value.messages.create.side_effect = lambda **kwargs: SimpleNamespace(
                stop_reason="end_turn",
                content=[SimpleNamespace(type="text", text=json.dumps(response))],
            )
            app = AppTest.from_file(str(APP)).run()
            app.text_area(key="question_input").input("Which clause applies?").run()
            app.sidebar.file_uploader[0].set_value(
                [("policy.pdf", intake_pdf("page-reference"), "application/pdf")],
            ).run()
            app.sidebar.button[0].click().run()
            self.assertFalse(app.exception)
            labels = [element.value for element in app.markdown]
            self.assertIn("**📄 Pagina 3** · fysieke pagina geverifieerd", labels)
            self.assertIn("**📄 Pagina 2** · ⚠️ citaat niet gevonden op opgegeven pagina", labels)
            self.assertIn(
                "**📄 Pagina 3** · fysieke pagina geverifieerd · citaat op meerdere fysieke pagina’s",
                labels,
            )

            response["evidence"].append({"exact_quote": "Auditor note", "page": 0, "page_verified": True})
            next(t for t in app.text_area if t.key.startswith("additional_info_text_input")).input(
                "Auditor note",
            ).run()
            next(b for b in app.button if "herbeoordeel" in b.label).click().run()
            self.assertFalse(app.exception)

            next(u for u in app.file_uploader if u.key and u.key.startswith("extra_files_uploader")).set_value(
                ("supplement.pdf", policy_pdf("Synthetic supplement"), "application/pdf"),
            ).run()
            next(b for b in app.button if "herbeoordeel" in b.label).click().run()
            self.assertFalse(app.exception)
            self.assertIn("**📄 Pagina 3** · paginaverwijzing ongecontroleerd",
                          [element.value for element in app.markdown])

            verdicts = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(
                [[(q["verified"], q["page_verified"]) for q in verdict["evidence"]] for verdict in verdicts],
                [[(True, True), (True, False), (True, True)],
                 [(True, True), (True, False), (True, True), (True, None)],
                 [(True, None), (True, None), (True, None), (True, None)]],
            )
            self.assertTrue(verdicts[0]["evidence"][2]["quote_on_multiple_pages"])
            self.assertIsNone(verdicts[2]["evidence"][2]["quote_on_multiple_pages"])
            self.assertEqual([v["model"] for v in verdicts], ["Synthetic-UI:v2"] * 3)
            self.assertEqual(
                [c.kwargs["model"] for c in sdk.return_value.messages.create.call_args_list],
                ["Synthetic-UI:v2"] * 3,
            )

    def test_missing_model_stops_new_assessments_and_keeps_existing_review(self):
        response = {
            "status": "Voldaan", "confidence": 95, "ai_reasoning": "Synthetic draft",
        }
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(os.environ, {}, clear=True),
            patch("compliance_qa.DEFAULT_LOG_PATH", Path(directory) / "audit.jsonl") as log,
            patch("anthropic.Anthropic") as sdk,
        ):
            sdk.return_value.messages.create.return_value = SimpleNamespace(
                stop_reason="end_turn",
                content=[SimpleNamespace(type="text", text=json.dumps(response))],
            )
            app = AppTest.from_file(str(APP)).run()
            app.text_area(key="question_input").input("Which clause applies?").run()
            app.sidebar.file_uploader[0].set_value(
                [("policy.pdf", policy_pdf("Synthetic clause"), "application/pdf")],
            ).run()
            self.assertFalse(app.exception)
            self.assertTrue(app.sidebar.button[0].disabled)
            self.assertIn("Geen beoordeling uitgevoerd.", app.sidebar.error[0].value)
            self.assertIn("SAAF_TRACK2_MODEL", app.sidebar.error[0].value)
            self.assertFalse(log.exists())
            sdk.assert_not_called()

            model = "claude-sonnet-4-5"
            os.environ["SAAF_TRACK2_MODEL"] = model
            app.run().sidebar.button[0].click().run()
            self.assertEqual(app.session_state.verdict.model, model)
            initial_log = log.read_bytes()

            os.environ["SAAF_TRACK2_MODEL"] = " \t"
            next(t for t in app.text_area if t.key.startswith("additional_info_text_input")).input(
                "Synthetic auditor context",
            ).run()
            reevaluate = next(b for b in app.button if "herbeoordeel" in b.label)
            self.assertTrue(reevaluate.disabled)
            self.assertIn("Geen beoordeling uitgevoerd.", app.sidebar.error[0].value)
            self.assertEqual(app.session_state.verdict.model, model)
            self.assertEqual(log.read_bytes(), initial_log)
            sdk.assert_called_once_with(max_retries=0, timeout=60.0)
            sdk.return_value.messages.create.assert_called_once()

            next(b for b in app.button if "Accepteer" in b.label).click().run()
            verdicts = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([v["log_stage"] for v in verdicts], ["initial_ai", "auditor_accepted"])
            self.assertEqual([v["model"] for v in verdicts], [model, model])
            sdk.assert_called_once_with(max_retries=0, timeout=60.0)
