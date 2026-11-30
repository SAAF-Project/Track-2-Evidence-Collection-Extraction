# SAAF AI Control Assessment

Track 2 prototype for extracting draft answers to one audit question from supplied
policy text/PDFs. The Streamlit interface collects documents, calls Anthropic,
shows model-proposed status and quotations, and lets a local operator record a
judgement. This is a local research prototype: it has no authenticated reviewer,
server-side authorization, tenant isolation or immutable evidence store.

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
- `verified` means a non-empty quote occurs in source text after normalization.
  It does **not** verify the cited page, identify a document within a combined
  upload, establish factual truth or prove operating effectiveness. Unmatched
  quotes remain visible with `verified: false`; they do not automatically change
  the model's status or confidence. A human must examine them.
- Live use sends document text, question and extra context to Anthropic. The code
  has no PII anonymizer or provider-region enforcement. Use synthetic documents
  until the organization's data-processing scope has been approved.
- The default model remains `claude-sonnet-4-5`. The live client has a 60-second
  timeout and disables SDK retries; there is no fallback provider. Model errors,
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

## Reproducible offline tests

Python 3.12 is the tested interpreter. The backend suite retains the existing
57 cases and adds generated digital and mixed-content PDFs. The actual PDF
parser, ordinary CLI and Streamlit form are exercised with synthetic sources.
Cases cover blank page numbering, painted versus unused resources, source
replacement, a mixed selection and supplemental uploads. Model calls are
replaced with local stand-ins. No real document, key or paid request is used.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements-test.txt
python -m pip check
python -m pytest tests/ -q
```

[Audit criteria](AUDIT-CRITERIA.md) map stable IDs to these checks. CI tests each
PR with read-only GitHub permissions and pinned Actions. A separate dependency
job installs the complete runtime and imports its SDK/UI modules without calling
them. Test success is synthetic/local evidence, not customer acceptance or a
model-quality evaluation.

`requirements.in` and `requirements-test.in` are the reviewed direct inputs;
the `.txt` files contain the resolved exact versions and hashes. Regenerate with
Python 3.12 and `pip-tools==7.5.2`, then run both installs and tests before adopting
changes. Hashes verify downloaded artifacts, not their security or legal fitness.

## Optional local UI / live model use

A live request costs money and sends the supplied material to Anthropic. No live
request is needed to run CI. Configure the API key outside Git and supply only
approved data; do not paste keys into source, prompts, logs or PRs.

```bash
python -m pip install --require-hashes -r requirements.txt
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
result, source/page identity checks, input size/budget enforcement, durable run and
retry reconciliation, tenant isolation and evaluated model/injection resilience.
See [agent.yaml](agent.yaml) for the descriptive mandate (`confirmed: false`).
No licence file or accepted maintainer is present; the former README reference to
a parent/community licence does not by itself establish rights for this repo.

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
