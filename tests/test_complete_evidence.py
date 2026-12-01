"""Full model content and actual empty-PDF boundaries; never call a provider."""
import json
from types import SimpleNamespace
import pytest
from compliance_qa import ask, extract_pdf_text
from test_evidence_boundaries import Client, proposal


@pytest.mark.parametrize("content", [None, [], "not a block list",
    [SimpleNamespace(type="tool_use", text=json.dumps(proposal()))],
    [SimpleNamespace(text=json.dumps(proposal()))],
    [SimpleNamespace(type="text", text=123)],
    [SimpleNamespace(type="text", text=json.dumps(proposal())), SimpleNamespace(type="tool_use", name="synthetic")],
    [SimpleNamespace(type="text", text=json.dumps(proposal())), SimpleNamespace(type="text", text=" trailing text")],
    [SimpleNamespace(type="text", text=json.dumps(proposal())), SimpleNamespace(type="text", text=json.dumps(proposal()))]])
def test_every_model_block_participates_or_verdict_is_rejected(content):
    client = Client(proposal())
    def create(**kwargs):
        client.calls += 1
        return SimpleNamespace(stop_reason="end_turn", content=content)
    client.messages.create = create
    with pytest.raises(ValueError):
        ask("synthetic source", "Question?", model="synthetic-test-model", client=client)
    assert client.calls == 1


def test_complete_json_split_across_typed_blocks_is_preserved():
    client = Client(proposal())
    raw = client.raw
    client.messages.create = lambda **kwargs: SimpleNamespace(stop_reason="end_turn", content=[
        SimpleNamespace(type="text", text=raw[:21]), SimpleNamespace(type="text", text=raw[21:])])
    assert ask("synthetic source", "Question?", model="synthetic-test-model", client=client).status == "Geen antwoord"


@pytest.mark.parametrize("raw", ["```json\n{}", "```json\n{}\n``` trailing", "```json\n{}\n```\n{}", "````json\n{}\n````"])
def test_incomplete_or_extra_fenced_output_is_not_trimmed_away(raw):
    client = Client(proposal()); client.raw = raw
    with pytest.raises(ValueError):
        ask("synthetic source", "Question?", model="synthetic-test-model", client=client)


@pytest.mark.parametrize("source", ["[Page 1]", "[Page 1]\n \n[Page 2]\n", "\t[Page 12]\t\n", "[Page 1]\r\n[Page 2]\r\n", None])
def test_page_labels_alone_never_start_model_processing(source):
    client = Client(proposal(status="Voldaan", confidence=100))
    with pytest.raises(ValueError, match="Document text is required"):
        ask(source, "Question?", model="synthetic-test-model", client=client)
    assert client.calls == 0


def test_blank_real_pdf_is_refused_before_any_provider_call(tmp_path):
    # A real one-page PDF with an empty content stream, not a mocked extractor.
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>",
        b"<< /Length 0 >>\nstream\n\nendstream"]
    data=bytearray(b"%PDF-1.4\n"); offsets=[0]
    for index,obj in enumerate(objects,1):
        offsets.append(len(data)); data.extend(f"{index} 0 obj\n".encode()+obj+b"\nendobj\n")
    start=len(data); data.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]: data.extend(f"{offset:010d} 00000 n \n".encode())
    data.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode())
    source=tmp_path/"blank.pdf";source.write_bytes(data)
    client=Client(proposal(status="Voldaan",confidence=100))
    with pytest.raises(ValueError, match="no readable text"):
        ask(extract_pdf_text(source), "Question?", model="synthetic-test-model", client=client)
    assert client.calls==0
