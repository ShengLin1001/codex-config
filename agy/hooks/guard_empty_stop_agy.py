#!/usr/bin/env python3
"""Antigravity (agy) Stop 空响应自动续跑兜底钩子。

设计取舍
--------
* Gemini 推理模型（Neon High/XHigh）在高上下文与长工具/子代理返回后，偶发消耗数千
  output tokens 写完 thinking 却仅吐出空正文（如 `"\\n"`）且无工具调用，宿主见 HTTP 200
  与 `terminationReason == "NO_TOOL_CALL"` 即静默结束本轮，用户看到任务干到一半无声停住。
* 官方 `Stop` 钩子支持返回 `{"decision": "continue", "reason": "..."}` 阻止停机并将
  `reason` 注入为 `<SYSTEM_MESSAGE>` 立刻续跑；且实测 `Stop` 触发瞬间 `transcriptPath`
  （`transcript_full.jsonl`）已同步刷盘包含刚结束的 `PLANNER_RESPONSE`。
* 严格限定全条件同时满足才拦截：`terminationReason == "NO_TOOL_CALL"`、`continuationActive`
  为假、`executionNum == 0`，且 transcript 末条为 `PLANNER_RESPONSE`、`status == "DONE"`、
  `tool_calls` 为空、`content.strip() == ""`（不误伤正常正文或合法的 `⋯` 等待标记）。
* 性能与防死循环：反向从文件末尾分块读取最后一条非空 JSON（避免大 transcript 全量扫描），
  并在临时目录按 `(conversationId, step_index)` 记录防重 marker，同一步骤最多只救 1 次。
* 全入口 fail-open：任何文件、解析或 I/O 异常一律静默放行（空 stdout + exit 0），绝不卡死会话。

Functions:
    get_last_jsonl_record -- 从文件末尾分块读取最后一条非空 JSON 对象
    is_empty_planner_stop -- 判断步骤是否属于「空正文 + 无工具调用 + DONE」异常停顿
    check_already_guarded -- 检查同会话同 step_index 是否已拦截过（防重入）
    save_guard_marker     -- 写入本次拦截的 step_index 防重 marker
    build_continue_reason -- 构造注入给模型的续跑提示词
    check_stop_event      -- 评估单次 Stop 事件并返回 stdout JSON dict
"""

import json
import os
import sys
import time
from pathlib import Path

sys.stdin.reconfigure(encoding="utf-8", errors="replace")
sys.stdout.reconfigure(encoding="utf-8", errors="replace", newline="\n")

INIT_TAIL_BYTES = 65536
MAX_TAIL_BYTES = 2097152


def get_last_jsonl_record(path_transcript, init_chunk=INIT_TAIL_BYTES, max_bytes=MAX_TAIL_BYTES):
    """从 transcript 末尾反向分块定位最后一条非空 JSON 记录，避免整文件扫描开销。"""
    if not path_transcript or not path_transcript.is_file():
        return None
    try:
        file_size = path_transcript.stat().st_size
    except OSError:
        return None
    if file_size <= 0:
        return None

    read_bytes = min(file_size, init_chunk)
    while True:
        try:
            with path_transcript.open("rb") as fh:
                fh.seek(file_size - read_bytes)
                raw = fh.read(read_bytes)
        except OSError:
            return None

        # 去掉尾部空白后找最后一个换行符，保证拿到完整末行（若已读到文件头则整段即为末行）
        stripped = raw.rstrip(b"\r\n \t")
        if not stripped:
            return None
        last_nl = stripped.rfind(b"\n")
        if last_nl != -1:
            line_bytes = stripped[last_nl + 1:]
        elif read_bytes >= file_size:
            line_bytes = stripped
        elif read_bytes >= max_bytes:
            return None
        else:
            read_bytes = min(file_size, min(read_bytes * 2, max_bytes))
            continue

        try:
            dict_rec = json.loads(line_bytes.decode("utf-8", errors="replace"))
        except ValueError:
            return None
        return dict_rec if isinstance(dict_rec, dict) else None


