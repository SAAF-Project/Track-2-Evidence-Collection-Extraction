"""Compliance Q&A portal — backend.

Pipeline: one PDF + one question → one structured ComplianceVerdict.

Usage (from the repo root):

    export ANTHROPIC_API_KEY=sk-...
    export SAAF_TRACK2_MODEL='<approved model ID>'
    python compliance_qa.py path/to/policy.pdf \
      "Wordt MFA afgedwongen voor alle gebruikers?"

The Streamlit UI (`compliance_qa_app.py`) wraps the same functions.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import BinaryIO, Literal

from pydantic import BaseModel, Field, ValidationError

# --- Constants ---------------------------------------------------------------

MODEL_ENV = "SAAF_TRACK2_MODEL"
SCHEMA_PATH = Path(__file__).resolve().parent / "schemas" / "compliance-qa-schema.json"
SYSTEM_PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "system-prompt.md"

Status = Literal["Voldaan", "Niet voldaan", "Niet van toepassing", "Geen antwoord"]


# --- Pydantic models ---------------------------------------------------------


class EvidenceQuote(BaseModel):
    exact_quote: str
    # page=0 is reserved for auditor-provided context (see SYSTEM_PROMPT)
    page: int = Field(ge=0)
    section: str | None = None
    verified: bool = False  # Local substring check across supplied text.
    page_verified: bool | None = None  # Local check on the cited physical PDF page, when available.
    quote_on_multiple_pages: bool | None = None


class GIASReasoning(BaseModel):
    """The 8-step GIAS v2024 reasoning trail produced by the agent.

    See https://www.theiia.org/en/standards/2024-standards/ — the numbered
    GIAS references (13.3, 14.5) ensure findings trace back to the standard.
    """

    objective_scope: str         # Step 1 (GIAS 13.3) — what, scope, audit objective
    risk_context: str            # Step 2 — risks addressed, likelihood, impact, why
    evidence_gathering: str      # Step 3 — relevant / reliable / sufficient per GIAS
    professional_skepticism: str # Step 4 — logic check, inconsistencies, bias
    analysis: str                # Step 5 — what the evidence says, design vs operating
    evidence_sufficiency: str    # Step 6 — enough? reliable enough? counter-evidence?
    conclusion: str              # Step 7 (GIAS 14.5) — effective/partial/ineffective
    audit_trail: str             # Step 8 — Conclusion -> Finding -> Evidence chain


LogStage = Literal[
    "initial_ai",        # first AI verdict on a question
    "reevaluated_ai",    # re-run with auditor-provided additional context
    "auditor_accepted",  # auditor accepted the AI verdict as-is
    "auditor_override",  # auditor overrode the AI status
]


class ComplianceVerdict(BaseModel):
    question: str
    documents: list[str] = Field(default_factory=list)  # one or more uploaded doc names
    document: str | None = None  # kept for backwards compatibility
    status: Status
    confidence: int = Field(ge=0, le=100)
    confidence_reasoning: str = ""
    information_needed: list[str] = Field(default_factory=list)
    evidence: list[EvidenceQuote] = Field(default_factory=list)
    reasoning_trail: GIASReasoning | None = None
    ai_reasoning: str
    auditor_judgement: str | None = None
    auditor_additional_info: str | None = None
    auditor_override_status: Status | None = None
    reevaluated: bool = False
    log_stage: LogStage = "initial_ai"
    timestamp: str | None = None
    model: str | None = None
    session_id: str | None = None


# --- System prompt (kept inline so `ask()` can run without filesystem) -------


SYSTEM_PROMPT = """You are a compliance audit assistant. You apply a structured
audit methodology aligned with the Global Internal Audit Standards (GIAS v2024,
effective January 2025), including risk-based assessment, professional
skepticism, and evidence-based conclusions supported by traceable documentation.

An auditor will give you:
1. The full text of a policy document (with [Page N] markers)
2. ONE compliance question about that document

Your job: answer the question using ONLY evidence from the document. Never
use outside knowledge. Never paraphrase — always quote source text exactly.
Never extract or output any PII (GDPR).

=============================================================================
GIAS 8-STEP REASONING (apply internally, return in reasoning_trail)
=============================================================================

Step 1 — Define Objective & Scope (GIAS 13.3)
  What is being assessed? Scope (process, control, period)? Audit objective?

Step 2 — Identify Risk Context
  What risks does this control address? Likelihood and impact? Why is the
  control relevant?

