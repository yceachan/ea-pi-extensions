---
name: fedora-write-docx
description: >-
  Author and edit Microsoft Office-compatible .docx files in Python on Fedora
  (using python-docx + lxml) and render them to PDF with real Microsoft Word on
  the Windows host `xiaoxin` over SSH for 100% authentic Word pagination,
  Chinese/Latin typography, field/TOC calculation, and visual QA.
  Use on Fedora whenever creating, updating, formatting, or verifying Word
  (.docx) documents where final MS Word layout fidelity matters (reports,
  coursework, papers, specs, templates, contracts).
  Do NOT sync this skill to xiaoxin (Fedora-only workflow).
---

# Fedora Write DOCX + Xiaoxin Word PDF Render

Generate clean OOXML `.docx` files programmatically in Python on Fedora, then
render them with **real Microsoft Word on `xiaoxin`** over SSH to verify exact
Word layout, update TOC/page-number fields, and produce authentic Word PDFs.

Never rely on LibreOffice alone to judge final MS Word pagination or Chinese
typography — LibreOffice's layout engine and font metrics differ from MS Word.

---

## Architecture & Closed-Loop Workflow

1. **Author `.docx` on Fedora (Python)**
   - Prefer starting from a user-supplied Word `.docx` template when one exists
     (preserves exact styles, headers/footers, margins, and document grid).
   - When creating from scratch, write a reproducible Python generator script
     using `python-docx` + `lxml` (and optionally import helpers from
     [docx_helpers.py](./scripts/docx_helpers.py)).
   - Follow [python-docx-gotchas.md](./references/python-docx-gotchas.md) for
     A4 page setup, dual CJK + Latin fonts (`w:eastAsia` + `w:ascii`/`w:hAnsi`),
     table column widths/borders/header repeat, heading `keep_with_next`, page
     numbers, and native TOC fields.

2. **Render PDF with Real MS Word on `xiaoxin`**
   Run [render_docx_xiaoxin.py](./scripts/render_docx_xiaoxin.py):

   ```bash
   python3 ~/.agents/skills/fedora-write-docx/scripts/render_docx_xiaoxin.py \
     path/to/doc.docx \
     -o path/to/doc.pdf \
     --png-dir /tmp/doc_preview
   ```

   If the document contains a Table of Contents, cross-references, or dynamic
   fields and you want Word's calculated field values saved back into the
   `.docx`, add `--in-place` (or `--save-docx path/to/updated.docx`):

   ```bash
   python3 ~/.agents/skills/fedora-write-docx/scripts/render_docx_xiaoxin.py \
     path/to/doc.docx \
     -o path/to/doc.pdf \
     --in-place \
     --png-dir /tmp/doc_preview
   ```

   What the renderer does automatically:
   - Uploads the `.docx` to a unique temp directory on `xiaoxin` via `scp`.
   - Runs Microsoft Word COM inside the active Windows desktop session via a
     transient Scheduled Task executing `wscript.exe //B //Nologo` (Windows GUI
     subsystem, so it **never** spawns a console, `conhost.exe`, or Windows
     Terminal tab) with `-LogonType Interactive`, `-AllowStartIfOnBatteries`,
     and `-DontStopIfGoingOnBatteries` to avoid the Windows OpenSSH Session 0
     COM hang — without flashing windows or touching the user's open Word
     documents.
   - Updates all fields (body, headers, footers, footnotes, TOC, TOF) and
     exports a print-quality PDF with heading bookmarks.
   - Downloads the PDF (and optional field-updated `.docx`), cleans up remote
     temp files and the transient task, and renders PNG pages locally with
     `pdftoppm` when `--png-dir` is given.

3. **Visual QA & Iteration**
   - Inspect every rendered PNG page in `--png-dir` using `read_file`.
   - Check specifically for:
     - Awkward page breaks, orphan headings, or trailing 1–2 line overflow pages
     - Table column wrapping, cramped cells, or split rows across pages
     - Chinese/English font consistency (no unintended fallback to Calibri/SimSun)
     - Header/footer alignment and `PAGE`/`NUMPAGES` accuracy
     - TOC entries and page numbers populated properly (when TOC is present)
   - Fix issues in the Python generator script and re-run step 2 until every
     page looks clean.

---

## CLI Reference: `render_docx_xiaoxin.py`

```text
render_docx_xiaoxin.py <input.docx>
  -o, --output <out.pdf>     Output PDF path (default: <input stem>.pdf)
  --in-place                 Save field-updated .docx back over <input.docx>
  --save-docx <out.docx>     Save field-updated .docx to a separate path
  --no-update-fields         Skip updating fields/TOC before PDF export
  --png-dir <dir>            Also rasterize PDF pages to PNGs via pdftoppm
  --dpi <int>                PNG rasterization DPI (default: 150)
  --host <ssh_host>          SSH host alias (default: xiaoxin)
  --timeout <seconds>        Remote Word render timeout (default: 120)
  --keep-remote              Keep remote temp dir for debugging
```

---

## Troubleshooting

- **`xiaoxin` unreachable / SSH timeout**: Check `ssh xiaoxin echo ok` (note
  `~/.ssh/config` falls back via `vps` when LAN `192.168.1.103:4396` is down).
  If offline, report clearly; you may use `libreoffice --headless --convert-to pdf`
  **only as a rough structural check**, and explicitly warn the user that final
  Word rendering has not been verified.
- **No active interactive desktop session on `xiaoxin`**: Word COM requires an
  interactive logon session for the target user (`query user` on `xiaoxin`). If
  the script reports the scheduled task failed or timed out without starting,
  check whether `yceachan` is logged into the desktop on `xiaoxin`.
- **Never run `Word.Application` COM directly inside SSH Session 0**: It will
  hang invisibly waiting for an interactive desktop. Always go through
  `render_docx_xiaoxin.py`.
