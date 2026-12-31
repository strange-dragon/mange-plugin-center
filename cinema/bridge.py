#!/usr/bin/env python3
"""剧场朗读插件：为每一页生成「cue 脚本」，框架只负责执行。

cue 合同（协议 v1，reader_action 能力）：
  cinema.page params: { url, direction: "ltr"|"rtl", mode: "single"|"double"|"webtoon" }
  result: { cues: [ { x, y, w, h, text?, dwell_ms?, zoom? } ] }
  - x/y/w/h : 0-1 归一化焦点框（double 模式下为跨整个对页的归一化坐标）
  - text    : 台词，非空时框架用浏览器 TTS 朗读，读完进下一条
  - dwell_ms: 无台词时的停留毫秒数（缺省 2600）
  - zoom    : 可选放大倍数，缺省由框架按框尺寸自适应

识别路线：
  1. CINEMA_VISION_URL（或复用 AI_DESCRIBE_URL）配置了视觉服务时，
     发页图 + 提示词要求按阅读顺序输出气泡 JSON，解析失败自动降级；
  2. 未配置 / 失败 → 内置网格导览（无声放映）：单/双页 3 行 × 2 列，
     条漫按全宽横条自上而下。
"""
import base64
import json
import os
import re
import socket
import urllib.request

VISION_URL = os.environ.get("CINEMA_VISION_URL", "") or os.environ.get("AI_DESCRIBE_URL", "")
CACHE = {}  # url -> cues
PROMPT = (
    "你是漫画朗读导演。识别这一页漫画中每个对话气泡/旁白框，"
    '按阅读顺序输出 JSON 数组，每项格式：{"text": "气泡内台词", '
    '"x": 中心x(0-1), "y": 中心y(0-1), "w": 宽(0-1), "h": 高(0-1)}。'
    "坐标为相对整页（双页时相对跨页整体）的归一化值。只输出 JSON 数组，不要解释。"
)


def _post_json(url, body, timeout=60):
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def _download(url):
    with urllib.request.urlopen(url, timeout=60) as resp:
        return resp.read()


def _parse_cues(text):
    """视觉模型输出容错解析：剥代码栅栏、截取首尾 JSON 数组。"""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.+?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    start, end = text.find("["), text.rfind("]")
    if start == -1 or end <= start:
        return None
    try:
        arr = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
    cues = []
    for it in arr if isinstance(arr, list) else []:
        if not isinstance(it, dict):
            continue
        t = str(it.get("text", "")).strip()
        try:
            x, y = float(it.get("x", 0.5)), float(it.get("y", 0.5))
            w = max(0.05, min(1.0, float(it.get("w", 0.4))))
            h = max(0.05, min(1.0, float(it.get("h", 0.2))))
        except (TypeError, ValueError):
            continue
        if 0 <= x <= 1 and 0 <= y <= 1:
            cues.append({"x": x, "y": y, "w": w, "h": h,
                         **({"text": t} if t else {})})
    return cues or None


def _ai_cues(url):
    raw = _download(url)
    result = _post_json(VISION_URL, {
        "image": base64.b64encode(raw).decode(), "prompt": PROMPT,
    })
    return _parse_cues(str(result.get("text", "")))


def _grid_cues(mode, direction):
    """无声导览兜底：网格焦点，无台词，按阅读方向排序。"""
    cues = []
    if mode == "webtoon":
        # 条漫：4 个全宽横条，自上而下
        for i in range(4):
            cues.append({"x": 0.5, "y": (i + 0.5) / 4, "w": 1.0, "h": 0.25,
                         "dwell_ms": 3200})
        return cues
    cols = [1, 0] if direction == "rtl" else [0, 1]  # rtl 右列先读
    if mode == "double":
        # 对页整体：右/左半各一列 × 上下两行
        for r in range(2):
            for c in cols:
                cues.append({"x": (c + 0.5) / 2, "y": (r + 0.5) / 2,
                             "w": 0.5, "h": 0.5, "dwell_ms": 2600})
        return cues
    # 单页：3 行 × 2 列
    for r in range(3):
        for c in cols:
            cues.append({"x": (c + 0.5) / 2, "y": (r + 0.5) / 3,
                         "w": 0.5, "h": 1 / 3, "dwell_ms": 2400})
    return cues


def handle(method, params):
    if method == "plugin.describe":
        return {"id": "cinema.tts", "name": "剧场朗读", "version": "0.1.0",
                "protocol_version": 1,
                "capabilities": ["reader_action"],
                "methods": ["cinema.page"],
                "ready": True}

    if method == "cinema.page":
        url = params.get("url", "")
        mode = params.get("mode", "single")
        direction = params.get("direction", "ltr")
        if not url:
            raise ValueError("url required")
        if url in CACHE:
            return {"cues": CACHE[url]}
        cues = None
        if VISION_URL:
            try:
                cues = _ai_cues(url)
            except Exception:
                cues = None
        if not cues:
            cues = _grid_cues(mode, direction)
        CACHE[url] = cues
        return {"cues": cues}

    raise ValueError("unsupported method: " + method)


def main():
    path = os.environ["MANGA_PLUGIN_SOCKET"]
    if os.path.exists(path):
        os.remove(path)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(path)
    srv.listen(1)
    conn, _ = srv.accept()
    for line in conn.makefile("r"):
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        try:
            result = handle(req["method"], req.get("params") or {})
            resp = {"jsonrpc": "2.0", "id": req.get("id"), "result": result}
        except Exception as exc:
            resp = {"jsonrpc": "2.0", "id": req.get("id"),
                    "error": {"code": -32603, "message": str(exc)}}
        conn.sendall((json.dumps(resp) + "\n").encode())


if __name__ == "__main__":
    main()
