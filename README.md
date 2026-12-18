# SAAF AI Control Assessment

## What it does

Track 2 prototype for extracting draft answers to one audit question from supplied
policy text/PDFs. The Streamlit interface collects documents, calls the configured
Anthropic client, shows model-proposed status and quotations, and lets a local
operator record a judgement. This is a local research prototype: it has no
authenticated reviewer, server-side authorization, tenant isolation or immutable
evidence store.

Built during SAAF Hackathon 4. Original concept and acknowledgement are retained
in [plan.md](plan.md); the original Hackathon 3 plan by Mathijs Schouten was the
starting point. The backend and Streamlit wrapper were built with Claude Code.

## Input, output and processing

- Input: digital PDF text, one non-empty question, optional auditor context and a
  caller-supplied source name. The supported profile is readable page text with
  optional blank pages. If a page paints images, vector graphics or patterns,
  uses unsupported appearance features, or has unreadable text, the document
  is refused before a model call or assessment log. Unused drawing resources
  do not trigger refusal. Scanned-image OCR is not implemented.
- Output: `ComplianceVerdict` with Dutch status values (`Voldaan`, `Niet voldaan`,
  `Niet van toepassing`, `Geen antwoord`), confidence, draft reasoning and quotes.
  The retained prompt's GIAS terminology describes its intended method; it is not
  independent validation of the standard or proof of compliance.
- The model can propose assessment fields. Question, document names, execution
  stage, human judgement, override and session metadata come from the application,
  never from the model response. Empty input and source text containing only generated page labels are rejected before a provider call. A PDF with no extracted text is refused; no OCR is inferred.
- `verified` reports a match anywhere in the supplied text or auditor context.
  For a single parsed PDF, `page_verified` reports whether the quote matches
  extracted text on the cited physical page. Empty pages retain their positions.
  `quote_on_multiple_pages: true` flags matching text on other physical pages
  in the same PDF. An incorrect page can produce `verified: true` and
  `page_verified: false`. Use the page field to check the cited location.
  The page fields are `null` for free-text calls, auditor-context citations,
  combined PDF uploads and reassessments with supplemental PDFs.
  The reviewer sees the location result and can inspect the PDF and assessment.
- Live use sends document text, question and extra context to the configured
  endpoint. The code has no PII anonymizer or provider-region enforcement. Use
  synthetic documents until the organization's data-processing scope has been
  approved.
- Each new assessment requires an explicitly configured model ID. The live client
  has a 60-second timeout and disables SDK retries. Model errors,
  incomplete responses and ambiguous/invalid JSON do not produce an accepted
  verdict. All content blocks must be typed text and participate in the same JSON
  parse; a valid first block cannot hide another verdict or tool content. Errors do not echo raw model output.

The CLI reports an unsupported input on stderr and exits with code 2. In the
Streamlit form, every selected PDF must pass the same check before an initial
assessment or a reassessment with supplemental files. Supply an independently
checked text-only copy when a policy uses scanned pages, image logos, painted
rules, form appearances or other unsupported graphics. The check bounds the
supported content. It does not establish visual fidelity, validate all PDF
encodings or compare the extracted words against a separate rendering.

## Install and run offline

Python 3.12 is the tested interpreter. The backend suite retains the existing
57 cases and adds generated digital and mixed-content PDFs. The actual PDF
parser, ordinary CLI and Streamlit form are exercised with synthetic sources.
Cases cover blank pages, printed page labels, incorrect and repeated page
references, painted versus unused resources, source replacement, a mixed
selection, supplemental uploads and explicit model selection. Model calls use
local stand-ins and synthetic data.

To exercise the CLI and the local Streamlit upload route with the runtime
lock, install `requirements.txt` with hashes and run the existing unittest
suite. The tests use generated PDFs and simulated model responses.

```bash
python -m pip install --require-hashes -r requirements.txt
python -m unittest discover -s tests -p 'runtime_*.py'
```

