"""Reusable python-docx helpers tuned for authentic Microsoft Word rendering."""

from __future__ import annotations

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor


def configure_a4(
    doc,
    top_cm: float = 2.54,
    bottom_cm: float = 2.54,
    left_cm: float = 3.18,
    right_cm: float = 3.18,
    section_index: int = 0,
):
    """Set A4 paper size (21.0 x 29.7 cm) and margins (defaults match Word Normal)."""
    sec = doc.sections[section_index]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.top_margin = Cm(top_cm)
    sec.bottom_margin = Cm(bottom_cm)
    sec.left_margin = Cm(left_cm)
    sec.right_margin = Cm(right_cm)
    return sec


def set_font(
    target,
    east_asia: str = "宋体",
    latin: str = "Times New Roman",
    size_pt: float | None = None,
    bold: bool | None = None,
    italic: bool | None = None,
    color_rgb: tuple[int, int, int] | None = None,
):
    """Set dual CJK + Latin fonts reliably on a python-docx Run or Style."""
    font = target.font
    font.name = latin
    if size_pt is not None:
        font.size = Pt(size_pt)
    if bold is not None:
        font.bold = bold
    if italic is not None:
        font.italic = italic
    if color_rgb is not None:
        font.color.rgb = RGBColor(*color_rgb)

    rPr = target._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), latin)
    rFonts.set(qn("w:hAnsi"), latin)
    rFonts.set(qn("w:cs"), latin)
    rFonts.set(qn("w:eastAsia"), east_asia)


def set_paragraph_format(
    paragraph,
    before_pt: float | None = None,
    after_pt: float | None = None,
    line_spacing: float | None = None,
    first_line_indent_cm: float | None = None,
    keep_with_next: bool | None = None,
    keep_together: bool | None = None,
):
    """Apply common paragraph layout settings cleanly."""
    pf = paragraph.paragraph_format
    if before_pt is not None:
        pf.space_before = Pt(before_pt)
    if after_pt is not None:
        pf.space_after = Pt(after_pt)
    if line_spacing is not None:
        pf.line_spacing = line_spacing
    if first_line_indent_cm is not None:
        pf.first_line_indent = Cm(first_line_indent_cm)
    if keep_with_next is not None:
        pf.keep_with_next = keep_with_next
    if keep_together is not None:
        pf.keep_together = keep_together


def style_table(
    table,
    col_widths_cm: list[float] | None = None,
    border_color: str = "BFBFBF",
    header_fill: str | None = "D9E2F3",
    cell_margin_cm: tuple[float, float, float, float] = (0.12, 0.12, 0.18, 0.18),
    repeat_header: bool = True,
    prevent_row_split: bool = True,
):
    """Apply fixed-layout borders, padding, header shading, and pagination guards."""
    tblPr = table._tbl.tblPr

    # Fixed column layout prevents Word from unpredictably resizing columns.
    tblLayout = tblPr.find(qn("w:tblLayout"))
    if tblLayout is None:
        tblLayout = OxmlElement("w:tblLayout")
        tblPr.append(tblLayout)
    tblLayout.set(qn("w:type"), "fixed")

    # Clean thin borders.
    old_borders = tblPr.find(qn("w:tblBorders"))
    if old_borders is not None:
        tblPr.remove(old_borders)
    borders_xml = (
        f'<w:tblBorders {nsdecls("w")}>'
        f'  <w:top w:val="single" w:sz="6" w:space="0" w:color="{border_color}"/>'
        f'  <w:bottom w:val="single" w:sz="6" w:space="0" w:color="{border_color}"/>'
        f'  <w:left w:val="single" w:sz="4" w:space="0" w:color="{border_color}"/>'
        f'  <w:right w:val="single" w:sz="4" w:space="0" w:color="{border_color}"/>'
        f'  <w:insideH w:val="single" w:sz="4" w:space="0" w:color="{border_color}"/>'
        f'  <w:insideV w:val="single" w:sz="4" w:space="0" w:color="{border_color}"/>'
        f"</w:tblBorders>"
    )
    tblPr.append(parse_xml(borders_xml))

    # Default cell margins (top, bottom, left, right in dxa; 1 cm ≈ 567 dxa).
    top, bottom, left, right = (int(round(x * 567)) for x in cell_margin_cm)
    old_mar = tblPr.find(qn("w:tblCellMar"))
    if old_mar is not None:
        tblPr.remove(old_mar)
    mar_xml = (
        f'<w:tblCellMar {nsdecls("w")}>'
        f'  <w:top w:w="{top}" w:type="dxa"/>'
        f'  <w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'  <w:left w:w="{left}" w:type="dxa"/>'
        f'  <w:right w:w="{right}" w:type="dxa"/>'
        f"</w:tblCellMar>"
    )
    tblPr.append(parse_xml(mar_xml))

    if col_widths_cm:
        table.autofit = False
        for row in table.rows:
            for idx, width in enumerate(col_widths_cm):
                if idx < len(row.cells):
                    row.cells[idx].width = Cm(width)

    for row_idx, row in enumerate(table.rows):
        trPr = row._tr.get_or_add_trPr()
        if prevent_row_split and trPr.find(qn("w:cantSplit")) is None:
            trPr.append(OxmlElement("w:cantSplit"))
        if repeat_header and row_idx == 0 and trPr.find(qn("w:tblHeader")) is None:
            trPr.append(OxmlElement("w:tblHeader"))
        if header_fill and row_idx == 0:
            for cell in row.cells:
                tcPr = cell._tc.get_or_add_tcPr()
                shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{header_fill}"/>')
                tcPr.append(shd)


