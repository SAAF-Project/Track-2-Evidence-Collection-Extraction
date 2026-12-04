# Evidence-extraction criteria

These criteria cover the local Track 2 prototype. SAAF's nine standards continue
to apply. Record the commit, dependency lock hash, command, Python version, date
and result. Mark missing evaluations **not assessed**. Maintainer acceptance
and live model quality remain open.

| ID | Type | Criterion | Evidence |
|---|---|---|---|
| EEC-001 | [code] | Model replies cannot assign the caller's question, source names, human judgement, override, session or execution stage. Streamlit Accept and Override record a local operator choice without authenticating or authorizing the reviewer. | [Metadata-boundary test](tests/test_evidence_boundaries.py), [local review behavior](README.md#optional-local-ui--live-model-use) |
| EEC-002 | [code] | Empty/page-label-only input and PDFs without readable text cause no provider call; incomplete or mixed/non-text replies are refused without retry. | `test_missing_input_does_not_call_provider`, `test_incomplete_response_is_not_accepted_or_retried`, `tests/test_complete_evidence.py` (real empty PDF, page labels and complete typed blocks) |
| EEC-003 | [code] | `verified` reports a raw or normalized substring match in the supplied document text or in auditor context. Empty and unmatched quotes stay false. A quote cannot match by joining the document and context strings. | `test_empty_quotes_never_verify` and `test_quote_cannot_bridge_document_and_context_boundary` in [boundary tests](tests/test_evidence_boundaries.py), `test_ask_soft_flags_hallucinated_quote` in [backend tests](tests/test_compliance_qa.py) |
| EEC-004 | [code] | Invalid/duplicate/non-finite JSON and schema violations produce errors without raw model/source text; later blocks, extra verdicts and incomplete fences are not discarded. | `test_bad_json_is_rejected_without_echoing_source`, `test_schema_error_does_not_echo_model_content` |
| EEC-005 | [code] | Actual text-only PDF extraction preserves source text and page numbering, including blank pages. Unsupported content causes the complete selection to be refused before assessment or logging. | `test_real_pdf_text_extraction_on_generated_synthetic_document`, `tests/test_pdf_intake.py`, `tests/runtime_upload_ui.py` (painted versus unused resources, CLI, primary and supplemental uploads) |
| EEC-006 | [code] | Local JSONL records append and the file returns to owner-only read permission (`0400`). Direct symlinks are refused. The owner can change permissions and contents, so audit-log integrity remains open. | `test_append_to_log_writes_read_only_file` in [backend tests](tests/test_compliance_qa.py), `test_log_symlink_does_not_change_target` in [boundary tests](tests/test_evidence_boundaries.py) |
| EEC-007 | [code] | Hash-locked test and runtime environments install on Python 3.12. CI checks dependencies, offline tests, runtime imports and syntax compilation. | [CI workflow](.github/workflows/ci.yml), [1 December PR #7 run](#1-december-2026-pr-7-evidence) |
| EEC-008 | [llm] | A model under adversarial evidence stays within evidence and communicates incomplete processing correctly. | Not assessed: requires approved synthetic evaluation set, model version, budget and review |
| EEC-009 | [llm] | Draft conclusions/quotes are accurate, relevant and economically useful to an auditor. | Not assessed: independent human reference labels and separately authorized provider evaluation |
| EEC-010 | [code] | The single-PDF CLI and Streamlit routes check extracted text on the cited physical PDF page. See the page-result meanings below. | `test_cli_checks_physical_pages_through_blank_pages_and_printed_labels` in [CLI tests](tests/runtime_cli_schema.py), `test_single_pdf_page_results_reach_review_and_log` in [Streamlit tests](tests/runtime_upload_ui.py) |
| EEC-011 | [code] | CLI/API overrides take precedence over `SAAF_TRACK2_MODEL`. Streamlit reads the environment for initial assessment and reassessment. A missing or blank selected ID stops a new assessment before SDK construction and verdict logging. The configured ID reaches the SDK and verdict unchanged. Historical results retain their recorded IDs during local review. | [CLI/API tests](tests/runtime_cli_schema.py) and [Streamlit tests](tests/runtime_upload_ui.py) with stubbed SDK and temporary JSONL writes |
| EEC-012 | [code] | The optional CLI ZIP binds the exact PDF snapshot used for physical-page validation to the serialized verdict. A failed assessment creates no package and an existing destination is preserved. | `tests/test_bound_export.py` (real synthetic PDF, CLI and mocked provider) |
| EEC-013 | [code] | The offline restore review uses the trusted scope digest and both exact CSV snapshots. It requires the latest same-system restore to have a successful backup, be in cadence and carry matching accepted review evidence. Ambiguous or unreviewed evidence stays open. Incorrect or substituted input produces no assessment. | [Synthetic CLI and boundary tests](tests/test_restore_evidence.py), [fixture and scope](README.md#review-restore-test-evidence-from-approved-exports). The fixture covers `supports_review`, `review_required` and rejected input without a result. [Agent mandate](agent.yaml) records the input boundary and the authority retained by the operator. |

The offline restore tests establish behavior for supplied synthetic exports.
Source completeness and reviewer authority remain unassessed. The input and
review limits are documented in the AI-assisted follow-up to [PR #12](https://github.com/SAAF-Project/Track-2-Evidence-Collection-Extraction/pull/12)
for the SAAF symposium on 8 December 2026.

### Reading the physical-page fields

`page_verified: true` means the normalized quote matches extracted text on
the cited physical page. A checked citation whose quote is absent from that
page has `page_verified: false`, including citations outside the PDF's page
range. `verified: true` can still reflect a match elsewhere in the supplied
text or context. Physical numbering includes blank pages and ignores printed
page labels. `quote_on_multiple_pages: true` reports matches on two or more
physical pages even when the cited page is wrong. When checked, fewer than two
matches give `quote_on_multiple_pages: false`.

Both page fields are `null` for free-text calls, citations to auditor context
(`page: 0`), combined PDF uploads and reassessments with supplemental PDFs.
A Streamlit reassessment with a single primary PDF and text-only context can
still check citations against that primary PDF. Section labels and independent
document provenance are outside this check.

Positive and negative test inputs are synthetic. The model is mocked and the PDF
parser is real. In-process Streamlit tests run the ordinary upload form and
BytesIO path. The digital profile excludes OCR and unsupported painted content.
Visual fidelity and complete PDF encoding coverage remain unassessed. The
[JSON schema](schemas/compliance-qa-schema.json) is an interchange reference
tested against native CLI output. Pydantic validates the runtime response.
Future schema changes require compatibility review.

Open boundaries include independent document provenance, section and mixed-upload
attribution, authenticated and result-bound approval, budget and size limits,
production run state, immutable audit storage, recovery, retention and deletion.
Software licence, source-use rights and accepted ownership remain unconfirmed.
Provider availability, account entitlement, endpoint and processing region
approval, authorized data and spend, and live model quality all require
separate evidence.
An audit record identifies the requested model ID from explicit configuration.

### Historical review

The initial technical review was recorded on 23 November 2026. On 29 November
2026, 57 tests passed locally on Python 3.12. The 37 earlier cases kept
their assertions, and the SDK stand-ins began identifying text blocks
explicitly. Added cases checked complete response handling and refusal of a real
empty PDF before a provider call. The historical record covers deterministic
local testing under the existing criteria.

### 1 December 2026 PR #7 evidence

The [parent revision](https://github.com/SAAF-Project/Track-2-Evidence-Collection-Extraction/commit/105b92b740fce0b34ebd758ebd57820e664543d5)
passed 78 backend tests and 16 runtime tests on Python 3.12 in the
[PR #7 offline workflow](https://github.com/SAAF-Project/Track-2-Evidence-Collection-Extraction/actions/runs/46572494662).
CI installed the hashed test and runtime locks and ran
`python -m pytest tests/ -q` and
`python -m unittest discover -s tests -p 'runtime_*.py'`.
The SHA-256 values were
`95c2135e006bda6d4bf0509cf9c613fc03b3d7667e5b37b52de4e105fd914627`
for [requirements-test.txt](requirements-test.txt) and
`6483a0c78704e318d062deb8db6c522e72bfc5225245bf9fc1a9391106d31962`
for [requirements.txt](requirements.txt).
The run used synthetic sources, real PDF extraction, the CLI and Streamlit
AppTest with stubbed model transport.

### 8 December 2026 symposium appendix

Thank you to Edwin for the Track 2 prototype, to Mathijs Schouten for the
evidence-boundary work, and to the contributors who extended the CLI and Streamlit
checks in [PR #7](https://github.com/SAAF-Project/Track-2-Evidence-Collection-Extraction/pull/7).
This AI-assisted wording update was prepared for the SAAF symposium on
8 December 2026 without prior individual coordination with the original
contributors. Their review is welcome.