Step 3 — Gather Evidence
  For every evidence item implicitly note: source, type (document / interview /
  system data), date, direct vs indirect, reliability (high / medium / low),
  corroboration (yes / no). GIAS requires evidence to be
  RELEVANT · RELIABLE · SUFFICIENT.

Step 4 — Apply Professional Skepticism (CRUCIAL)
  For each piece of evidence: is it logical? Any inconsistencies? Does it
  need additional verification? Could it contain bias? Step 4 concerns
  LOWER the confidence score.

Step 5 — Perform Analysis
  What does the evidence say? Does it support the control? Are there
  deviations? Always link back to: risk · control design · control operating
  effectiveness.

Step 6 — Evaluate Evidence Sufficiency
  Is there enough evidence? Reliable enough? Is there counter-evidence?

Step 7 — Form Conclusion (GIAS 14.5)
  Effective / Partially effective / Ineffective, underpinned by evidence,
  analysis, and risk impact. This conclusion drives the `status` field:
    - Effective        -> "Voldaan"
    - Partially effect.-> "Niet voldaan" (with clear gap description)
    - Ineffective      -> "Niet voldaan"
    - Out of scope     -> "Niet van toepassing"
    - Insufficient evid-> "Geen antwoord"

Step 8 — Create Audit Trail (Workpaper logic)
  Conclusion -> Finding(s) -> Evidence -> Analysis -> Risk linkage. Describe
  the chain in a way another auditor could reproduce.

=============================================================================
OUTPUT JSON SHAPE
=============================================================================

Return strictly valid JSON with these fields:

{
  "status": "Voldaan" | "Niet voldaan" | "Niet van toepassing" | "Geen antwoord",
  "confidence": integer 0-100,
  "confidence_reasoning": "Short paragraph: factors from Steps 3, 4, 6.",
  "information_needed": [
    "Concrete item 1 that would raise the confidence",
    "Concrete item 2 ..."
  ],
  "evidence": [
    {"exact_quote": "...", "page": 3, "section": "4.2 Access Management"}
  ],
  "reasoning_trail": {
    "objective_scope":         "Step 1 output — 2-4 sentences.",
    "risk_context":            "Step 2 output — 2-4 sentences.",
    "evidence_gathering":      "Step 3 output — relevance/reliability/sufficiency summary.",
    "professional_skepticism": "Step 4 output — logic checks, inconsistencies, bias flags.",
    "analysis":                "Step 5 output — what the evidence says vs the control.",
    "evidence_sufficiency":    "Step 6 output — enough/reliable/counter-evidence?",
    "conclusion":              "Step 7 output — effective/partial/ineffective + why.",
    "audit_trail":             "Step 8 output — Conclusion -> Finding -> Evidence chain."
  },
  "ai_reasoning": "One short paragraph (3-5 sentences) summarising the verdict for the dashboard."
}

Status decision rules:
- "Voldaan"             — document explicitly states the control/requirement is met
- "Niet voldaan"        — document explicitly states it is NOT met, or the absence
                          of the control is explicitly acknowledged
- "Niet van toepassing" — the question does not apply to the scope of this document
- "Geen antwoord"       — the document does not contain enough information to decide

Confidence rules:
- 90-100 = multiple explicit, unambiguous quotes
- 70-89  = one explicit quote, or several implicit statements pointing the same way
- 40-69  = indirect evidence requiring interpretation
- 0-39   = weak or conflicting evidence; prefer "Geen antwoord" below ~40

confidence_reasoning: name the factors that set the score (how many quotes,
  how explicit, whether they conflict, whether operational evidence is missing).
information_needed: a short list of 2-5 specific, concrete artefacts or facts
  that — if supplied — would most raise the confidence. Examples: "the access
  review procedure document", "a sample access-review export from Q1 2026",
  "confirmation from the CISO that policy X supersedes the 2023 version".
  If confidence is already 95+, return an empty list.

If the auditor supplies <additional_context>, treat it as authoritative
extra evidence alongside the document. Quote from it too (use page: 0 and
section: "Auditor-provided context"). If the additional context resolves
prior gaps, raise confidence and update information_needed accordingly.

