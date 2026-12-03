#!/usr/bin/env bash
# 从任意工作目录构建，所有路径均加引号以支持中文和空格。
set -euo pipefail
template_dir="$(cd -- "$(dirname -- "$0")" && pwd)"
cd "$template_dir"
report_main=main
for program in xelatex bibtex; do
  command -v "$program" >/dev/null || { echo "缺少编译程序：$program" >&2; exit 1; }
done
mkdir -p build output
rm -f build/bibsep.tex
# BibTeX 从模板根查找引用库和本地 BST，输出仍留在 build 中。
export BIBINPUTS="$template_dir:${BIBINPUTS-}"
export BSTINPUTS="$template_dir:${BSTINPUTS-}"
compile_tex() {
  xelatex -halt-on-error -synctex=1 -interaction=nonstopmode \
    -file-line-error -output-directory=build "$report_main.tex"
}
compile_tex
if grep -q '^\\citation' "build/$report_main.aux"; then
  bibtex "build/$report_main"
else
  # 无引用时清空旧的生成 BBL，避免残留上次参考文献。
  : > "build/$report_main.bbl"
fi
compile_tex
compile_tex
# 参考文献孤尾页自动微调：末页仅剩 1–3 条时，在安全范围内微调条目间距（绝不动字号/行距）。
if command -v python3 >/dev/null && command -v pdftotext >/dev/null && [[ -f scripts/check_layout.py ]]; then
  read -r bib_pages bib_tail_cnt < <(python3 scripts/check_layout.py "build/$report_main.pdf" --bib-tail-info)
  if (( bib_pages > 1 && bib_tail_cnt >= 1 && bib_tail_cnt <= 3 )); then
    adjusted=0
    for sep in -2.4pt -2.8pt -3.2pt -3.6pt; do
      printf '\\newcommand{\\thesisBibItemSep}{%s}\n' "$sep" > build/bibsep.tex
      compile_tex >/dev/null
      read -r new_pages _ < <(python3 scripts/check_layout.py "build/$report_main.pdf" --bib-tail-info)
      if (( new_pages < bib_pages )); then
        compile_tex >/dev/null
        echo "[自动排版] 参考文献末页原剩 ${bib_tail_cnt} 条，已自动微调 itemsep=${sep} 收回（${bib_pages}→${new_pages} 页）。"
        adjusted=1
        break
      fi
    done
    if (( adjusted == 0 )); then
      rm -f build/bibsep.tex
      compile_tex >/dev/null
      echo "[自动排版] 参考文献末页剩 ${bib_tail_cnt} 条，安全上限(-3.6pt)内无法收回，已保持默认 -2pt。"
    fi
  fi
fi
# 不发布存在未解析交叉引用或溢出的输出。
if grep -En 'undefined|Overfull|Missing character:|Fatal|Emergency stop|! LaTeX Error' "build/$report_main.log"; then
  echo "发现未解析引用、溢出或编译错误，请检查 build 日志。" >&2
  exit 2
fi
cp "build/$report_main.pdf" "output/$report_main.pdf"
echo "编译完成：$template_dir/output/$report_main.pdf"
if command -v python3 >/dev/null && command -v pdftoppm >/dev/null && [[ -f scripts/check_layout.py ]]; then
  python3 scripts/check_layout.py "output/$report_main.pdf" --start-page 8
fi
