def policy_pdf(clause: str) -> bytes:
    # Minimal generated PDF fixture: exercise pdfplumber, not a mocked parser.
    stream = b'BT /F1 12 Tf 50 750 Td (' + clause.encode('ascii') + b') Tj ET'
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
               b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
               b'<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream']
    return _pdf(objects)


def _pdf(objects):
    data = bytearray(b'%PDF-1.4\n'); offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data)); data.extend(f'{i} 0 obj\n'.encode() + obj + b'\nendobj\n')
    start = len(data)
    data.extend(f'xref\n0 {len(offsets)}\n0000000000 65535 f \n'.encode())
    for offset in offsets[1:]:
        data.extend(f'{offset:010d} 00000 n \n'.encode())
    data.extend(f'trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n'.encode())
    return bytes(data)


def _stream(contents: bytes, properties: bytes = b"") -> bytes:
    length = str(len(contents)).encode("ascii")
    return b"<< " + properties + b" /Length " + length + b" >>\nstream\n" + contents + b"\nendstream"


def intake_pdf(variant: str) -> bytes:
    """Body text plus optional invoked or unused resources in an actual PDF."""
    opener = b"BT /F1 12 Tf 40 150 Td (Control A) Tj ET"
    body = {
        "unused-resources": [opener],
        "unused-pattern-color": [opener + b" /Pattern cs /Tile scn"],
        "empty-middle": [opener, b"q Q BT ET", opener.replace(b"Control A", b"Control B")],
        "page-reference": [
            opener + b" BT /F1 12 Tf 40 125 Td ([Page 3]) Tj 0 -18 Td (First page only) Tj"
                     b" 0 -18 Td (Shared words) Tj ET",
            b"q Q BT ET",
            opener.replace(b"Control A", b"Control B") + b" BT /F1 12 Tf 40 125 Td (Shared words) Tj ET",
        ],
        "image": [opener + b" q 90 0 0 40 40 65 cm /Picture Do Q"],
        "image-page": [opener, b"q 90 0 0 40 40 65 cm /Picture Do Q"],
        "image-in-form": [opener + b" /Wrapped Do"],
        "pattern": [opener + b" /Pattern cs /Tile scn 40 65 90 40 re f"],
        "pattern-inherited-by-form": [opener + b" /Pattern cs /Tile scn /Shape Do"],
        "vector-content": [opener + b" 40 65 90 40 re f"],
        "invisible-text": [opener + b" BT /F1 12 Tf 3 Tr 40 100 Td (Control B) Tj ET"],
        "inline-image": [opener + b" q 90 0 0 40 40 65 cm BI /W 2 /H 2 /BPC 8 /CS /G ID \x00\xff\xff\x00\nEI Q"],
        "inline-image-full-keys": [opener + b" q 90 0 0 40 40 65 cm"
                                   b" BI /Width 2 /Height 2 /BitsPerComponent 8 /ColorSpace /DeviceGray"
                                   b" ID \x00\xff\xff\x00\nEI Q"],
        "unknown-xobject": [opener + b" /Missing Do"],
        "missing-font": [opener, b"BT /Missing 12 Tf 40 150 Td (Control B) Tj ET"],
    }
    # One page below may intentionally have no readable text; the dictionary
    # still lists image and pattern resources in every page.
    resources = b"<< /Font << /F1 3 0 R >> /XObject << /Picture 4 0 R /Wrapped 5 0 R /Shape 7 0 R >> /Pattern << /Tile 6 0 R >> >>"
    form = b"/Type /XObject /Subtype /Form /BBox [0 0 200 200]"
    streams = body[variant]
    kids = b" ".join(f"{8+2*i} 0 R".encode() for i in range(len(streams)))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [ " + kids + b" ] /Count " + str(len(streams)).encode() + b" >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        _stream(b"\x00\xff\xff\x00", b"/Type /XObject /Subtype /Image /Width 2 /Height 2 /ColorSpace /DeviceGray /BitsPerComponent 8"),
        _stream(b"q 90 0 0 40 40 65 cm /Picture Do Q", form + b" /Resources << /XObject << /Picture 4 0 R >> >>"),
        _stream(b"q 20 0 0 10 0 0 cm /Picture Do Q", b"/Type /Pattern /PatternType 1 /PaintType 1 /TilingType 1 /BBox [0 0 20 10] /XStep 20 /YStep 10 /Resources << /XObject << /Picture 4 0 R >> >>"),
        _stream(b"40 65 90 40 re f", form + b" /Resources << >>"),
    ]
    for i, contents in enumerate(streams):
        ref = str(9+2*i).encode()
        objects.extend([b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Resources "
                        + resources + b" /Contents " + ref + b" 0 R >>", _stream(contents)])
    return _pdf(objects)
