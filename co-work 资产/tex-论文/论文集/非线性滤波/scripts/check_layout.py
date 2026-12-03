#!/usr/bin/env python3
"""毕业论文 PDF 版面自检脚本（零第三方依赖，仅需 poppler: pdftoppm / pdftotext）。

功能：
1. 版面大段空白与孤尾页检测（灰度投影，不把插图/公式误判为空白）
2. 参考文献英文标点后缺空格检测（自动跳过 URL 与 DOI）
3. `--bib-tail-info`：输出 "<参考文献总页数> <末页条目数>" 供 build.sh 自动孤尾页微调使用
"""
from __future__ import annotations

import argparse
import re
import subprocess
import tempfile
from pathlib import Path

_CHAP_RE = re.compile(r"^\s*(第\s*\d+\s*章|结\s*论|参\s*考\s*文\s*献|附\s*录|致\s*谢|攻读.*成果|AI\s*工具|摘\s*要|Abstract|目\s*录)")
_BIB_SPACE_RE = re.compile(r"(?:\b(?:et al|[A-Z])|\[[A-Z]{1,2}\]|\d{2,4})\.(?=[A-Za-z]|\d{4}\b)")
_URL_DOI_RE = re.compile(r"https?://\S+|DOI:\s*\S+", re.I)
_BIB_ITEM_RE = re.compile(r"^\s*(?:［|\[)\s*\d+\s*(?:］|\])", re.M)


def read_pgm_row_ink(path: Path, ink_thresh: int = 245) -> tuple[int, int, list[int]]:
    raw = path.read_bytes()
    assert raw[:2] == b"P5", f"unsupported format: {path}"
    idx, tokens = 2, []
    while len(tokens) < 3:
        while raw[idx] in b" \t\r\n":
            idx += 1
        if raw[idx] == ord("#"):
            idx = raw.index(b"\n", idx) + 1
            continue
        j = idx
        while raw[j] not in b" \t\r\n":
            j += 1
        tokens.append(int(raw[idx:j]))
        idx = j
    idx += 1
    w, h, _ = tokens
    mv = memoryview(raw)[idx : idx + w * h]
    counts = [sum(1 for b in mv[r * w : (r + 1) * w] if b < ink_thresh) for r in range(h)]
    return w, h, counts


def extract_page_texts(pdf: Path) -> list[str]:
    out = subprocess.check_output(["pdftotext", "-layout", str(pdf), "-"], text=True)
    pages = out.split("\f")
    return pages[:-1] if pages and not pages[-1] else pages


def page_summary(txt: str) -> tuple[str, str, str]:
    lines = [l.strip() for l in txt.splitlines() if l.strip()]
    if lines and ("哈尔滨工业大学" in lines[0] or "硕士学位论文" in lines[0]):
        lines = lines[1:]
    foot_no = ""
    if lines and (m := re.fullmatch(r"[-—\s]*(\d+|[IVXLCDM]+)[-—\s]*", lines[-1])):
        foot_no = m.group(1)
        lines = lines[:-1]
    return (lines[0][:40] if lines else "(空)"), (lines[-1][:45] if lines else "(空)"), foot_no


def bib_pages(texts: list[str]) -> list[tuple[int, str, str]]:
    """返回所有参考文献页的 (PDF页码, 页脚页码, 文本)。"""
    in_bib, out = False, []
    for pno, txt in enumerate(texts, 1):
        head, _, foot = page_summary(txt)
        if re.match(r"^\s*参\s*考\s*文\s*献", head):
            in_bib = True
        elif in_bib and re.match(r"^\s*(附\s*录|致\s*谢|攻读|AI\s*工具)", head):
            in_bib = False
        if in_bib:
            out.append((pno, foot or "-", txt))
    return out


def bib_tail_info(texts: list[str]) -> tuple[int, int]:
    """返回 (参考文献总页数, 末页条目数)。"""
    bp = bib_pages(texts)
    if not bp:
        return 0, 0
    return len(bp), len(_BIB_ITEM_RE.findall(bp[-1][2]))


def check_bib_punctuation(texts: list[str]) -> list[dict]:
    issues = []
    for pno, foot, txt in bib_pages(texts):
        clean = _URL_DOI_RE.sub("", txt)
        hits = [
            clean[max(0, m.start() - 6) : min(len(clean), m.end() + 14)].replace("\n", " ").strip()
            for m in _BIB_SPACE_RE.finditer(clean)
        ]
        if hits:
            issues.append({"page": pno, "foot": foot, "count": len(hits), "samples": " ; ".join(hits[:4])})
    return issues


