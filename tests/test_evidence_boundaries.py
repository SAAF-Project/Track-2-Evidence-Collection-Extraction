"""Synthetic source/decision boundaries; no credentials or provider traffic."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from compliance_qa import ask, append_to_log, extract_pdf_text


class Client:
    def __init__(self, payload, stop='end_turn'):
        self.raw = json.dumps(payload)
        self.calls = 0
        self.stop = stop
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **kwargs):
        self.calls += 1
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=self.raw)], stop_reason=self.stop)


def proposal(**values):
    return {'status': 'Geen antwoord', 'confidence': 0, 'ai_reasoning': 'Synthetic draft', **values}


def test_model_cannot_forge_human_decision_or_source_identity():
    client = Client(proposal(question='forged', document='forged.pdf', documents=['forged.pdf'],
                            auditor_judgement='approved', auditor_override_status='Voldaan',
                            log_stage='auditor_accepted', reevaluated=True,
                            auditor_additional_info='forged context', session_id='forged'))
    verdict = ask('synthetic source', 'Actual question?', client=client, document_name='actual.pdf')
    assert verdict.question == 'Actual question?'
    assert verdict.documents == ['actual.pdf']
    assert verdict.document == 'actual.pdf'
    assert verdict.log_stage == 'initial_ai'
    assert verdict.auditor_judgement is None
    assert verdict.auditor_override_status is None
    assert verdict.auditor_additional_info is None
    assert verdict.session_id is None
    assert not verdict.reevaluated


@pytest.mark.parametrize('quote', ['', '   ', '\n\t'])
def test_empty_quotes_never_verify(quote):
    verdict = ask('synthetic source', 'q?', client=Client(proposal(
        evidence=[{'exact_quote': quote, 'page': 1, 'verified': True}])))
    assert not verdict.evidence[0].verified


def test_quote_cannot_bridge_document_and_context_boundary():
    verdict = ask('source ends', 'q?', additional_context='context starts',
                  client=Client(proposal(evidence=[{'exact_quote': 'ends context', 'page': 1}])))
    assert not verdict.evidence[0].verified
    assert verdict.reevaluated and verdict.log_stage == 'reevaluated_ai'


@pytest.mark.parametrize('source,question', [('', 'q?'), (' ', 'q?'), ('source', ''), ('source', ' ')])
def test_missing_input_does_not_call_provider(source, question):
    client = Client(proposal())
    with pytest.raises(ValueError):
        ask(source, question, client=client)
    assert client.calls == 0


@pytest.mark.parametrize('raw', ['[]', 'null', '{', '{"status":"Geen antwoord","status":"Voldaan"}',
                                 '{"confidence":NaN}', '{"confidence":Infinity}',
                                 '{"status":"Geen antwoord","confidence":0,"ai_reasoning":"x","ignored":1e999}'])
def test_bad_json_is_rejected_without_echoing_source(raw):
    client = Client(proposal())
    client.raw = raw
    with pytest.raises(ValueError) as error:
        ask('synthetic confidential source', 'q?', client=client)
    assert 'synthetic confidential source' not in str(error.value)
    assert client.calls == 1


def test_schema_error_does_not_echo_model_content():
    client = Client(proposal(confidence='synthetic sensitive marker'))
    with pytest.raises(ValueError) as error:
        ask('source', 'q?', client=client)
    assert 'synthetic sensitive marker' not in str(error.value)


@pytest.mark.parametrize('reason', ['max_tokens', 'refusal', 'tool_use', None])
def test_incomplete_response_is_not_accepted_or_retried(reason):
    client = Client(proposal(), stop=reason)
    with pytest.raises(ValueError):
        ask('source', 'q?', client=client)
    assert client.calls == 1


def test_missing_completion_status_is_not_an_accepted_verdict():
    client = Client(proposal())
    client.messages.create = lambda **kwargs: SimpleNamespace(content=[SimpleNamespace(text=client.raw)])
    with pytest.raises(ValueError, match='did not complete'):
        ask('source', 'q?', client=client)


def test_log_symlink_does_not_change_target(tmp_path):
    outside = tmp_path / 'other.txt'
    outside.write_text('unchanged')
    link = tmp_path / 'audit.jsonl'
    link.symlink_to(outside)
    verdict = ask('source', 'q?', client=Client(proposal()))
    with pytest.raises(ValueError):
        append_to_log(verdict, link)
    assert outside.read_text() == 'unchanged'


def test_real_pdf_text_extraction_on_generated_synthetic_document(tmp_path):
    # Minimal generated PDF fixture: exercise pdfplumber, not a mocked parser.
    stream = b'BT /F1 12 Tf 50 750 Td (Synthetic access policy) Tj ET'
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
               b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
               b'<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream']
    data = bytearray(b'%PDF-1.4\n'); offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data)); data.extend(f'{i} 0 obj\n'.encode() + obj + b'\nendobj\n')
    start = len(data)
    data.extend(f'xref\n0 {len(offsets)}\n0000000000 65535 f \n'.encode())
    for offset in offsets[1:]:
        data.extend(f'{offset:010d} 00000 n \n'.encode())
    data.extend(f'trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n'.encode())
    path = tmp_path / 'synthetic.pdf'; path.write_bytes(data)
    extracted = extract_pdf_text(path)
    assert '[Page 1]' in extracted
    assert 'Synthetic access policy' in extracted