def is_empty_planner_stop(dict_step):
    """判断末条步骤是否为模型空正文（无工具调用）的静默 DONE 结束。"""
    if not isinstance(dict_step, dict):
        return False
    if dict_step.get("type") != "PLANNER_RESPONSE":
        return False
    if dict_step.get("status") != "DONE":
        return False
    ltool = dict_step.get("tool_calls") or []
    if ltool:
        return False
    content = str(dict_step.get("content") or "")
    return content.strip() == ""


def check_already_guarded(path_marker, step_index):
    """检查同一会话同一 step_index 是否已经触发过自动续跑。"""
    if not path_marker.is_file():
        return False
    try:
        dict_prev = json.loads(path_marker.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return False
    if not isinstance(dict_prev, dict):
        return False
    return dict_prev.get("step_index") == step_index


def save_guard_marker(path_marker, step_index):
    """持久化本次拦截的 step_index，避免异常重复触发。"""
    dict_marker = {
        "step_index": step_index,
        "ts": int(time.time()),
    }
    try:
        path_marker.write_text(json.dumps(dict_marker, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def build_continue_reason(dict_step):
    """构造注入给模型的续跑指令，同时避免模型把历史 thinking 误认为已发送正文。"""
    step_idx = dict_step.get("step_index")
    out_tok = dict_step.get("output_tokens")
    lmeta = []
    if step_idx is not None:
        lmeta.append(f"step #{step_idx}")
    if out_tok is not None:
        lmeta.append(f"output_tokens={out_tok}")
    meta_desc = f"（{'，'.join(lmeta)}）" if lmeta else ""
    return (
        f"[自动兜底 · 空响应拦截] 你上一轮{meta_desc}仅完成了内部思考，"
        "但向用户输出的正文为空白且未调用任何工具，用户屏幕上完全没有看到任何回复。"
        "请立即把刚才准备发给用户的完整正文或需要执行的工具调用发出来；"
        "切勿误以为自己已经把结论或确认项发给了用户。"
    )


def check_stop_event(dict_payload, path_marker_dir=None):
    """评估单次 Stop 事件，返回应写到 stdout 的 JSON dict（空 dict 表示放行停止）。"""
    if not isinstance(dict_payload, dict):
        return {}

    # 仅拦截正常无工具调用结束；手动取消、报错、超限或已处于续跑态一律放行
    if str(dict_payload.get("terminationReason") or "") != "NO_TOOL_CALL":
        return {}
    if bool(dict_payload.get("continuationActive")):
        return {}
    try:
        exec_num = int(dict_payload.get("executionNum") or 0)
    except (TypeError, ValueError):
        exec_num = 0
    if exec_num > 0:
        return {}

    raw_transcript = str(dict_payload.get("transcriptPath") or "").strip()
    if not raw_transcript:
        return {}
    dict_last = get_last_jsonl_record(Path(raw_transcript))
    if not is_empty_planner_stop(dict_last):
        return {}

    if path_marker_dir is None:
        path_marker_dir = Path(os.environ.get("TEMP") or os.environ.get("TMPDIR") or "/tmp")
    conv_id = str(dict_payload.get("conversationId") or "unknown")
    step_index = dict_last.get("step_index")
    path_marker = path_marker_dir / f"agy-empty-stop-guard-{conv_id}.json"
    if step_index is not None and check_already_guarded(path_marker, step_index):
        return {}
    if step_index is not None:
        save_guard_marker(path_marker, step_index)

    return {
        "decision": "continue",
        "reason": build_continue_reason(dict_last),
    }


### ================ main ================
if __name__ == "__main__":
    try:
        dict_payload = json.load(sys.stdin)
        dict_out = check_stop_event(dict_payload)
        if dict_out:
            sys.stdout.write(json.dumps(dict_out, ensure_ascii=False) + "\n")
    except Exception:
        # fail-open：任何意外异常一律静默放行，绝不阻塞正常停止
        sys.exit(0)
### to here