For the broader backend suite, use the test lock in a separate environment:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements-test.txt
python -m pip check
python -m pytest tests/ -q
```

[Audit criteria](AUDIT-CRITERIA.md) map stable IDs to these checks. CI tests each
PR with read-only GitHub permissions and pinned Actions. A separate dependency
job installs the full runtime, checks SDK and UI imports, and runs the CLI
schema and in-process Streamlit PDF intake tests with synthetic input and
mocked model calls. The tests cover local workflows. Customer acceptance and
model-quality evaluation are separate.

`requirements.in` and `requirements-test.in` are the reviewed direct inputs;
the `.txt` files contain the resolved exact versions and hashes. Regenerate with
Python 3.12 and `pip-tools==7.5.2`, then run both installs and tests before adopting
changes. Hashes verify downloaded artifacts, not their security or legal fitness.

## Review restore-test evidence from approved exports

Use the separate, offline `restore_evidence.py` command to assess a restore test
from two UTF-8 CSV snapshots. It uses only Python's standard library and runs
without model or network configuration on the supported Linux and macOS paths.

- Backup export columns in order are `job_id,system_id,finished_on,result`.
- Restore export columns in order are `test_id,job_id,system_id,finished_on,result`.
- Dates use `YYYY-MM-DD` and results are `passed` or `failed`. The reviewed JSON
  scope identifies one system, the assessment date, the expected cadence and
  policy reference, and the SHA-256 of both exact CSVs. An optional review
  identifies the exact restore test, both export hashes, its decision and a
  review reference. Supply the trusted scope digest recorded at review separately.

Run the fictional example from the repository root:

```bash
python restore_evidence.py \
  --scope tests/fixtures/restore-evidence/scope.json \
  --scope-sha256 db996a05b7771b2df13a8a0e2de7343a29d953b38f8c71af1830a606c11c9a42 \
  --backups tests/fixtures/restore-evidence/backup.csv \
  --restores tests/fixtures/restore-evidence/restore.csv