def analyze_whitespace(
    pdf: Path,
    texts: list[str],
    *,
    dpi: int = 72,
    header_frac: float = 0.11,
    footer_frac: float = 0.115,
    min_ink_px: int = 3,
    gap_ratio: float = 0.18,
    bottom_ratio: float = 0.22,
    orphan_ratio: float = 0.25,
    start_page: int = 1,
) -> list[dict]:
    n_pages = len(texts)
    parsed = [page_summary(t) for t in texts]
    heads, tails, foots = [p[0] for p in parsed], [p[1] for p in parsed], [p[2] for p in parsed]
    results = []
    with tempfile.TemporaryDirectory() as td:
        prefix = Path(td) / "p"
        subprocess.run(
            ["pdftoppm", "-gray", "-r", str(dpi), "-f", str(start_page), str(pdf), str(prefix)],
            check=True,
        )
        pgms = sorted(Path(td).glob("p-*.pgm"), key=lambda p: int(p.stem.split("-")[-1]))
        for pgm in pgms:
            pno = int(pgm.stem.split("-")[-1])
            _, h, counts = read_pgm_row_ink(pgm)
            y0, y1 = int(h * header_frac), int(h * (1.0 - footer_frac))
            body = counts[y0:y1]
            bh = len(body)
            ink_rows = [i for i, c in enumerate(body) if c >= min_ink_px]
            base = {"page": pno, "foot": foots[pno - 1] or "-", "head": heads[pno - 1], "tail": tails[pno - 1]}
            if not ink_rows:
                results.append({**base, "kind": "完全空白页", "ratio": 1.0, "detail": "版心无内容"})
                continue
            last_ink = ink_rows[-1]
            max_gap, gap_pos = 0, (0, 0)
            for a, b in zip(ink_rows, ink_rows[1:]):
                if (g := b - a - 1) > max_gap:
                    max_gap, gap_pos = g, (a, b)
            mid_r, bot_r, used_r = max_gap / bh, (bh - 1 - last_ink) / bh, (last_ink + 1) / bh
            nxt_is_chap = (pno < n_pages) and bool(_CHAP_RE.match(heads[pno]))
            cur_is_front = bool(re.match(r"^\s*(摘\s*要|Abstract|目\s*录|致\s*谢|攻读|AI\s*工具)", heads[pno - 1]))
            if mid_r >= gap_ratio:
                results.append({**base, "kind": "页中大空白带", "ratio": mid_r, "detail": f"版心 {gap_pos[0]/bh:.0%}–{gap_pos[1]/bh:.0%} 处空白 {mid_r:.0%}"})
            if bot_r >= bottom_ratio and not cur_is_front:
                if nxt_is_chap or pno == n_pages:
                    if used_r <= orphan_ratio:
                        results.append({**base, "kind": "孤尾页(章末/文献末)", "ratio": bot_r, "detail": f"正文仅占 {used_r:.0%}，底部留白 {bot_r:.0%}"})
                else:
                    results.append({**base, "kind": "正文底部异常留白", "ratio": bot_r, "detail": f"非章末页，底部留白 {bot_r:.0%}（下页首行：{heads[pno][:20]}）"})
    return results


def main() -> int:
    ap = argparse.ArgumentParser(description="毕业论文 PDF 版面留白与参考文献标点自检")
    ap.add_argument("pdf", type=Path, help="目标 PDF 路径")
    ap.add_argument("--bib-tail-info", action="store_true", help="仅输出 '<参考文献总页数> <末页条目数>'")
    ap.add_argument("--dpi", type=int, default=72)
    ap.add_argument("--start-page", type=int, default=8, help="起始 PDF 页码（默认 8，跳过封面与目录）")
    ap.add_argument("--gap-ratio", type=float, default=0.18)
    ap.add_argument("--bottom-ratio", type=float, default=0.22)
    ap.add_argument("--orphan-ratio", type=float, default=0.25)
    args = ap.parse_args()
    texts = extract_page_texts(args.pdf)
    if args.bib_tail_info:
        pages, cnt = bib_tail_info(texts)
        print(f"{pages} {cnt}")
        return 0
    items = analyze_whitespace(
        args.pdf, texts, dpi=args.dpi, gap_ratio=args.gap_ratio,
        bottom_ratio=args.bottom_ratio, orphan_ratio=args.orphan_ratio, start_page=args.start_page,
    )
    if not items:
        print(f"[版面自检 OK] {args.pdf.name}: 正文无大段异常留白或孤尾页。")
    else:
        print(f"[版面自检] 共检出 {len(items)} 处留白问题（{args.pdf.name}）：")
        for it in items:
            print(f"  - PDF第{it['page']}页 (正文第{it['foot']}页) [{it['kind']}] {it['detail']} | 末行: {it['tail']}")
    bib_issues = check_bib_punctuation(texts)
    if not bib_issues:
        print("[版面自检 OK] 参考文献英文标点空格规范。")
    else:
        total = sum(x["count"] for x in bib_issues)
        print(f"[版面自检] 参考文献英文标点后缺空格共 {total} 处（{len(bib_issues)} 页）：")
        for x in bib_issues:
            print(f"  - PDF第{x['page']}页 (正文第{x['foot']}页) {x['count']}处: {x['samples']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
