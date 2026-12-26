#!/usr/bin/python3
"""Render a Fedora .docx to authentic MS Word PDF via SSH to Windows host `xiaoxin`.

Works around Windows OpenSSH Session 0 COM isolation by running Microsoft Word
inside the logged-in user's interactive desktop session via a transient
Scheduled Task (with battery flags enabled), then cleans up both the task and
remote temporary files.
"""

from __future__ import annotations

import argparse
import base64
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile


SSH_OPTS = [
    "-o", "BatchMode=yes",
    "-o", "ConnectTimeout=10",
    "-o", "ServerAliveInterval=5",
    "-o", "ServerAliveCountMax=3",
]

UPDATE_FIELDS_RE = re.compile(rb"<w:updateFields\b[^>]*/>|<w:updateFields\b[^>]*>.*?</w:updateFields>", re.DOTALL)


def stage_docx_without_update_prompt(src: Path, dst: Path) -> None:
    """Copy .docx to dst while stripping <w:updateFields/> from word/settings.xml.

    Word displays a blocking modal dialog on Documents.Open() when updateFields is
    enabled, even with DisplayAlerts=0. Since this script updates all fields via
    COM explicitly, stripping updateFields avoids silent hangs.
    """
    with zipfile.ZipFile(src, "r") as zin, zipfile.ZipFile(dst, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == "word/settings.xml":
                data = UPDATE_FIELDS_RE.sub(b"", data)
            zout.writestr(info, data)


def run_remote_ps(host: str, script: str, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    cmd = ["ssh", *SSH_OPTS, host, "powershell", "-NoProfile", "-EncodedCommand", encoded]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def scp_transfer(src: str, dst: str, timeout: int = 120) -> None:
    cmd = ["scp", *SSH_OPTS, src, dst]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(f"scp failed ({src} -> {dst}): {detail}")


def to_scp_path(win_path: str) -> str:
    return win_path.replace("\\", "/")


def prepare_remote_dir(host: str, job_id: str) -> tuple[str, str]:
    ps = f"""
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$work = Join-Path $env:TEMP "fedora_docx_render_{job_id}"
New-Item -ItemType Directory -Force -Path $work | Out-Null
$userId = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
Write-Output ("WORK_DIR=" + $work)
Write-Output ("USER_ID=" + $userId)
"""
    proc = run_remote_ps(host, ps, timeout=30)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(f"Failed to prepare remote workspace on {host}: {detail}")
    work_dir = ""
    user_id = ""
    for line in proc.stdout.splitlines():
        if line.startswith("WORK_DIR="):
            work_dir = line.split("=", 1)[1].strip()
        elif line.startswith("USER_ID="):
            user_id = line.split("=", 1)[1].strip()
    if not work_dir or not user_id:
        raise RuntimeError(f"Unexpected remote probe output:\n{proc.stdout}\n{proc.stderr}")
    return work_dir, user_id


def cleanup_remote(host: str, work_dir: str, task_name: str) -> None:
    ps = f"""
$ErrorActionPreference = "SilentlyContinue"
$ProgressPreference = "SilentlyContinue"
Unregister-ScheduledTask -TaskName "{task_name}" -Confirm:$false | Out-Null
if (Test-Path "{work_dir}") {{ Remove-Item "{work_dir}" -Recurse -Force }}
"""
    try:
        run_remote_ps(host, ps, timeout=20)
    except Exception:
        pass


def _vbs_escape(value: str) -> str:
    return value.replace('"', '""')


def build_render_vbs(
    work_dir: str,
    update_fields: bool,
    save_docx: bool,
) -> bytes:
    read_only = "False" if save_docx else "True"
    do_update = "True" if update_fields else "False"
    do_save = "True" if save_docx else "False"

    docx_win = _vbs_escape(f"{work_dir}\\input.docx")
    pdf_win = _vbs_escape(f"{work_dir}\\output.pdf")
    log_win = _vbs_escape(f"{work_dir}\\render.log")
    word_pid_win = _vbs_escape(f"{work_dir}\\word.pid")
    worker_pid_win = _vbs_escape(f"{work_dir}\\worker.pid")
    done_win = _vbs_escape(f"{work_dir}\\render.done")

    # Run inside Windows Script Host GUI subsystem (wscript.exe //B //Nologo)
    # so Task Scheduler NEVER allocates a console, conhost.exe, OpenConsole.exe,
    # or Windows Terminal window/tab in the interactive desktop session.
    inner_vbs = f"""Option Explicit

Dim fso, wmi, logLines, status
Set fso = CreateObject("Scripting.FileSystemObject")
Set wmi = GetObject("winmgmts:\\\\.\\root\\cimv2")
logLines = ""
status = "ERROR"

Sub AddLog(msg)
    If Len(logLines) > 0 Then
        logLines = logLines & vbCrLf & msg
    Else
        logLines = msg
    End If
End Sub

Sub WriteTextFile(path, text)
    Dim st
    Set st = CreateObject("ADODB.Stream")
    st.Type = 2
    st.Charset = "utf-8"
    st.Open
    st.WriteText text
    st.SaveToFile path, 2
    st.Close
End Sub

Function SnapshotPids(procName)
    Dim dict, procs, p
    Set dict = CreateObject("Scripting.Dictionary")
    Set procs = wmi.ExecQuery("SELECT ProcessId FROM Win32_Process WHERE Name = '" & procName & "'")
    For Each p In procs
        dict(CStr(p.ProcessId)) = True
    Next
    Set SnapshotPids = dict
End Function

Function FindSelfPidAndSession()
    Dim procs, p
    Set procs = wmi.ExecQuery("SELECT ProcessId, SessionId, CommandLine FROM Win32_Process WHERE Name = 'wscript.exe'")
    For Each p In procs
        If Not IsNull(p.CommandLine) Then
            If InStr(1, p.CommandLine, "{_vbs_escape(work_dir)}", vbTextCompare) > 0 Then
                FindSelfPidAndSession = CStr(p.ProcessId) & "|" & CStr(p.SessionId)
                Exit Function
            End If
        End If
    Next
    FindSelfPidAndSession = "|"
End Function

Dim selfInfo, selfParts, selfPid, selfSession
selfInfo = FindSelfPidAndSession()
selfParts = Split(selfInfo, "|")
selfPid = selfParts(0)
selfSession = selfParts(1)
If Len(selfPid) > 0 Then
    WriteTextFile "{worker_pid_win}", selfPid
    AddLog "WORKER_PID=" & selfPid
End If
AddLog "SESSION_ID=" & selfSession

Dim wordApp, doc, beforePids, afterPids, k, newPids
Set wordApp = Nothing
Set doc = Nothing

On Error Resume Next
Set beforePids = SnapshotPids("WINWORD.EXE")
Set wordApp = CreateObject("Word.Application")
If Err.Number <> 0 Then
    AddLog "ERROR_DETAIL=CreateObject(Word.Application) failed: " & Err.Number & " " & Err.Description
    Err.Clear
Else
    Set afterPids = SnapshotPids("WINWORD.EXE")
    newPids = ""
    For Each k In afterPids.Keys
        If Not beforePids.Exists(k) Then
            If Len(newPids) > 0 Then newPids = newPids & ","
            newPids = newPids & k
        End If
    Next
    If Len(newPids) > 0 Then
        WriteTextFile "{word_pid_win}", newPids
        AddLog "WORD_PID=" & newPids
    End If

    wordApp.Visible = False
    wordApp.DisplayAlerts = 0
    AddLog "WORD_VERSION=" & CStr(wordApp.Version)

    Set doc = wordApp.Documents.Open("{docx_win}", False, {read_only}, False)
    If Err.Number <> 0 Or (doc Is Nothing) Then
        AddLog "ERROR_DETAIL=Documents.Open failed: " & Err.Number & " " & Err.Description
        Err.Clear
    Else
        If {do_update} Then
            doc.Repaginate
            Err.Clear

            Dim story, curr
            For Each story In doc.StoryRanges
                Set curr = story
                Do While Not (curr Is Nothing)
                    curr.Fields.Update
                    Err.Clear
                    Set curr = curr.NextStoryRange
                Loop
            Next

            doc.Fields.Update
            Err.Clear

            Dim toc, tof
            For Each toc In doc.TablesOfContents
                toc.Update
                Err.Clear
            Next
            For Each tof In doc.TablesOfFigures
                tof.Update
                Err.Clear
            Next

            doc.Repaginate
            Err.Clear

            If {do_save} Then
                doc.Save
                If Err.Number <> 0 Then
                    AddLog "ERROR_DETAIL=doc.Save failed: " & Err.Number & " " & Err.Description
                    Err.Clear
                Else
                    AddLog "DOCX_SAVED=True"
                End If
            End If
        End If

        ' wdExportFormatPDF = 17
        doc.ExportAsFixedFormat "{pdf_win}", 17
        If Err.Number <> 0 Then
            AddLog "ERROR_DETAIL=ExportAsFixedFormat failed: " & Err.Number & " " & Err.Description
            Err.Clear
        ElseIf Not fso.FileExists("{pdf_win}") Then
            AddLog "ERROR_DETAIL=ExportAsFixedFormat completed but PDF file was not created."
        Else
            AddLog "PDF_BYTES=" & CStr(fso.GetFile("{pdf_win}").Size)
            status = "OK"
        End If
    End If
End If

If Not (doc Is Nothing) Then
    doc.Close False
    Err.Clear
    Set doc = Nothing
End If
If Not (wordApp Is Nothing) Then
    wordApp.Quit
    Err.Clear
    Set wordApp = Nothing
End If

AddLog "STATUS=" & status
WriteTextFile "{log_win}", logLines
WriteTextFile "{done_win}", status
"""
    return inner_vbs.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-16")


def render_on_xiaoxin(
    host: str,
    work_dir: str,
    user_id: str,
    task_name: str,
    timeout: int,
) -> list[str]:
    runner_ps = f"""
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$work = "{work_dir}"
$scriptPath = Join-Path $work "render.vbs"
$logPath = Join-Path $work "render.log"
$wordPidPath = Join-Path $work "word.pid"
$workerPidPath = Join-Path $work "worker.pid"
$donePath = Join-Path $work "render.done"

$taskName = "{task_name}"
$wscriptExe = Join-Path $env:SystemRoot "System32\\wscript.exe"
$action = New-ScheduledTaskAction -Execute $wscriptExe -Argument "//B //Nologo `"$scriptPath`""
$principal = New-ScheduledTaskPrincipal -UserId "{user_id}" -LogonType Interactive
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName $taskName -Action $action -Principal $principal -Settings $settings -Force | Out-Null
try {{
    Start-ScheduledTask -TaskName $taskName
    $deadline = (Get-Date).AddSeconds({timeout})
    while (-not (Test-Path $donePath) -and (Get-Date) -lt $deadline) {{
        Start-Sleep -Milliseconds 300
    }}
    if (-not (Test-Path $donePath)) {{
        foreach ($pf in @($wordPidPath, $workerPidPath)) {{
            if (Test-Path $pf) {{
                (Get-Content $pf -Raw) -split "[^0-9]+" | ForEach-Object {{
                    if ($_.Trim() -match "^\\d+$") {{
                        Stop-Process -Id ([int]$_.Trim()) -Force -ErrorAction SilentlyContinue
                    }}
                }}
            }}
        }}
        Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue | Out-Null
    }}
    $info = Get-ScheduledTaskInfo -TaskName $taskName -ErrorAction SilentlyContinue
    if ($null -ne $info) {{
        Write-Output ("TASK_LAST_RESULT=0x{{0:X}}" -f $info.LastTaskResult)
    }}
    if (Test-Path $logPath) {{
        Get-Content -Path $logPath -Encoding UTF8
    }}
    if (-not (Test-Path $donePath)) {{
        Write-Output "STATUS=TIMEOUT"
        Write-Output "ERROR_DETAIL=Interactive scheduled task did not finish within {timeout}s (check if user desktop session is logged in on xiaoxin)."
    }}
}} finally {{
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue | Out-Null
}}
"""
    proc = run_remote_ps(host, runner_ps, timeout=timeout + 30)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(f"Remote render orchestration failed: {detail}")
    return proc.stdout.splitlines()


def rasterize_pdf(pdf_path: Path, png_dir: Path, dpi: int) -> list[Path]:
    pdftoppm = shutil.which("pdftoppm")
    if not pdftoppm:
        raise RuntimeError("pdftoppm not found on Fedora (install poppler-utils).")
    png_dir.mkdir(parents=True, exist_ok=True)
    for old in png_dir.glob("page-*.png"):
        old.unlink()
    prefix = png_dir / "page"
    proc = subprocess.run(
        [pdftoppm, "-png", "-r", str(dpi), str(pdf_path), str(prefix)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"pdftoppm failed: {(proc.stderr or proc.stdout).strip()}")
    return sorted(png_dir.glob("page-*.png"))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render a local .docx to authentic MS Word PDF via SSH to xiaoxin."
    )
    parser.add_argument("input", type=Path, help="Input .docx file on Fedora.")
    parser.add_argument(
        "-o", "--output", type=Path, default=None,
        help="Output PDF path (default: <input stem>.pdf alongside input).",
    )
    save_group = parser.add_mutually_exclusive_group()
    save_group.add_argument(
        "--in-place", action="store_true",
        help="Save the Word field-updated .docx back over the input file.",
    )
    save_group.add_argument(
        "--save-docx", type=Path, default=None,
        help="Save the Word field-updated .docx to a separate path.",
    )
    parser.add_argument(
        "--no-update-fields", action="store_true",
        help="Do not update Word fields/TOC before exporting PDF.",
    )
    parser.add_argument(
        "--png-dir", type=Path, default=None,
        help="Optional directory to render PDF pages to PNGs via pdftoppm for visual QA.",
    )
    parser.add_argument(
        "--dpi", type=int, default=150,
        help="DPI for --png-dir rasterization (default: 150).",
    )
    parser.add_argument(
        "--host", default="xiaoxin",
        help="SSH host alias for the Windows render machine (default: xiaoxin).",
    )
    parser.add_argument(
        "--timeout", type=int, default=120,
        help="Remote Word render timeout in seconds (default: 120).",
    )
    parser.add_argument(
        "--keep-remote", action="store_true",
        help="Keep remote temp directory on xiaoxin for debugging.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    input_path = args.input.resolve()
    if not input_path.is_file():
        print(f"Error: input file not found: {input_path}", file=sys.stderr)
        return 1

    output_pdf = (args.output.resolve() if args.output else input_path.with_suffix(".pdf"))
    output_pdf.parent.mkdir(parents=True, exist_ok=True)

    save_docx_path: Path | None = None
    if args.in_place:
        save_docx_path = input_path
    elif args.save_docx:
        save_docx_path = args.save_docx.resolve()
        save_docx_path.parent.mkdir(parents=True, exist_ok=True)

    update_fields = not args.no_update_fields
    if save_docx_path and not update_fields:
        print("Warning: --save-docx/--in-place combined with --no-update-fields has nothing to update.", file=sys.stderr)

    job_id = uuid.uuid4().hex[:10]
    task_name = f"FedoraDocxRender_{job_id}"
    work_dir = ""

    try:
        work_dir, user_id = prepare_remote_dir(args.host, job_id)
        remote_dir_scp = f"{args.host}:{to_scp_path(work_dir)}/"
        remote_docx_scp = f"{args.host}:{to_scp_path(work_dir)}/input.docx"
        remote_pdf_scp = f"{args.host}:{to_scp_path(work_dir)}/output.pdf"

        with tempfile.TemporaryDirectory(prefix="fedora_docx_stage_") as stage_dir:
            staged_docx = Path(stage_dir) / "input.docx"
            staged_vbs = Path(stage_dir) / "render.vbs"
            stage_docx_without_update_prompt(input_path, staged_docx)
            staged_vbs.write_bytes(
                build_render_vbs(
                    work_dir=work_dir,
                    update_fields=update_fields,
                    save_docx=bool(save_docx_path),
                )
            )
            scp_transfer(str(staged_docx), remote_docx_scp, timeout=args.timeout)
            scp_transfer(str(staged_vbs), f"{remote_dir_scp}render.vbs", timeout=args.timeout)

        lines = render_on_xiaoxin(
            host=args.host,
            work_dir=work_dir,
            user_id=user_id,
            task_name=task_name,
            timeout=args.timeout,
        )
        kv = {}
        for line in lines:
            clean = line
            if len(clean) > 13 and clean[2:3] == ":" and clean[5:6] == ":" and clean[12:13] == " ":
                clean = clean[13:]
            if "=" in clean:
                k, v = clean.split("=", 1)
                kv[k.strip()] = v.strip()

        if kv.get("STATUS") != "OK":
            print("Remote MS Word render failed:", file=sys.stderr)
            for line in lines:
                print(f"  {line}", file=sys.stderr)
            return 1

        tmp_pdf = output_pdf.with_suffix(output_pdf.suffix + f".{job_id}.tmp")
        try:
            scp_transfer(remote_pdf_scp, str(tmp_pdf), timeout=args.timeout)
            os.replace(tmp_pdf, output_pdf)
        finally:
            if tmp_pdf.exists():
                tmp_pdf.unlink()

        if save_docx_path:
            tmp_docx = save_docx_path.with_suffix(save_docx_path.suffix + f".{job_id}.tmp")
            try:
                scp_transfer(remote_docx_scp, str(tmp_docx), timeout=args.timeout)
                os.replace(tmp_docx, save_docx_path)
            finally:
                if tmp_docx.exists():
                    tmp_docx.unlink()

        print(
            f"Rendered OK via {args.host} Word {kv.get('WORD_VERSION', '?')} "
            f"(Session {kv.get('SESSION_ID', '?')}): {output_pdf} ({output_pdf.stat().st_size} bytes)"
        )
        if save_docx_path:
            print(f"Saved field-updated DOCX: {save_docx_path}")

        if args.png_dir:
            pages = rasterize_pdf(output_pdf, args.png_dir.resolve(), args.dpi)
            print(f"Rasterized {len(pages)} page(s) at {args.dpi} DPI:")
            for p in pages:
                print(f"  {p}")

        return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        if work_dir and not args.keep_remote:
            cleanup_remote(args.host, work_dir, task_name)


if __name__ == "__main__":
    sys.exit(main())
