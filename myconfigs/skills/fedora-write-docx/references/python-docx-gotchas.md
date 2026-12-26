# python-docx → Microsoft Word High-Fidelity Gotchas

Concise checklist of OOXML pitfalls where code looks right in Python (or
LibreOffice) but breaks when rendered in Microsoft Word on Windows.

## 1. Paper Size Defaults to US Letter
`python-docx` creates sections with US Letter (`8.5" × 11"`). For Chinese or
international A4 documents, always explicitly set `21.0 cm × 29.7 cm`
(`configure_a4(doc)`).

## 2. Chinese + Latin Dual Fonts (`w:rFonts`)
Setting `run.font.name = "宋体"` only writes `w:ascii` and `w:hAnsi` — MS Word
ignores it for Chinese characters and falls back to the theme's East Asian font.
Always set **all four** attributes on `w:rFonts`:
- `w:eastAsia` → Chinese font (e.g. `"宋体"`, `"黑体"`, `"微软雅黑"`, `"仿宋"`, `"楷体"`)
- `w:ascii`, `w:hAnsi`, `w:cs` → Latin font (e.g. `"Times New Roman"`, `"Arial"`, `"Calibri"`)

Apply `set_font()` to the `Normal` style and heading styles first, and to any
custom runs.

## 3. Built-in Heading Styles Carry Theme Colors & Fonts
Word's default `Heading 1/2/3` styles use theme blue + Calibri/等线. If your
document needs black academic/formal headings, override `doc.styles["Heading 1"]`
(and 2/3) explicitly with `set_font(..., color_rgb=(0, 0, 0))` and set
`paragraph_format.keep_with_next = True` so a heading never sits alone at the
bottom of a page.

## 4. Tables: Always Fix Layout & Guard Page Breaks
- Set `<w:tblLayout w:type="fixed"/>` and assign widths on every cell (Word
  ignores column-level widths alone in several versions).
- Add `<w:cantSplit/>` on `<w:trPr>` so a table row is not sliced across two
  pages.
- Add `<w:tblHeader/>` on the header row's `<w:trPr>` so multi-page tables
  repeat their header automatically.
- Keep total column widths strictly `<= page_width - left_margin - right_margin`
  (for standard A4 with 3.18 cm left/right margins, usable width is `14.64 cm`).

## 5. Native Word Fields (TOC, Page Numbers, Cross-References)
- `python-docx` creates field XML, not rendered field values.
- Always run `render_docx_xiaoxin.py --in-place` (or `--save-docx`) so real MS
  Word calculates exact page numbers and populates the TOC before final export.
- Avoid setting `<w:updateFields w:val="true"/>` when automating Word COM —
  Word pops up a blocking modal prompt on open even with `DisplayAlerts=0`.
  (`render_docx_xiaoxin.py` also strips `<w:updateFields/>` automatically when
  staging external `.docx` files so it will never hang.)

## 6. Editing Existing Templates
When modifying a template `.docx`:
- Avoid deleting and recreating paragraphs that carry complex style/numbering
  XML when replacing `p.text` or individual runs suffices.
- Preserve existing styles by referencing `style="Heading 1"` (or the template's
  exact style name) rather than manually faking headings with bold Normal text
  — Word's TOC and PDF bookmarks depend on outline levels (`Heading 1..9`).

## 7. Images
- Always pass an explicit `width=Cm(...)` bounded by the printable text width
  (e.g. `<= 14.0 cm` on standard A4) so wide screenshots don't clip off the right
  margin.
- Set `keep_with_next = True` on the figure paragraph (if caption is below) or
  on the caption paragraph (if caption is above) so image and caption stay on
  the same page.
