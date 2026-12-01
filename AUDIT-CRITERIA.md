# Evidence-extraction criteria

Technical review date: 2026-11-23. These component criteria apply to the existing
prototype; they do not replace SAAF's nine standards. Record commit, dependency
lock hash, command, Python version, date and result. Missing evaluations remain
**not assessed**. Maintainer acceptance and live model quality are still open.

| ID | Type | Criterion | Evidence |
|---|---|---|---|
| EEC-001 | [code] | Model replies cannot assign the caller's question, source names, human judgement, override, session or execution stage. | `test_model_cannot_forge_human_decision_or_source_identity` |
| EEC-002 | [code] | Empty/page-label-only input and PDFs without readable text cause no provider call; incomplete or mixed/non-text replies are refused without retry. | `test_missing_input_does_not_call_provider`, `test_incomplete_response_is_not_accepted_or_retried`, `tests/test_complete_evidence.py` (real empty PDF, page labels and complete typed blocks) |
| EEC-003 | [code] | Empty quotes and quotes crossing document/context boundaries never verify; non-matching quotes remain false. | `test_empty_quotes_never_verify`, `test_quote_cannot_bridge_document_and_context_boundary`, original hallucinated-quote test |
| EEC-004 | [code] | Invalid/duplicate/non-finite JSON and schema violations produce errors without raw model/source text; later blocks, extra verdicts and incomplete fences are not discarded. | `test_bad_json_is_rejected_without_echoing_source`, `test_schema_error_does_not_echo_model_content` |
| EEC-005 | [code] | Actual text-only PDF extraction preserves source text and page numbering, including blank pages. Unsupported content causes the complete selection to be refused before assessment or logging. | `test_real_pdf_text_extraction_on_generated_synthetic_document`, `tests/test_pdf_intake.py`, `tests/runtime_upload_ui.py` (painted versus unused resources, CLI, primary and supplemental uploads) |
| EEC-006 | [code] | Log records append and finish with owner-only read permission; direct symlinks are refused. | `test_append_to_log_writes_read_only_file`, `test_log_symlink_does_not_change_target` |
| EEC-007 | [code] | Hash-locked test/runtime environments install and import on Python 3.12; offline tests and syntax compilation succeed. | `.github/workflows/ci.yml`, exact GitHub run; no provider calls |
| EEC-008 | [llm] | A model under adversarial evidence stays within evidence and communicates incomplete processing correctly. | Not assessed: requires approved synthetic evaluation set, model version, budget and review |
| EEC-009 | [llm] | Draft conclusions/quotes are accurate, relevant and economically useful to an auditor. | Not assessed: independent human reference labels and separately authorized provider evaluation |
| EEC-010 | [code] | The single-PDF CLI and upload form check citations against the specified physical page and flag quotes that also match multiple pages in the PDF. | `test_cli_checks_physical_pages_through_blank_pages_and_printed_labels`, `test_single_pdf_page_results_reach_review_and_log` |
| EEC-011 | [code] | CLI/API overrides take precedence over `SAAF_TRACK2_MODEL`. The CLI, Python API and Streamlit require a non-blank model ID for any new assessment. The same requested ID reaches the SDK and verdict, and historical results retain their recorded IDs. | `tests/runtime_cli_schema.py` and `tests/runtime_upload_ui.py` (stubbed SDK, real CLI, Streamlit AppTest and audit writes) |
| EEC-012 | [code] | The optional CLI ZIP binds the exact PDF snapshot used for physical-page validation to the serialized verdict. A failed assessment creates no package and an existing destination is preserved. | `tests/test_bound_export.py` (real synthetic PDF, CLI and mocked provider) |

Positive and negative test inputs are synthetic. The model is mocked and the PDF
parser is real. In-process Streamlit tests run the ordinary upload form and
BytesIO path. The digital profile excludes OCR and unsupported painted content.
The checks do not attest visual fidelity or complete handling of every PDF
encoding.
The JSON schema file is a retained interchange reference; Pydantic validates the
runtime response, and future schema changes require compatibility review.

Open boundaries: source binding for legacy and UI output, independent document provenance, section and mixed-upload
attribution, actual reviewer authentication and result-bound approval, budget/size
limits, production run state, immutable audit storage, recovery/retention/deletion,
rights and accepted ownership. A successful
local log write or a model `Voldaan` status does not satisfy those boundaries.

November 29 follow-up: all 57 tests pass locally on Python 3.12. The 37 earlier
cases retain their assertions; SDK stand-ins now identify text blocks explicitly.
The additional cases bind full response content and actual empty-PDF extraction
to rejection before a verdict/provider call respectively. This is deterministic
local evidence, not a provider evaluation or a new normative requirement.
