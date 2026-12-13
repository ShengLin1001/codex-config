#!/usr/bin/env bash
# Start the dedicated automation Microsoft Edge on macOS for edge_download.py.
#
# Separate profile from the daily browser so the CDP port stays open and
# publisher sessions persist across runs. Clash Verge Rev must route the
# Microsoft Edge process DIRECT (so article pages and Cloudflare Turnstile share
# the real campus IP even when TUN mode is enabled).
#
# Switch names match edge_download.py / start_edge.ps1 (single-dash + underscore).

set -euo pipefail

port="9333"
path_data_dir="$HOME/.pj/p-literature-download"
url_init="about:blank"

### check, to here ###

while [[ $# -gt 0 ]]; do
    case "$1" in
        -port)
            port="${2:?missing value for -port}"
            shift 2
            ;;
        -data_dir)
            path_data_dir="${2:?missing value for -data_dir}"
            shift 2
            ;;
        -url)
            url_init="${2:?missing value for -url}"
            shift 2
            ;;
        -h|--help)
            echo "Usage: $0 [-port 9333] [-data_dir ~/.pj/p-literature-download] [-url about:blank]"
            exit 0
            ;;
        *)
            echo "❌ ERROR: 未知参数：$1" >&2
            exit 1
            ;;
    esac
done

path_edge_app="/Applications/Microsoft Edge.app"
path_edge_bin="$path_edge_app/Contents/MacOS/Microsoft Edge"
if [[ ! -x "$path_edge_bin" ]]; then
    echo "❌ ERROR: 找不到 Microsoft Edge：$path_edge_bin" >&2
    exit 1
fi

### prepare, to here ###

path_profile="$path_data_dir/profile"
path_download="$path_data_dir/download"
path_prefs="$path_profile/Default/Preferences"
mkdir -p "$path_download" "$path_profile/Default"

# Never overwrite Preferences while this profile is already serving CDP.
if curl -sf --noproxy '*' --max-time 2 "http://127.0.0.1:$port/json/version" >/dev/null 2>&1; then
    echo "✅ 专用 Edge 已运行：http://127.0.0.1:$port"
    exit 0
fi

# Seed download.default_directory before Edge starts so tier-4 CDP downloads
# and manual-takeover detection watch the exact folder Edge writes to.
python3 - "$path_prefs" "$path_download" <<'PY'
import json
import sys
from pathlib import Path

path_prefs = Path(sys.argv[1])
path_download = str(Path(sys.argv[2]).resolve())
dict_prefs = {}
if path_prefs.is_file():
    try:
        dict_prefs = json.loads(path_prefs.read_text(encoding="utf-8-sig"))
    except ValueError:
        dict_prefs = {}
dict_prefs.setdefault("download", {})
dict_prefs.setdefault("savefile", {})
dict_prefs["download"]["prompt_for_download"] = False
dict_prefs["download"]["default_directory"] = path_download
dict_prefs["savefile"]["default_directory"] = path_download
path_prefs.write_text(
    json.dumps(dict_prefs, ensure_ascii=False, separators=(",", ":")),
    encoding="utf-8",
)
PY

### main, to here ###

echo "================ 📁 专用自动化 Edge (macOS)"
echo "📍 data_dir  : $path_data_dir"
echo "📍 profile   : $path_profile"
echo "📍 download  : $path_download"
echo "📍 CDP       : http://127.0.0.1:$port"
echo "▶️  启动 $path_edge_app"

# Launch via macOS LaunchServices (`open -g -n`) so Edge detaches from SSH /
# agent shells and stays alive in the GUI session without stealing focus.
open -g -n -a "$path_edge_app" --args \
    "--remote-debugging-port=$port" \
    "--user-data-dir=$path_profile" \
    "--no-proxy-server" \
    "--no-first-run" \
    "--no-default-browser-check" \
    "$url_init"

for _ in $(seq 1 30); do
    if curl -sf --noproxy '*' --max-time 2 "http://127.0.0.1:$port/json/version" >/dev/null 2>&1; then
        echo "✅ CDP 已就绪：http://127.0.0.1:$port"
        exit 0
    fi
    sleep 0.5
done

echo "❌ ERROR: Edge 已启动，但 15s 内 CDP 端点没有响应：http://127.0.0.1:$port" >&2
exit 1
