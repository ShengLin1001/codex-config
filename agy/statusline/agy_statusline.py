#!/usr/bin/env python3
"""Antigravity CLI (agy) 轻量状态栏脚本：显示上下文占用并在 >=350k 时红色预警 /compact。

配合 settings.json 中 `"stack_with_default": true` 叠在原生状态栏下方，
只补充原生状态栏不提供的 350k 软阈值预警与实时 token / 费用概览。

Functions:
    format_k           -- 把整数 token 格式化为带 k 后缀的紧凑字符串
    generate_status    -- 根据 agy statusLine JSON payload 生成单行 ANSI 状态文本
"""

import json
import sys

# Windows cmd /c 管道下必须显式固定 UTF-8 与 LF：
# 1) 缺 stdin UTF-8 时中文标题/路径在 cp936 下会触发 UnicodeDecodeError 被静默吞掉；
# 2) 默认 CRLF (\r\n) 中的 \r 在 Go/Bubble Tea TUI 单行状态栏里可能把光标拉回行首导致显示空白。
sys.stdin.reconfigure(encoding="utf-8", errors="replace")
sys.stdout.reconfigure(encoding="utf-8", errors="replace", newline="\n")

LIMIT_COMPACT_TOKEN = 350_000
BAR_WIDTH = 12

ANSI_RESET = "\033[0m"
ANSI_DIM = "\033[2m"
ANSI_GREEN = "\033[32m"
ANSI_YELLOW = "\033[33m"
ANSI_RED_BOLD = "\033[1;31m"


def format_k(num_token):
    """将 token 数格式化为紧凑的 k / M 单位。"""
    if num_token >= 1_000_000:
        return f"{num_token / 1_048_576:.1f}M" if num_token == 1_048_576 else f"{num_token / 1_000_000:.2f}M"
    if num_token >= 1000:
        return f"{num_token / 1000:.0f}k"
    return str(num_token)


def generate_status(dict_payload):
    """根据 statusLine JSON 构造单行状态栏字符串（分子与百分比严格同口径）。"""
    dict_ctx = dict_payload.get("context_window") or {}
    dict_cur = dict_ctx.get("current_usage") or {}

    cur_tokens = (
        int(dict_cur.get("input_tokens") or 0)
        + int(dict_cur.get("cache_read_input_tokens") or 0)
        + int(dict_cur.get("cache_creation_input_tokens") or 0)
    )
    is_cumulative = False
    if cur_tokens <= 0:
        # 尚未收到 current_usage 时回退到累计 total_input_tokens，并用 Σ 明确区分口径。
        cur_tokens = int(dict_ctx.get("total_input_tokens") or 0)
        is_cumulative = cur_tokens > 0

    win_size = int(dict_ctx.get("context_window_size") or 0)

    # 进度条以 350k 软上限为满格，方便直观感知距离 /compact 阈值的余量。
    ratio = min(cur_tokens / LIMIT_COMPACT_TOKEN, 1.0) if LIMIT_COMPACT_TOKEN > 0 else 0.0
    filled = int(round(ratio * BAR_WIDTH))
    bar = "█" * filled + "░" * (BAR_WIDTH - filled)

    prefix = "Σ" if is_cumulative else ""
    win_str = f"/{format_k(win_size)}" if win_size > 0 else ""
    if win_size > 0:
        pct = (cur_tokens / win_size) * 100.0
        pct_str = f" ({pct:.1f}%)"
    else:
        pct_str = ""

    if not is_cumulative and cur_tokens >= LIMIT_COMPACT_TOKEN:
        color = ANSI_RED_BOLD
        warn_str = " ⚠ >350k 建议 /compact"
    elif not is_cumulative and cur_tokens >= int(LIMIT_COMPACT_TOKEN * 0.8):
        color = ANSI_YELLOW
        warn_str = " (近350k)"
    elif cur_tokens > 0:
        color = ANSI_GREEN
        warn_str = ""
    else:
        color = ANSI_DIM
        warn_str = ""

    lpart = [f"{color}CTX [{bar}] {prefix}{format_k(cur_tokens)}{win_str}{pct_str}{warn_str}{ANSI_RESET}"]

    dict_cost = dict_payload.get("cost") or {}
    total_usd = dict_cost.get("total_usd")
    if isinstance(total_usd, (int, float)) and total_usd > 0:
        lpart.append(f"{ANSI_DIM}${total_usd:.3f}{ANSI_RESET}")

    return "  ".join(lpart)


### ================ main ================
if __name__ == "__main__":
    try:
        dict_payload = json.load(sys.stdin)
        if not isinstance(dict_payload, dict):
            sys.exit(0)
        sys.stdout.write(generate_status(dict_payload) + "\n")
    except Exception:
        # fail-open：任何意外数据格式不崩溃、不阻塞 TUI
        sys.exit(0)
### to here