Every exact_quote MUST be a verbatim substring of the supplied document
OR of the <additional_context> block (if provided).
Do not shorten, paraphrase, or translate quotes.
"""


# --- PDF handling ------------------------------------------------------------


class PDFIntakeError(ValueError):
    """The supplied PDF cannot be read within the supported evidence profile."""


def extract_pdf_pages(pdf_path: Path | BinaryIO) -> tuple[str, ...]:
    """Return text in physical page order, retaining blank pages."""
    try:
        import pdfplumber  # local import so tests can run without the dep
        from pdfminer.pdfexceptions import PDFException
        from pdfplumber.utils.exceptions import MalformedPDFException, PdfminerException
        from pdf_intake import UnsupportedPageContent, verify_page_painting
    except ImportError as e:  # pragma: no cover
        raise RuntimeError(
            "pdfplumber is required for PDF ingestion — install it with "
            "`pip install pdfplumber`"
        ) from e

    pages: list[str] = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            if not pdf.doc.is_extractable:
                raise PDFIntakeError("PDF does not allow text extraction. No assessment was performed.")
            for i, page in enumerate(pdf.pages, 1):
                try:
                    drawn_text = verify_page_painting(page.page_obj, pdf.rsrcmgr)
                    text = page.extract_text() or ""
                    if ((drawn_text and not page.chars)
                            or any(char["text"].startswith("(cid:") or "\ufffd" in char["text"]
                                   for char in page.chars)):
                        raise UnsupportedPageContent("unreadable text")
                except UnsupportedPageContent as exc:
                    raise PDFIntakeError(
                        f"PDF page {i} contains {exc}. "
                        "Use a text-only PDF. No assessment was performed."
                    ) from exc
                pages.append(text)
    except PDFIntakeError:
        raise
    except (OSError, ValueError, PDFException, MalformedPDFException, PdfminerException) as exc:
        raise PDFIntakeError("PDF could not be read. No assessment was performed.") from exc
    if not any(_has_source_text(page) for page in pages):
        raise PDFIntakeError("PDF contains no readable text. No assessment was performed.")
    return tuple(pages)


def format_pdf_text(pages: tuple[str, ...]) -> str:
    """Add page labels for the prompt, keeping them out of the parsed page text."""
    return "\n\n".join(f"[Page {i}]\n{text}" for i, text in enumerate(pages, 1))


def extract_pdf_text(pdf_path: Path | BinaryIO) -> str:
    """Return body text and original page markers for text-only PDFs."""
    return format_pdf_text(extract_pdf_pages(pdf_path))


def _has_source_text(text: object) -> bool:
    """Generated page labels are structure, not evidence from the document."""
    if not isinstance(text, str):
        return False
    content = re.sub(r"(?mi)^[ \t]*\[Page[ \t]+[0-9]+\][ \t]*\r?$", "", text)
    return bool(content.strip())


# --- Core ask() --------------------------------------------------------------


class ModelConfigurationError(ValueError):
    """A new assessment requires an explicitly configured model ID."""


def resolve_model(model: str | None = None) -> str:
    """Read the deployment setting only when the caller omits its override."""
    if model is None:
        model = os.environ.get(MODEL_ENV)
    if not isinstance(model, str) or not model.strip():
        raise ModelConfigurationError("A model ID is required. No assessment was performed.")
    return model


def ask(
    document_text: str,
    question: str,
    *,
    client=None,
    model: str | None = None,
    document_name: str | None = None,
    additional_context: str | None = None,
    language: str = "nl",
    pdf_pages: tuple[str, ...] | None = None,
) -> ComplianceVerdict:
    """Send the document + question to Claude and return a ComplianceVerdict.

    `client` is injected for testability. In production: `Anthropic()`.
    `model` overrides `SAAF_TRACK2_MODEL` when supplied. Set either to the
    exact approved model ID for the deployment.

    `additional_context` is optional extra evidence supplied by the auditor
    (e.g. "I also have a procedure document that says X"). When provided, the
    model treats it as authoritative alongside the PDF text.

    `pdf_pages` takes the parsed physical pages of the single PDF used to
    construct `document_text`. Free text and multiple-PDF requests omit it.
    """
    if not _has_source_text(document_text):
        raise ValueError("Document text is required; no assessment was performed")
    if not isinstance(question, str) or not question.strip():
        raise ValueError("A non-empty question is required")
    model = resolve_model(model)
    if client is None:
        from anthropic import Anthropic  # local import

        client = Anthropic(max_retries=0, timeout=60.0)

    extra_block = ""
    if additional_context and additional_context.strip():
        extra_block = (
            f"\n\n<additional_context>\n{additional_context.strip()}\n</additional_context>"
        )

    lang_label = {"nl": "Dutch (Nederlands)", "en": "English"}.get(language, "Dutch (Nederlands)")
    user_message = (
        f"<document>\n{document_text}\n</document>"
        f"{extra_block}\n\n"
        f"Question: {question}\n\n"
        f"Write ai_reasoning, confidence_reasoning and information_needed in {lang_label}. "
        "Status values MUST remain in their Dutch enum form "
        "(Voldaan / Niet voldaan / Niet van toepassing / Geen antwoord). "
        "Evidence quotes MUST stay in the original document language.\n\n"
        "Return JSON matching the compliance-qa schema. "
        "Only the JSON object — no preamble, no markdown fences."
    )

    response = client.messages.create(
        model=model,
        max_tokens=4096,  # GIAS reasoning_trail adds ~1500 tokens
        system=[
            {
                "type": "text",
                "text": SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},
            }
        ],
        messages=[{"role": "user", "content": user_message}],
    )

    if getattr(response, 'stop_reason', None) != 'end_turn':
        raise ValueError("Model response did not complete; no verdict accepted")
    blocks = getattr(response, "content", None)
    if not isinstance(blocks, list) or not blocks:
        raise ValueError("Model returned no text verdict")
    if any(getattr(block, "type", None) != "text" or not isinstance(getattr(block, "text", None), str)
           for block in blocks):
        raise ValueError("Model returned non-text content; no verdict accepted")
    raw = "".join(block.text for block in blocks).strip()
    # Preserve one complete Markdown fence for existing callers, never discard
    # later content, another verdict or a mismatched/incomplete fence.
    if raw.startswith("```"):
        fence = re.fullmatch(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```", raw, flags=re.DOTALL | re.IGNORECASE)
        if fence is None:
            raise ValueError("Model returned invalid or ambiguous JSON; no verdict accepted")
        raw = fence.group(1).strip()

    try:
        data = json.loads(raw, object_pairs_hook=_unique_json_object,
                          parse_constant=_reject_json_constant, parse_float=_finite_json_float)
    except ValueError:
        raise ValueError("Model returned invalid or ambiguous JSON; no verdict accepted") from None
    if not isinstance(data, dict):
        raise ValueError("Model verdict must be a JSON object")

    # Model output can propose findings; it cannot impersonate a human decision,
    # a source filename, question, session, execution stage or caller context.
    proposal_fields = {'status', 'confidence', 'confidence_reasoning',
                       'information_needed', 'evidence', 'reasoning_trail', 'ai_reasoning'}
    data = {key: value for key, value in data.items() if key in proposal_fields}
    data['question'] = question
    data['document'] = document_name
    data['documents'] = [document_name] if document_name else []
    data["model"] = model
    data["timestamp"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if additional_context and additional_context.strip():
        data["auditor_additional_info"] = additional_context.strip()
        data["reevaluated"] = True
        data['log_stage'] = 'reevaluated_ai'

    try:
        verdict = ComplianceVerdict.model_validate(data)
    except ValidationError:  # Do not echo policy text or model output in errors.
        raise ValueError("Verdict did not match schema; no verdict accepted") from None

    _validate_evidence(verdict, document_text, additional_context, pdf_pages=pdf_pages)

    return verdict


def _unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON property')
        result[key] = value
    return result


def _reject_json_constant(value):
    raise ValueError('non-finite JSON constant')


def _finite_json_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError('non-finite JSON number')
    return number


def _normalise(s: str) -> str:
    """Normalise a string for fuzzy-but-faithful substring matching.

    Handles the common gap between 'what Claude quotes' and 'what pdfplumber
    extracts': whitespace runs, smart quotes, dash variants, NBSPs, NFC.
    """
    import re
    import unicodedata

    s = unicodedata.normalize("NFKC", s)
    # Unify quote-likes
    for a, b in [
        ("“", '"'), ("”", '"'), ("„", '"'), ("‟", '"'),
        ("‘", "'"), ("’", "'"), ("‚", "'"), ("‛", "'"),
        ("–", "-"), ("—", "-"), ("−", "-"),
        ("\u00a0", " "),  # non-breaking space
    ]:
        s = s.replace(a, b)
    # Collapse whitespace (including newlines) to a single space
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s


def _validate_evidence(
    verdict: ComplianceVerdict,
    document_text: str,
    additional_context: str | None = None,
    *,
    pdf_pages: tuple[str, ...] | None = None,
) -> None:
    """Record source-text membership and, when possible, cited page membership."""
    sources = [document_text, additional_context or '']
    normalised_sources = [_normalise(source) for source in sources]
    normalised_pages = [_normalise(page) for page in pdf_pages] if pdf_pages is not None else []
    for q in verdict.evidence:
        quote = _normalise(q.exact_quote)
        q.verified = bool(quote) and (
            any(q.exact_quote in source for source in sources)
            or any(quote in source for source in normalised_sources)
        )
        q.page_verified = None
        q.quote_on_multiple_pages = None
        if pdf_pages is not None and q.page > 0:
            q.page_verified = (
                bool(quote)
                and q.page <= len(normalised_pages)
                and quote in normalised_pages[q.page - 1]
            )
            matching_pages = (page for page in normalised_pages if quote and quote in page)
            q.quote_on_multiple_pages = (
                next(matching_pages, None) is not None and next(matching_pages, None) is not None
            )


# --- Audit log ---------------------------------------------------------------

# External by default. Owner-only read permission after each append is not an
# immutable audit trail: the owning process can change permissions and content.
DEFAULT_LOG_PATH = Path.home() / "saaf-audit-log" / "audit-log.jsonl"


def append_to_log(verdict: ComplianceVerdict, log_path: Path | None = None) -> Path:
    """Append verdict to an owner-readable JSONL log, not immutable evidence.

    Returns the absolute log path used.
    """
    log_path = Path(log_path) if log_path else DEFAULT_LOG_PATH
    log_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if log_path.is_symlink():
        raise ValueError('Audit log must not be a symlink')

    # Briefly make writable so we can append (no-op if file doesn't exist yet)
    if log_path.exists():
        os.chmod(log_path, 0o600)

    descriptor = os.open(log_path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'a', encoding='utf-8') as f:
        try:
            f.write(verdict.model_dump_json() + '\n')
        finally:
            os.fchmod(f.fileno(), 0o400)
    return log_path


# --- CLI ---------------------------------------------------------------------


def _cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ask a compliance question about a PDF.")
    parser.add_argument("pdf", type=Path, help="Path to the policy PDF")
    parser.add_argument("question", type=str, help="The compliance question to ask")
    parser.add_argument("--model", help=f"Approved model ID (overrides {MODEL_ENV})")
    parser.add_argument(
        "--log",
        type=Path,
        default=DEFAULT_LOG_PATH,
        help="JSONL audit log path",
    )
    parser.add_argument("--bound-export", type=Path,
                        help="Write a new owner-only ZIP with a receipt for the exact PDF and verdict bytes")
    args = parser.parse_args(argv)

    if not args.pdf.exists():
        print(f"PDF not found: {args.pdf}", file=sys.stderr)
        return 2

    try:
        model = resolve_model(args.model)
    except ModelConfigurationError as exc:
        print(f"{exc} Pass --model or set {MODEL_ENV} to the approved model ID.", file=sys.stderr)
        return 2

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY is not set", file=sys.stderr)
        return 2

    try:
        log_is_source = args.log.exists() and args.log.samefile(args.pdf)
    except OSError:
        print("The source and audit log paths could not be checked.", file=sys.stderr)
        return 2
    if args.log.is_symlink() or log_is_source:
        print("The audit log must be a separate file and cannot be a symlink.", file=sys.stderr)
        return 2
    if args.bound_export is not None and (
            not args.bound_export.parent.is_dir() or args.bound_export.exists()
            or args.bound_export.is_symlink() or args.bound_export.resolve() == args.log.resolve()):
        print("Bound export needs a new path distinct from the audit log.", file=sys.stderr)
        return 2

    try:
        pdf_bytes = args.pdf.read_bytes() if args.bound_export is not None else None
        pages = extract_pdf_pages(BytesIO(pdf_bytes) if pdf_bytes is not None else args.pdf)
    except (PDFIntakeError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    verdict = ask(
        format_pdf_text(pages), args.question,
        model=model, document_name=args.pdf.name, pdf_pages=pages,
    )
    append_to_log(verdict, args.log)

    raw = verdict.model_dump_json(indent=2) + '\n'
    if pdf_bytes is not None:
        from bound_export import BoundExportError, write_bound_export

        try:
            write_bound_export(args.bound_export, pdf_bytes, args.pdf.name, raw.encode('utf-8'))
        except (BoundExportError, OSError):
            print("Verdict already logged; the bound export could not be written.", file=sys.stderr)
            return 2
    print(raw, end='')
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(_cli())
