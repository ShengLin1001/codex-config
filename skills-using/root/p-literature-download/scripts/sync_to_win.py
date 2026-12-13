#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Sync verified PDFs from Mac mini to Windows Dot-Inbox over Tailscale SSH/SCP.

When Windows is online and the target inbox (default H:\\我的云端硬盘\\Dot-Inbox)
is mounted, each PDF is copied over SCP, verified by remote SHA-256, logged to
<queue_dir>/synced.jsonl, and removed from <queue_dir>/pending/ one file at a
time. When Windows is offline, files stay safely in <queue_dir>/pending/ for
the next manual or launchd retry.

Usage:
    python sync_to_win.py <pdf_or_dir> [-verify] [-delete_source]
    python sync_to_win.py                              # flush pending queue
    python sync_to_win.py -selftest
"""

import argparse
import base64
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", line_buffering=True)
    except Exception:
        pass

DEFAULT_HOST = "win"
DEFAULT_REMOTE_DIR = r"H:\我的云端硬盘\Dot-Inbox"
DEFAULT_QUEUE_DIR = Path.home() / "workspaces" / "scratch" / "dot-inbox"


def fail(msg):
    print(f"❌ ERROR: {msg}")
    raise SystemExit(1)


def warn(msg):
    print(f"⚠️  {msg}")


def get_sha256(path_file):
    """Compute hex SHA-256 of a local file."""
    hasher = hashlib.sha256()
    with Path(path_file).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            hasher.update(chunk)
    return hasher.hexdigest().lower()


def generate_ps_encoded(script):
    """Encode a PowerShell script as UTF-16LE base64 to avoid SSH/GBK quoting issues."""
    return base64.b64encode(script.encode("utf-16le")).decode("ascii")


def generate_scp_target(host, remote_dir, filename):
    """Format a Windows OpenSSH SFTP/SCP destination path with forward slashes."""
    clean_dir = remote_dir.replace("\\", "/").rstrip("/")
    return f"{host}:{clean_dir}/{filename}"


def run_cmd(lcmd, timeout):
    """Run a subprocess with lossy UTF-8 decoding (Windows SSH stderr may be GBK)."""
    try:
        return subprocess.run(
            lcmd, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        return subprocess.CompletedProcess(lcmd, 124, "", str(exc))


def check_remote_inbox(host, remote_dir, timeout=8):
    """Verify Windows host is reachable and remote inbox directory exists (creating it)."""
    escaped = remote_dir.replace("'", "''")
    ps_script = (
        f"$p = '{escaped}'; "
        "$root = Split-Path -Qualifier $p; "
        "if (-not (Test-Path -LiteralPath ($root + '\\'))) { Write-Output 'DRIVE_MISSING'; exit 2 }; "
        "New-Item -ItemType Directory -Force -Path $p | Out-Null; "
        "if (Test-Path -LiteralPath $p) { Write-Output 'OK' } else { Write-Output 'DIR_FAIL'; exit 3 }"
    )
    proc = run_cmd(
        [
            "ssh", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={timeout}",
            "-o", "LogLevel=ERROR", host,
            "powershell", "-NoProfile", "-EncodedCommand", generate_ps_encoded(ps_script),
        ],
        timeout=timeout + 8,
    )
    if proc.returncode == 0 and "OK" in (proc.stdout or ""):
        return True, "ok"
    detail = ((proc.stdout or "") + " " + (proc.stderr or "")).strip()
    return False, detail[:160] or f"exit {proc.returncode}"


def get_remote_sha256(host, remote_dir, filename, timeout=15):
    """Return lowercase SHA-256 of a delivered file on Windows, or empty string."""
    remote_path = remote_dir.rstrip("\\/") + "\\" + filename
    escaped = remote_path.replace("'", "''")
    ps_script = (
        f"$p = '{escaped}'; "
        "if (Test-Path -LiteralPath $p) { (Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash.ToLower() }"
    )
    proc = run_cmd(
        [
            "ssh", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={timeout}",
            "-o", "LogLevel=ERROR", host,
            "powershell", "-NoProfile", "-EncodedCommand", generate_ps_encoded(ps_script),
        ],
        timeout=timeout + 10,
    )
    if proc.returncode != 0:
        return ""
    for line in (proc.stdout or "").splitlines():
        token = line.strip().lower()
        if len(token) == 64 and all(ch in "0123456789abcdef" for ch in token):
            return token
    return ""


def get_source_pdfs(path_source):
    """Collect PDF paths from a single file or directory."""
    if not path_source.exists():
        fail(f"源路径不存在：{path_source}")
    if path_source.is_file():
        if path_source.suffix.lower() != ".pdf":
            fail(f"源文件不是 PDF：{path_source}")
        return [path_source]
    return sorted(p for p in path_source.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")


def copy_to_pending(lpath_src, path_pending, do_verify=False):
    """Enqueue local PDFs into pending/ with SHA-256 deduplication and optional verify_pdf."""
    path_pending.mkdir(parents=True, exist_ok=True)
    lqueued = []
    lrejected = []
    verify_fn = None
    if do_verify:
        from verify_pdf import verify_pdf as verify_fn
    for path_src in lpath_src:
        if verify_fn is not None:
            dict_res = verify_fn(path_src, fetch_metadata=False)
            if not dict_res["passed"]:
                warn(f"验收未通过，不入队：{path_src.name}（{dict_res['reason']}）")
                lrejected.append((path_src, dict_res["reason"]))
                continue
        path_dst = path_pending / path_src.name
        if path_dst.is_file() and get_sha256(path_dst) == get_sha256(path_src):
            lqueued.append((path_src, path_dst))
            continue
        shutil.copy2(path_src, path_dst)
        lqueued.append((path_src, path_dst))
    return lqueued, lrejected


def sync_one_pdf(path_file, host, remote_dir, timeout=30):
    """Upload one PDF via SCP and verify remote SHA-256 matches local file."""
    local_sha = get_sha256(path_file)
    remote_target = generate_scp_target(host, remote_dir, path_file.name)
    proc = run_cmd(
        [
            "scp", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={min(timeout, 15)}",
            "-o", "LogLevel=ERROR", str(path_file), remote_target,
        ],
        timeout=timeout + 30,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()[:160]
        return False, local_sha, f"scp failed: {err or proc.returncode}"
    remote_sha = get_remote_sha256(host, remote_dir, path_file.name)
    if remote_sha != local_sha:
        return False, local_sha, f"sha256 mismatch (local={local_sha[:12]}, remote={remote_sha[:12]})"
    return True, local_sha, "ok"


def append_sync_log(path_log, dict_entry):
    """Append one JSONL audit record after verified delivery."""
    path_log.parent.mkdir(parents=True, exist_ok=True)
    with path_log.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(dict_entry, ensure_ascii=False) + "\n")


def sync_pending_queue(path_queue, host, remote_dir, dict_src_map=None, delete_source=False,
                       check_fn=check_remote_inbox, upload_fn=sync_one_pdf):
    """Attempt to deliver every PDF in <queue_dir>/pending/ to Windows."""
    path_pending = path_queue / "pending"
    path_log = path_queue / "synced.jsonl"
    dict_src_map = dict_src_map or {}
    path_pending.mkdir(parents=True, exist_ok=True)
    lpending = sorted(p for p in path_pending.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")
    if not lpending:
        print("✅ 待补传队列为空，无需同步。")
        return {"synced": 0, "pending": 0, "failed": 0, "online": True}

    online, reason = check_fn(host, remote_dir)
    if not online:
        warn(f"小新（{host}）当前离线或 {remote_dir} 未就绪（{reason}）；已安全暂存 {len(lpending)} 篇于 {path_pending}")
        return {"synced": 0, "pending": len(lpending), "failed": 0, "online": False}

    nsynced = 0
    nfailed = 0
    for path_item in lpending:
        ok, sha256, detail = upload_fn(path_item, host, remote_dir)
        if not ok:
            print(f"❌ {path_item.name}  ({detail})")
            nfailed += 1
            continue
        size = path_item.stat().st_size
        append_sync_log(path_log, {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "file": path_item.name,
            "size": size,
            "sha256": sha256,
            "host": host,
            "remote_dir": remote_dir,
        })
        # Remove only the single verified pending copy (never bulk delete).
        path_item.unlink()
        if delete_source:
            path_orig = dict_src_map.get(path_item.name)
            if path_orig and path_orig.is_file() and get_sha256(path_orig) == sha256:
                path_orig.unlink()
        print(f"✅ {path_item.name}  -> {remote_dir} ({size} bytes, sha256={sha256[:12]})")
        nsynced += 1

    nleft = sum(1 for p in path_pending.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")
    print(f"\n📊 回传完成：{nsynced} 篇已达小新，{nleft} 篇待补传，{nfailed} 篇失败")
    return {"synced": nsynced, "pending": nleft, "failed": nfailed, "online": True}


def selftest():
    """Offline check of PowerShell encoding, queue dedup, online sync, and offline queuing."""
    encoded = generate_ps_encoded("Test-Path 'H:\\我的云端硬盘\\Dot-Inbox'")
    assert base64.b64decode(encoded).decode("utf-16le") == "Test-Path 'H:\\我的云端硬盘\\Dot-Inbox'"
    assert generate_scp_target("win", r"H:\我的云端硬盘\Dot-Inbox", "a.pdf") == "win:H:/我的云端硬盘/Dot-Inbox/a.pdf"

    with tempfile.TemporaryDirectory() as tmp:
        path_tmp = Path(tmp)
        path_src_dir = path_tmp / "src"
        path_queue = path_tmp / "queue"
        path_src_dir.mkdir()
        path_pdf = path_src_dir / "2024-ACTA-Test-demo.pdf"
        path_pdf.write_bytes(b"%PDF-1.7\n" + b"0" * 1024 + b"\n%%EOF\n")

        lqueued, lrej = copy_to_pending([path_pdf], path_queue / "pending", do_verify=False)
        assert len(lqueued) == 1 and not lrej
        # Offline: file stays safely in pending/
        dict_off = sync_pending_queue(
            path_queue, "win", DEFAULT_REMOTE_DIR,
            check_fn=lambda _h, _d: (False, "connection refused"),
        )
        assert dict_off == {"synced": 0, "pending": 1, "failed": 0, "online": False}
        assert (path_queue / "pending" / path_pdf.name).is_file()

        # Online: verified file uploaded, logged, and unlinked from pending/
        dict_on = sync_pending_queue(
            path_queue, "win", DEFAULT_REMOTE_DIR,
            dict_src_map={path_pdf.name: path_pdf}, delete_source=False,
            check_fn=lambda _h, _d: (True, "ok"),
            upload_fn=lambda p, _h, _d: (True, get_sha256(p), "ok"),
        )
        assert dict_on == {"synced": 1, "pending": 0, "failed": 0, "online": True}
        assert not (path_queue / "pending" / path_pdf.name).exists()
        assert path_pdf.exists()
        llog = (path_queue / "synced.jsonl").read_text(encoding="utf-8").strip().splitlines()
        assert len(llog) == 1 and json.loads(llog[0])["file"] == path_pdf.name
    print("✅ sync_to_win selftest ok")


def build_parser():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", nargs="?", help="optional PDF file or directory to enqueue and sync")
    ap.add_argument("-host", default=DEFAULT_HOST, help=f"SSH host alias of Windows (default {DEFAULT_HOST})")
    ap.add_argument("-remote_dir", default=DEFAULT_REMOTE_DIR,
                    help=f"destination folder on Windows (default {DEFAULT_REMOTE_DIR})")
    ap.add_argument("-queue_dir", default=str(DEFAULT_QUEUE_DIR),
                    help=f"local pending/log directory (default {DEFAULT_QUEUE_DIR})")
    ap.add_argument("-verify", action="store_true",
                    help="run verify_pdf integrity check before enqueuing source PDFs")
    ap.add_argument("-delete_source", action="store_true",
                    help="remove each source PDF after verified delivery to Windows")
    ap.add_argument("-selftest", action="store_true")
    return ap


def main():
    ### check ###
    args = build_parser().parse_args()
    if args.selftest:
        return selftest()
    path_queue = Path(args.queue_dir).expanduser().resolve()
    ### to here ###

    ### prepare ###
    dict_src_map = {}
    if args.source:
        path_source = Path(args.source).expanduser().resolve()
        lpath_src = get_source_pdfs(path_source)
        print("================ 📁 回传文献至小新")
        print(f"📍 来源      : {path_source}（{len(lpath_src)} 篇 PDF）")
        print(f"📍 目标      : {args.host}:{args.remote_dir}")
        print(f"📍 队列目录  : {path_queue}")
        lqueued, _ = copy_to_pending(lpath_src, path_queue / "pending", do_verify=args.verify)
        dict_src_map = {path_dst.name: path_src for path_src, path_dst in lqueued}
    ### to here ###

    ### main ###
    dict_res = sync_pending_queue(
        path_queue, args.host, args.remote_dir,
        dict_src_map=dict_src_map, delete_source=args.delete_source,
    )
    raise SystemExit(1 if dict_res["failed"] else 0)
    ### to here ###


if __name__ == "__main__":
    main()

# test_args = [
#     {"source": "~/workspaces/scratch/dot-inbox/tmp", "verify": True, "delete_source": False},
#     {"source": None, "host": "win", "remote_dir": r"H:\我的云端硬盘\Dot-Inbox"},
# ]
