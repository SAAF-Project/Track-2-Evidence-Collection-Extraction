"""Inspect PDF painting operations before treating extracted text as evidence."""

from pdfminer.pdfdevice import PDFDevice
from pdfminer.pdffont import PDFType3Font
from pdfminer.pdfinterp import PDFPageInterpreter
from pdfminer.pdftypes import dict_value, list_value, stream_value
from pdfminer.psparser import literal_name


class UnsupportedPageContent(ValueError):
    """Content falls outside the text-only evidence profile."""


class _TextInspection(PDFDevice):
    def __init__(self, rsrcmgr):
        super().__init__(rsrcmgr)
        self.has_text = False

    def paint_path(self, graphicstate, stroke, fill, evenodd, path):
        if not path:
            return
        if ((stroke and graphicstate.scs.name == "Pattern")
                or (fill and graphicstate.ncs.name == "Pattern")):
            raise UnsupportedPageContent("a painted pattern")
        if stroke or fill:
            raise UnsupportedPageContent("painted vector content")

    def render_string(self, textstate, seq, ncs, graphicstate):
        if not any(isinstance(part, bytes) and part.strip() for part in seq):
            return
        if textstate.render not in (0, 1, 2):
            raise UnsupportedPageContent("invisible or clipping text")
        if isinstance(textstate.font, PDFType3Font):
            raise UnsupportedPageContent("custom drawn font glyphs")
        if ((textstate.render in (0, 2) and ncs.name == "Pattern")
                or (textstate.render in (1, 2) and graphicstate.scs.name == "Pattern")):
            raise UnsupportedPageContent("text painted with a pattern")
        self.has_text = True


class _TextInterpreter(PDFPageInterpreter):
    _inherited_graphics = None

    def subinterp(self):
        nested = super().subinterp()
        nested._inherited_graphics = self.graphicstate.copy()
        return nested

    def init_state(self, ctm):
        super().init_state(ctm)
        if self._inherited_graphics is not None:
            self.graphicstate = self._inherited_graphics

    def do_Do(self, name):
        ref = literal_name(name)
        if ref not in self.xobjmap:
            raise UnsupportedPageContent("an unresolved drawing object")
        obj = stream_value(self.xobjmap[ref])
        subtype = obj.get("Subtype")
        if subtype is None or literal_name(subtype) != "Form" or "BBox" not in obj:
            # Images are handled directly; missing or other subtypes may carry
            # visible content that the layout extractor does not represent.
            raise UnsupportedPageContent("an image or unsupported drawing object")
        super().do_Do(name)

    def do_EI(self, image):
        # The layout interpreter accepts only some inline-image key spellings.
        # The parsed inline image itself is enough to stop text-only ingestion.
        raise UnsupportedPageContent("an inline image")

    def do_Tf(self, fontid, fontsize):
        if literal_name(fontid) not in self.fontmap:
            raise UnsupportedPageContent("an unresolved font")
        super().do_Tf(fontid, fontsize)

    def do_TJ(self, seq):
        if self.textstate.font is None:
            raise UnsupportedPageContent("unreadable text")
        super().do_TJ(seq)

    def do_sh(self, name):
        raise UnsupportedPageContent("painted shading")

    def do_gs(self, name):
        raise UnsupportedPageContent("an unsupported graphics state")

    def do_BDC(self, tag, props):
        if literal_name(tag) == "OC":
            raise UnsupportedPageContent("optional content")
        super().do_BDC(tag, props)

    def do_BMC(self, tag):
        if literal_name(tag) == "OC":
            raise UnsupportedPageContent("optional content")
        super().do_BMC(tag)


def verify_page_painting(page, resources) -> bool:
    """Return whether text was drawn and refuse unsupported visible content."""
    for ref in list_value(page.annots or []):
        annotation = dict_value(ref)
        subtype = annotation.get("Subtype")
        if subtype is None or literal_name(subtype) != "Link" or "AP" in annotation:
            raise UnsupportedPageContent("an annotation with possible visible content")

    with _TextInspection(resources) as inspection:
        _TextInterpreter(resources, inspection).process_page(page)
        return inspection.has_text
