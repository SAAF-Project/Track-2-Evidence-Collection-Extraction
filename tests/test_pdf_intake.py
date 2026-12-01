"""Use small real PDFs to exercise the digital intake boundary and ordinary CLI."""
from io import BytesIO

import pytest

import compliance_qa
from synthetic_pdf import intake_pdf


@pytest.mark.parametrize("variant,page_number", [
    ("image", 1),
    ("image-page", 2),
    ("image-in-form", 1),
    ("pattern", 1),
    ("pattern-inherited-by-form", 1),
    ("vector-content", 1),
    ("invisible-text", 1),
    ("inline-image", 1),
    ("inline-image-full-keys", 1),
    ("unknown-xobject", 1),
    ("missing-font", 2),
])
def test_unsupported_pdf_stops_for_paths_and_streams(variant, page_number, tmp_path):
    raw = intake_pdf(variant)
    path = tmp_path / "evidence.pdf"
    path.write_bytes(raw)
    for source in (path, BytesIO(raw)):
        with pytest.raises(ValueError, match=f"page {page_number}"):
            compliance_qa.extract_pdf_text(source)


@pytest.mark.parametrize("variant", ["empty-middle", "unused-resources", "unused-pattern-color"])
def test_digital_text_keeps_legible_pages_and_numbering(variant):
    result = compliance_qa.extract_pdf_text(BytesIO(intake_pdf(variant)))
    expected = "[Page 1]\nControl A"
    if variant == "empty-middle":
        expected += "\n\n[Page 2]\n\n\n[Page 3]\nControl B"
    assert result == expected


@pytest.mark.parametrize("variant", ["image", "image-page", "inline-image-full-keys", "pattern", "missing-font", "invalid"])
def test_cli_stops_before_model_or_audit_write(variant, tmp_path, monkeypatch, capsys):
    pdf = tmp_path / "source.pdf"
    pdf.write_bytes(b"Unreadable PDF" if variant == "invalid" else intake_pdf(variant))
    audit = tmp_path / "trial.jsonl"
    original = b'{"existing":"synthetic audit record"}\n'
    audit.write_bytes(original)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic-placeholder")
    monkeypatch.setenv("SAAF_TRACK2_MODEL", "synthetic-test-model")
    def forbidden(*args, **kwargs):
        pytest.fail("Unreadable source reached the model")
    monkeypatch.setattr(compliance_qa, "ask", forbidden)
    args = [str(pdf), "Which controls apply?", "--log", str(audit)]
    assert compliance_qa._cli(args) == 2
    streams = capsys.readouterr()
    assert not streams.out and "no assessment" in streams.err.lower()
    assert audit.read_bytes() == original
    audit.unlink()
    assert compliance_qa._cli(args) == 2 and not audit.exists()