def _append_field(paragraph, instr: str, east_asia: str, latin: str, size_pt: float):
    def _styled_run():
        r = paragraph.add_run()
        set_font(r, east_asia=east_asia, latin=latin, size_pt=size_pt)
        return r

    r_begin = _styled_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    r_begin._r.append(fld_begin)

    r_instr = _styled_run()
    instr_el = OxmlElement("w:instrText")
    instr_el.set(qn("xml:space"), "preserve")
    instr_el.text = f" {instr} "
    r_instr._r.append(instr_el)

    r_sep = _styled_run()
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    r_sep._r.append(fld_sep)

    r_end = _styled_run()
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    r_end._r.append(fld_end)


def add_page_number_footer(
    section,
    prefix: str = "第 ",
    middle: str = " 页 / 共 ",
    suffix: str = " 页",
    east_asia: str = "宋体",
    latin: str = "Times New Roman",
    size_pt: float = 9.0,
):
    """Add centered `PAGE / NUMPAGES` footer to a section."""
    footer = section.footer
    p = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r1 = p.add_run(prefix)
    set_font(r1, east_asia=east_asia, latin=latin, size_pt=size_pt)
    _append_field(p, "PAGE", east_asia, latin, size_pt)
    r2 = p.add_run(middle)
    set_font(r2, east_asia=east_asia, latin=latin, size_pt=size_pt)
    _append_field(p, "NUMPAGES", east_asia, latin, size_pt)
    r3 = p.add_run(suffix)
    set_font(r3, east_asia=east_asia, latin=latin, size_pt=size_pt)
    return p


def enable_update_fields_on_open(doc):
    """Set <w:updateFields w:val="true"/> in word/settings.xml."""
    settings = doc.settings.element
    existing = settings.find(qn("w:updateFields"))
    if existing is None:
        el = OxmlElement("w:updateFields")
        el.set(qn("w:val"), "true")
        settings.append(el)
    else:
        existing.set(qn("w:val"), "true")


def add_toc(doc, title: str | None = "目录", levels: str = "1-3"):
    """Insert a native Word TOC field (populated when rendered on xiaoxin).

    Note: Does NOT set <w:updateFields w:val="true"/> because that causes MS Word
    to pop up a modal confirmation dialog on open. Run render_docx_xiaoxin.py
    with --in-place so Word updates the TOC silently and saves real page numbers.
    """
    if title:
        p_title = doc.add_paragraph()
        p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_title = p_title.add_run(title)
        set_font(r_title, east_asia="黑体", latin="Times New Roman", size_pt=14, bold=True)
        set_paragraph_format(p_title, before_pt=0, after_pt=12, keep_with_next=True)

    p = doc.add_paragraph()
    _append_field(p, f'TOC \\o "{levels}" \\h \\z \\u', "宋体", "Times New Roman", 10.5)
    return p
