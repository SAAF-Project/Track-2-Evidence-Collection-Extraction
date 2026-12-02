"""Versioned, local Evidence CLI export bound to the bytes read at intake."""

from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZIP_STORED, ZipFile


FORMAT = 'saaf.evidence.cli-bound-export.v1'
MANIFEST = 'source-receipt.json'
VERDICT = 'verdict.json'
VERDICT_LIMIT = 1024 * 1024
MANIFEST_LIMIT = 4096
PACKAGE_LIMIT = VERDICT_LIMIT + MANIFEST_LIMIT + 4096


class BoundExportError(ValueError):
    """The named package cannot establish source binding."""


def receipt_bytes(source: bytes, name: str, verdict: bytes) -> bytes:
    receipt = {'format': FORMAT, 'source_name': name, 'source_sha256': sha256(source).hexdigest(),
               'verdict_sha256': sha256(verdict).hexdigest()}
    return (json.dumps(receipt, sort_keys=True) + '\n').encode('ascii')


def write_bound_export(destination: Path, source: bytes, name: str, verdict: bytes) -> None:
    receipt = receipt_bytes(source, name, verdict)
    if not 0 < len(verdict) <= VERDICT_LIMIT or len(receipt) > MANIFEST_LIMIT:
        raise BoundExportError('Bound export exceeds its supported record size')
    with TemporaryDirectory(dir=destination.parent) as scratch:
        partial = Path(scratch) / 'export.zip'
        with os.fdopen(os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as stream:
            with ZipFile(stream, 'w') as archive:
                archive.writestr(MANIFEST, receipt)
                archive.writestr(VERDICT, verdict)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(partial, destination)


def read_bound_export(package: Path, source: bytes, name: str) -> tuple[bytes, str]:
    """Read the exact verdict and receipt hash from a trusted local CLI export."""
    try:
        with package.open('rb') as stream:
            if os.fstat(stream.fileno()).st_size > PACKAGE_LIMIT:
                raise BoundExportError('Bound export exceeds its supported package size')
            with ZipFile(stream) as archive:
                entries = archive.infolist()
                if len(entries) != 2 or {item.filename for item in entries} != {MANIFEST, VERDICT}:
                    raise BoundExportError('Unexpected bound export members')
                limits = {MANIFEST: MANIFEST_LIMIT, VERDICT: VERDICT_LIMIT}
                if any(item.compress_type != ZIP_STORED or not 0 < item.file_size <= limits[item.filename]
                       for item in entries):
                    raise BoundExportError('Invalid size or storage profile for bound export')
                receipt = archive.read(MANIFEST)
                verdict = archive.read(VERDICT)
    except (BadZipFile, NotImplementedError, RuntimeError, OSError) as error:
        raise BoundExportError('Bound export could not be read') from error
    if receipt != receipt_bytes(source, name, verdict):
        raise BoundExportError('Bound export does not match the PDF or verdict bytes')
    return verdict, sha256(receipt).hexdigest()
