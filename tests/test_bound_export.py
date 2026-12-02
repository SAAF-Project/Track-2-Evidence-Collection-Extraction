"""Verify the compatible native export over one captured PDF byte snapshot."""

from hashlib import sha256
import json
import os
import stat
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

import bound_export
import compliance_qa
from synthetic_pdf import intake_pdf


@pytest.fixture
def cli_inputs(tmp_path, monkeypatch):
    pdf = tmp_path / 'source.pdf'
    pdf.write_bytes(intake_pdf('empty-middle'))
    audit = tmp_path / 'audit.jsonl'
    package = tmp_path / 'package.zip'
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'synthetic-only')
    monkeypatch.setenv('SAAF_TRACK2_MODEL', 'synthetic-evidence-model')
    return pdf, audit, package, [str(pdf), 'What is the control?', '--log', str(audit)]


def stub_model(monkeypatch, on_request=lambda: None, stop='end_turn'):
    calls = []

    def create(**request):
        calls.append(request)
        on_request()
        model_json = json.dumps({'status': 'Niet voldaan', 'confidence': 60,
                                 'ai_reasoning': 'Synthetic reply',
                                 'evidence': [{'exact_quote': 'Control B', 'page': 3}]})
        return SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type='text', text=model_json)])

    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    monkeypatch.setitem(sys.modules, 'anthropic', SimpleNamespace(Anthropic=lambda **kwargs: client))
    return calls


def test_bound_export_uses_snapshot_even_if_path_changes(cli_inputs, monkeypatch, capsys):
    source, audit, package, args = cli_inputs
    initial = source.read_bytes()
    # PDF comments preserve visible text but give the file a different identity.
    changed = initial + b'\n% replacement version\n'
    calls = stub_model(monkeypatch, lambda: source.write_bytes(changed))
    assert compliance_qa._cli([*args, '--bound-export', str(package)]) == 0
    stdout = capsys.readouterr().out.encode()
    assert '\n[Page 3]\nControl B' in calls[0]['messages'][0]['content']
    assert calls[0]['model'] == 'synthetic-evidence-model'
    verdict = json.loads(stdout)
    assert json.loads(audit.read_text()) == verdict
    assert verdict['evidence'][0]['page_verified'] is True
    assert stat.S_IMODE(package.stat().st_mode) == 0o600
    with ZipFile(package) as archive:
        assert set(archive.namelist()) == {bound_export.VERDICT, bound_export.MANIFEST}
        assert archive.read(bound_export.VERDICT) == stdout
        manifest = json.loads(archive.read(bound_export.MANIFEST))
    assert manifest['source_sha256'] == sha256(initial).hexdigest()
    assert manifest['verdict_sha256'] == sha256(stdout).hexdigest()
    assert bound_export.read_bound_export(package, initial, source.name)[0] == stdout
    with pytest.raises(bound_export.BoundExportError, match='does not match'):
        bound_export.read_bound_export(package, changed, source.name)


def test_unbound_cli_keeps_legacy_output(cli_inputs, monkeypatch, capsys):
    _, audit, package, args = cli_inputs
    stub_model(monkeypatch)
    assert compliance_qa._cli(args) == 0
    row = json.loads(capsys.readouterr().out)
    assert json.loads(audit.read_text()) == row
    assert row.keys() == compliance_qa.ComplianceVerdict.model_fields.keys()
    assert not package.exists()


@pytest.mark.parametrize('case', ['existing', 'log_collision', 'missing_parent', 'symlink'])
def test_bad_destination_stops_before_model(cli_inputs, case, monkeypatch, capsys):
    _, audit, package, args = cli_inputs
    calls = stub_model(monkeypatch)
    if case == 'existing':
        package.write_bytes(b'keep this file')
    elif case == 'log_collision':
        package = audit
    elif case == 'missing_parent':
        package = audit.parent / 'missing' / package.name
    else:
        package.symlink_to(package.parent / 'absent')
    assert compliance_qa._cli([*args, '--bound-export', str(package)]) == 2
    assert not calls and not audit.exists() and not capsys.readouterr().out
    if case == 'existing':
        assert package.read_bytes() == b'keep this file'


def test_incomplete_and_out_of_scope_never_export(cli_inputs, monkeypatch, capsys):
    source, audit, package, args = cli_inputs
    calls = stub_model(monkeypatch, stop='max_tokens')
    with pytest.raises(ValueError, match='did not complete'):
        compliance_qa._cli([*args, '--bound-export', str(package)])
    assert len(calls) == 1 and not package.exists() and not audit.exists()
    source.write_bytes(intake_pdf('image'))
    assert compliance_qa._cli([*args, '--bound-export', str(package)]) == 2
    assert len(calls) == 1 and not package.exists() and not audit.exists()
    assert not capsys.readouterr().out


def test_a_destination_created_during_assessment_is_preserved(cli_inputs, monkeypatch, capsys):
    _, audit, package, args = cli_inputs
    calls = stub_model(monkeypatch, lambda: package.write_bytes(b'concurrent local writer'))
    assert compliance_qa._cli([*args, '--bound-export', str(package)]) == 2
    assert len(calls) == 1 and package.read_bytes() == b'concurrent local writer'
    assert json.loads(audit.read_text())['status'] == 'Niet voldaan'
    streams = capsys.readouterr()
    assert not streams.out and 'already logged' in streams.err


@pytest.mark.parametrize('alias', ['same_path', 'hard_link', 'symlink'])
@pytest.mark.parametrize('bound', [False, True])
def test_log_cannot_change_the_source_pdf(cli_inputs, monkeypatch, capsys, alias, bound):
    source, audit, package, args = cli_inputs
    original = source.read_bytes()
    mode = stat.S_IMODE(source.stat().st_mode)
    if alias == 'same_path':
        audit = source
    elif alias == 'hard_link':
        os.link(source, audit)
    else:
        audit.symlink_to(source)
    calls = stub_model(monkeypatch)
    options = ['--bound-export', str(package)] if bound else []
    assert compliance_qa._cli([*args[:-1], str(audit), *options]) == 2
    assert not calls and not package.exists()
    assert source.read_bytes() == original and stat.S_IMODE(source.stat().st_mode) == mode
    streams = capsys.readouterr()
    assert not streams.out and 'separate file' in streams.err
