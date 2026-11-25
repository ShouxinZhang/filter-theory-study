"""监听源目录并重建，维护实时状态（含 50ms 合批与来源追踪）。"""
from __future__ import annotations

import threading
import time
from pathlib import Path

from ..build import build_project

_BATCH_WINDOW_SEC = 0.05


class LiveState:
    def __init__(self, src_dir: Path, build_dir: Path, out_dir: Path):
        self.src_dir = src_dir.resolve()
        self.build_dir = build_dir.resolve()
        self.out_dir = out_dir.resolve()
        self.cond = threading.Condition()
        self.wakeup = threading.Event()
        self.stopped = False
        self.v = 0
        self.err = ""
        self.body_html = ""
        self.changed: list[str] = []
        self.source: str = "disk"
        self.mtimes: dict[str, str] = {}
        self._web_mtimes: dict[str, int] = {}

    def mark_web_write(self, rel: str, mtime_ns: int) -> None:
        with self.cond:
            self._web_mtimes[rel] = mtime_ns

    def snapshot_mtimes(self) -> dict[str, int]:
        out: dict[str, int] = {}
        try:
            for p in self.src_dir.rglob("*"):
                if p.is_file() and not p.name.startswith("."):
                    rel = p.relative_to(self.src_dir).as_posix()
                    out[rel] = p.stat().st_mtime_ns
        except OSError:
            pass
        return out


def _watch_loop(
    state: LiveState,
    force_first: bool = False,
    stop_event: threading.Event | None = None,
    label: str = "",
) -> None:
    prev: dict[str, int] | None = None
    first = True
    prefix = f"[{label}] " if label else ""
    while not (stop_event and stop_event.is_set()) and not state.stopped:
        state.wakeup.clear()
        cur = state.snapshot_mtimes()
        if prev is None or cur != prev:
            if prev is not None:
                # 50ms 短窗口合批，防止连续保存/写入引发构建风暴
                if stop_event is not None:
                    if stop_event.wait(timeout=_BATCH_WINDOW_SEC):
                        break
                else:
                    time.sleep(_BATCH_WINDOW_SEC)
                if state.stopped:
                    break
                state.wakeup.clear()
                cur = state.snapshot_mtimes()
            changed = [] if prev is None else sorted(k for k in set(cur) | set(prev) if prev.get(k) != cur.get(k))
            with state.cond:
                wm = dict(state._web_mtimes)
            src = "web" if (changed and all(wm.get(k) == cur.get(k) for k in changed)) else "disk"
            prev = cur
            t0 = time.time()
            try:
                rc, msg, body = build_project(
                    state.src_dir,
                    state.build_dir,
                    state.out_dir,
                    force=(force_first and first),
                )
                first = False
                err = msg if rc != 0 else ""
            except Exception as e:
                rc, err, body = 1, f"{type(e).__name__}: {e}", ""
            with state.cond:
                state.v += 1
                state.err = err
                if rc == 0:
                    state.body_html = body
                state.changed = changed
                state.source = src
                state.mtimes = {k: str(v) for k, v in cur.items()}
                state.cond.notify_all()
            dt = (time.time() - t0) * 1000
            stamp = time.strftime("%H:%M:%S")
            if err:
                print(f"[{stamp}] {prefix}构建失败（{dt:.0f} ms）\n{err}", flush=True)
            else:
                ch_info = f" [{', '.join(changed[:3])}]" if changed else ""
                print(f"[{stamp}] {prefix}已刷新 v={state.v}（{dt:.0f} ms）{ch_info}", flush=True)
        if (stop_event and stop_event.is_set()) or state.stopped:
            break
        state.wakeup.wait(timeout=0.25)
