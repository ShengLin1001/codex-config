#!/usr/bin/env bash
# Start the dedicated automation Microsoft Edge on macOS for edge_download.py.
#
# Separate profile from the daily browser so the CDP port stays open and
# institutional / WebVPN sessions persist across runs. Clash Verge Rev must
# route the Microsoft Edge process DIRECT (so article pages and Cloudflare
# Turnstile share the real campus IP even when TUN mode is enabled).
#
# Switch names match edge_download.py / start_edge.ps1 (single-dash + underscore).

set -euo pipefail

port="9333"
path_data_dir="$HOME/.pj/p-literature-download"
url_webvpn="https://webvpn.zju.edu.cn/"
init_creds=false
init_creds_stdin=false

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
            url_webvpn="${2:?missing value for -url}"
            shift 2
            ;;
        -initialize_credentials)
            init_creds=true
            shift
            ;;
        -initialize_credentials_stdin)
            init_creds_stdin=true
            shift
            ;;
        -h|--help)
            echo "Usage: $0 [-port 9333] [-data_dir ~/.pj/p-literature-download] [-initialize_credentials | -initialize_credentials_stdin]"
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
path_credential="$path_profile/webvpn-credential.json"
mkdir -p "$path_download" "$path_profile/Default"
chmod 700 "$path_profile"

# Save WebVPN credential atomically with 0600 permissions inside profile/.
# Why 0600 JSON instead of login.keychain-db: on a headless / locked-screen Mac
# mini, non-interactive SSH & unattended Dot jobs hit errSecInteractionNotAllowed
# (-25308) whenever login.keychain-db auto-locks.
# Use `python3 -c` (not a heredoc) so stdin stays free for piped credentials.
save_credential_0600() {
    python3 -c '
import json, os, sys
raw = sys.stdin.buffer.read().decode("utf-8")
username, sep, password = raw.partition("\0")
username = username.strip("\r\n")
password = password.strip("\r\n")
if not sep or not username or not password:
    print("❌ ERROR: WebVPN 账号或密码为空，未写入凭据。", file=sys.stderr)
    raise SystemExit(1)
path_out = sys.argv[1]
fd = os.open(path_out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
    json.dump({"username": username, "password": password}, fh, ensure_ascii=False)
    fh.write("\n")
os.chmod(path_out, 0o600)
print(f"✅ WebVPN 凭据已以 0600 权限写入：{path_out}（账号 {len(username)} 字符，密码 {len(password)} 字符）")
' "$path_credential"
}

if [[ "$init_creds_stdin" == true ]]; then
    save_credential_0600
elif [[ "$init_creds" == true ]]; then
    echo "▶️  保存此 profile 使用者的 ZJU WebVPN 凭据（0600 仅当前 macOS 用户可读）"
    read -r -p "WebVPN 账号（学号/工号）: " webvpn_user
    read -r -s -p "WebVPN 密码（不回显）: " webvpn_pass
    echo ""
    printf '%s\0%s' "$webvpn_user" "$webvpn_pass" | save_credential_0600
    unset webvpn_user webvpn_pass
fi

# Never overwrite Preferences while this profile is already serving CDP.
# Keep the running Edge alive and ensure the WebVPN root tab exists.
if curl -sf --noproxy '*' --max-time 2 "http://127.0.0.1:$port/json/version" >/dev/null 2>&1; then
    python3 - "$port" "$url_webvpn" <<'PY'
import json
import sys
import urllib.parse
import urllib.request

port, url_webvpn = sys.argv[1], sys.argv[2]
base = f"http://127.0.0.1:{port}"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open(f"{base}/json/list", timeout=5) as fh:
    lpages = json.load(fh)
target = url_webvpn.rstrip("/")
has_tab = any(
    p.get("type") == "page" and (p.get("url") or "").rstrip("/") == target
    for p in lpages
)
if not has_tab:
    encoded = urllib.parse.quote(url_webvpn, safe="")
    req = urllib.request.Request(f"{base}/json/new?{encoded}", method="PUT")
    opener.open(req, timeout=5).close()
PY
    echo "✅ 专用 Edge 已运行，WebVPN 首页已就绪：http://127.0.0.1:$port"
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
echo "📍 WebVPN    : $url_webvpn"
echo "▶️  启动 $path_edge_app"

# Launch via macOS LaunchServices (`open -g -n`) so Edge detaches from SSH /
# agent shells and stays alive in the GUI session without stealing focus.
open -g -n -a "$path_edge_app" --args \
    "--remote-debugging-port=$port" \
    "--user-data-dir=$path_profile" \
    "--no-proxy-server" \
    "--no-first-run" \
    "--no-default-browser-check" \
    "$url_webvpn"

for _ in $(seq 1 30); do
    if curl -sf --noproxy '*' --max-time 2 "http://127.0.0.1:$port/json/version" >/dev/null 2>&1; then
        echo "✅ CDP 已就绪：http://127.0.0.1:$port"
        exit 0
    fi
    sleep 0.5
done

echo "❌ ERROR: Edge 已启动，但 15s 内 CDP 端点没有响应：http://127.0.0.1:$port" >&2
exit 1
