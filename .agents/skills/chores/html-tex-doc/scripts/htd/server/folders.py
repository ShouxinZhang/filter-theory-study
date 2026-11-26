"""多论文工作区虚拟文件夹树（.htd-folders.json）原子持久化与 HTTP 委托。"""
from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Callable
from http import HTTPStatus
from pathlib import Path

FOLDERS_FILENAME = ".htd-folders.json"
MAX_FOLDERS_BYTES = 512 * 1024
MAX_FOLDERS_COUNT = 500
MAX_ITEMS_PER_LIST = 5000


def _sanitize_payload(payload: object) -> dict[str, object] | None:
    if not isinstance(payload, dict):
        return None
    raw_folders = payload.get("folders")
    raw_root = payload.get("root")
    if not isinstance(raw_folders, list) or not isinstance(raw_root, list):
        return None
    if len(raw_folders) > MAX_FOLDERS_COUNT or len(raw_root) > MAX_ITEMS_PER_LIST:
        return None
    clean_folders: list[dict[str, object]] = []
    seen_ids: set[str] = set()
    for item in raw_folders:
        if not isinstance(item, dict):
            return None
        fid = item.get("id")
        name = item.get("name")
        items = item.get("items", [])
        parent_id = item.get("parentId", None)
        if not isinstance(fid, str) or not fid.strip() or fid in seen_ids:
            return None
        if not isinstance(name, str) or not name.strip():
            return None
        if parent_id is not None and not isinstance(parent_id, str):
            return None
        if not isinstance(items, list) or len(items) > MAX_ITEMS_PER_LIST or not all(isinstance(x, str) for x in items):
            return None
        seen_ids.add(fid)
        clean_folders.append({
            "id": fid,
            "name": name,
            "parentId": parent_id if parent_id else None,
            "open": bool(item.get("open", True)),
            "items": list(items),
        })
    if not all(isinstance(x, str) for x in raw_root):
        return None
    return {"folders": clean_folders, "root": list(raw_root)}


def load_folders_json(library_root: Path) -> dict[str, object] | None:
    """读取论文库根目录下的 .htd-folders.json，不存在或格式异常时返回 None。"""
    fp = library_root.resolve() / FOLDERS_FILENAME
    if not fp.is_file():
        return None
    try:
        if fp.stat().st_size > MAX_FOLDERS_BYTES:
            return None
        data = json.loads(fp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return _sanitize_payload(data)


def save_folders_json(library_root: Path, payload: dict[str, object]) -> bool:
    """校验并以临时文件原子替换写入 .htd-folders.json。"""
    clean = _sanitize_payload(payload)
    if clean is None:
        return False
    encoded = (json.dumps(clean, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(encoded) > MAX_FOLDERS_BYTES:
        return False
    root = library_root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    fp = root / FOLDERS_FILENAME
    fd, tmp_name = tempfile.mkstemp(prefix=".htd-folders.", suffix=".tmp", dir=root)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(encoded)
        os.replace(tmp_path, fp)
        return True
    except OSError:
        tmp_path.unlink(missing_ok=True)
        return False


def handle_folders_put(
    library_root: Path, read_json: Callable[[], dict[str, object]],
) -> tuple[dict[str, object], int]:
    """处理 PUT /__shell/folders，返回 (响应 JSON, HTTP 状态码)。"""
    try:
        req = read_json()
    except Exception as e:
        return {"error": f"请求格式错误：{e}"}, HTTPStatus.BAD_REQUEST
    if not save_folders_json(library_root, req):
        return {"error": "无效的文件夹结构或超出大小限制"}, HTTPStatus.BAD_REQUEST
    return {"ok": True}, HTTPStatus.OK
