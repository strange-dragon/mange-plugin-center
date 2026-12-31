#!/usr/bin/env python3
"""Kindle 式书签插件：协议 v1 reader_action。

对标 Kindle 书签的核心体验：
- 书签携带当下阅读进度（章节 · 页码 · 全书百分比），列表一眼看到"读到哪了"；
- 同一位置可重复标注，跳转即回到当时的进度。

存储：插件目录下 data/bookmarks.json，进程内互斥锁保护。
每条书签字段：book_id / chapter_id / chapter_title / chapter_index /
page_index / progress_pct(0-100，全书位置) / note / created_at。
"""
import json
import os
import socket
import threading
from datetime import datetime, timezone

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
STORE = os.path.join(DATA_DIR, "bookmarks.json")
_lock = threading.Lock()


def _load():
    if not os.path.isfile(STORE):
        return {}
    try:
        with open(STORE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def _save(data):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = STORE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STORE)


def _now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def handle(method, params):
    if method == "plugin.describe":
        return {"id": "bookmark.kindle", "name": "Kindle 书签", "version": "0.2.0",
                "protocol_version": 1, "capabilities": ["reader_action"]}

    book_id = params.get("book_id", "")
    if method == "bookmark.add":
        entry = {
            "chapter_id": params.get("chapter_id", ""),
            "chapter_title": params.get("chapter_title", ""),
            "chapter_index": int(params.get("chapter_index", 0)),
            "page_index": int(params.get("page_index", 0)),
            "page_count": int(params.get("page_count", 0)),
            "progress_pct": round(float(params.get("progress_pct", 0)), 1),
            "note": params.get("note", ""),
            "created_at": _now(),
        }
        with _lock:
            data = _load()
            marks = data.setdefault(book_id, [])
            key = (entry["chapter_id"], entry["page_index"])
            if not any((m["chapter_id"], m["page_index"]) == key for m in marks):
                marks.append(entry)
                marks.sort(key=lambda m: (m["chapter_index"], m["page_index"]))
                _save(data)
                return {"added": True, "bookmark": entry}
        return {"added": False, "bookmark": entry}

    if method == "bookmark.remove":
        chapter_id = params.get("chapter_id", "")
        page_index = int(params.get("page_index", -1))
        with _lock:
            data = _load()
            marks = data.get(book_id, [])
            keep = [m for m in marks
                    if not (m["chapter_id"] == chapter_id and m["page_index"] == page_index)]
            if len(keep) == len(marks):
                return {"removed": False}
            data[book_id] = keep
            _save(data)
        return {"removed": True}

    if method == "bookmark.update":
        chapter_id = params.get("chapter_id", "")
        page_index = int(params.get("page_index", -1))
        note = params.get("note", "")
        with _lock:
            data = _load()
            marks = data.get(book_id, [])
            for m in marks:
                if m["chapter_id"] == chapter_id and m["page_index"] == page_index:
                    m["note"] = note
                    _save(data)
                    return {"updated": True, "bookmark": m}
        return {"updated": False}

    if method == "bookmark.list":
        with _lock:
            marks = _load().get(book_id, [])
        return {"bookmarks": sorted(marks, key=lambda m: (m["chapter_index"], m["page_index"]))}

    if method == "bookmark.has":
        chapter_id = params.get("chapter_id", "")
        page_index = int(params.get("page_index", -1))
        with _lock:
            marks = _load().get(book_id, [])
        has = any(m["chapter_id"] == chapter_id and m["page_index"] == page_index for m in marks)
        return {"has": has}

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