```

Exit `0` yields `supports_review` for the latest in-cadence, successful and
accepted restore test of the selected system. Exit `1` yields `review_required`,
including when the export records only a successful backup or when the latest
restore review is missing. Exit `2` rejects conflicting or unreadable inputs
without an assessment. Keep the scope, exports and JSON result together. The
operator establishes export completeness, source authority and reviewer authority
before relying on the result. The command performs no restore and grants no
approval. General PDF extraction and model-based assessment retain their own
contract.

This AI-assisted follow-up to [izzetp's backup and recovery plan](https://github.com/SAAF-Project/SAAF-Project/blob/main/plans/hackathon-4/izzetp-backup-recovery-evidence-checker.md)
was prepared for the SAAF symposium on 8 December 2026. Thank you to izzetp for the
original plan and Edwin for the Evidence Collection agent. The addition was
prepared without prior individual coordination.

## Optional local UI / live model use

A live request can incur charges and sends the supplied material to the configured
endpoint. CI uses local stand-ins. Configure the API key outside Git and supply
only approved data. Keep keys out of source, prompts, logs and PRs.

Set `SAAF_TRACK2_MODEL` to the exact model ID approved for your deployment.
Streamlit reads it for both initial assessments and reassessments. The CLI
accepts `--model <id>` and the Python API accepts `ask(..., model="<id>")`;
these explicit arguments take precedence over the environment. If neither source
supplies an ID, or the selected value is empty or whitespace-only, the request
stops before SDK construction and audit logging. Fix a blank override
or remove it to use the environment. The CLI exits with status 2. Streamlit
disables new assessments and leaves existing results available for review.

Approve the model, endpoint, processing region, data scope and spend for
each deployment through your organization's review process. Reviewers must
confirm provider availability, account entitlement and data residency.
Track 2 sends the ID verbatim on one request through the configured Anthropic
SDK client, which honours the existing credential settings and
`ANTHROPIC_BASE_URL` override. The audit log records the requested model ID
and preserves the labels on historical results.

```bash
python -m pip install --require-hashes -r requirements.txt
export SAAF_TRACK2_MODEL='<approved model ID>'
python -m streamlit run compliance_qa_app.py --server.address 127.0.0.1
# Backend CLI (requires separately configured ANTHROPIC_API_KEY):
python compliance_qa.py path/to/synthetic.pdf 'Does the policy require MFA?'
```

An optional `--bound-export /private/path/new-evidence.zip` creates a local
handoff containing the ordinary `verdict.json` and `source-receipt.json`. The
receipt identifies the exact PDF bytes provided to the parser and the exact
verdict bytes written to the package. Normal JSON output and audit-log format
are compatible. The ZIP excludes the PDF itself. Keep it private because it
contains the same source quotations and reasoning as the verdict.

Use a trusted directory for both the ZIP and the companion PDF. The receipt
checks byte identity. It does not sign the export or authenticate a person or
filesystem. A log entry can exist without a ZIP if the final export write fails.
Check the exit status and the log before retrying an assessment.

The upload form reads PDFs in memory. Changing the selected documents, including
a same-name replacement with different bytes, clears the previous assessment
and its review fields. Removing all files or selecting an unreadable primary
document disables assessment until a readable selection is available.

The UI is a local prototype, not an approved hosted service. Accept/Override
buttons record an operator choice but do not authenticate or authorize a reviewer.
Do not expose it as a shared enterprise approval service.

## Logs and limitations

The default log is `~/saaf-audit-log/audit-log.jsonl`, outside this repo. It contains
source quotations and reasoning, so treat it as confidential. New log directories
use owner-only permissions; files are owner-readable (0400) after each append and
owner-writable while appending. Direct symlink targets are rejected. This is **not
immutable or tamper-evident storage**: the owning process can change permissions
and contents. Use a trusted path and one writer; concurrent processes and hostile
filesystem races are outside this prototype's contract. No automatic retention,
backup, deletion or proof of reviewer identity is implemented.

The `.gitignore` reduces accidental commits; it is not a secret scanner. Keep real
PDFs, logs, credentials and private findings outside Git. For reporting use the
organization's existing security policy; a repo-specific contact is not confirmed.

Missing production capabilities include authenticated approval bound to an exact
result, independent source identity and section checks, source attribution within
a combined upload, input size/budget enforcement, durable run and retry
reconciliation, tenant isolation and evaluated model/injection resilience.
See [agent.yaml](agent.yaml) for the descriptive mandate (`confirmed: false`).
SAAF uses the [MIT licence](LICENSE) for its original work. See [coverage and exceptions](NOTICE.md) for the contributions covered here. Other authors retain their rights.
The former community licence reference grants no further rights. Maintenance ownership remains open.

## Contribution and recovery note

Thank you for your contribution. In preparation for the SAAF symposium on
8 December 2026, this follow-up preserves the existing implementation and commits
in [PR #3](https://github.com/SAAF-Project/Track-2-Evidence-Collection-Extraction/pull/3).
It was prepared without prior individual coordination. It repairs first-block-only
model parsing and empty-PDF/page-label input acceptance. The provider/model, caller
metadata contract and human-review boundary remain unchanged. Synthetic tests
include real generated PDFs and injected model responses, with no live provider.
A complete verified Git bundle and restored clone are kept privately. Validation
and rollback are recorded in the PR; revert the follow-up commit or review a
first-parent merge revert against later work, without rewriting history.

Thank you to the Track 2 contributors and the authors of
[PR #7](https://github.com/SAAF-Project/Track-2-Evidence-Collection-Extraction/pull/7)
for the CLI verdict schema and runtime test. The AI-assisted follow-ups for the
SAAF symposium on 8 December 2026 build on those commits with the physical-page
check above and explicit model selection for new CLI, Python and Streamlit
assessments. Production use requires deployment approval and provider validation.
