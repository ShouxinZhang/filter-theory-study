#!/usr/bin/env python3
"""Build the Chinese blind-review PDF and abstract for this HITSZ thesis template."""
import argparse
import fcntl
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

BLIND_COVER = r"""\makeatletter
\phantomsection
\pdfbookmark[0]{\hit@ctitle}{ctitle}
\xiaosi[1]
\begin{titlepage}
\hit@second@titlepage
\end{titlepage}
\normalsize
\hit@makeabstract
\makeatother"""
PRIVATE_FIELDS = (
    "cauthor", "csupervisor", "cstudentid", "firstpagecdate", "cdate",
    "eauthor", "esupervisor", "edate",
)


def compact(text):
    return "".join(text.split()).casefold()


def prepare(project, work, student_id, owners):
    # Copy fresh inputs, including local figures and the project's build recipe.
    # Keep generated files and the independent HTML edition out of the build.
    ignored = {"build", "output", "outputs", ".git", "html"}
    shutil.copytree(project, work, ignore=lambda p, names: ignored if Path(p) == project else ())
    cover = work / "config/cover.tex"
    text = cover.read_text()
    fields = {}
    for key in PRIVATE_FIELDS:
        pattern = rf"(?m)^(\s*{key}\s*=\s*\{{)([^{{}}\n]+)(\}})"
        matches = list(re.finditer(pattern, text))
        if len(matches) != 1:
            raise ValueError(f"无法在 config/cover.tex 唯一识别字段 {key}")
        m = matches[0]
        fields[key] = m[2].strip()
        text = text[:m.start(2)] + text[m.end(2):]
    if fields["cstudentid"] != student_id:
        raise ValueError("学号与 config/cover.tex 不一致")
    cover.write_text(text)
    main = work / "main.tex"
    text = main.read_text()
    for command, replacement in [(r"\makecover", BLIND_COVER),
                                 (r"\authorization", ""),
                                 (r"\input{back/acknowledgements}", "")]:
        pattern = r"(?m)^[ \t]*" + re.escape(command) + r"[ \t]*(?:%[^\n]*)?$"
        text, count = re.subn(pattern, lambda _: replacement, text)
        if count != 1:
            raise ValueError(f"main.tex 结构不符：{command}")
    text = re.sub(r"(?m)^[ \t]*\\(?:input|include)\{back/(?:resume|biography|cv)(?:\.tex)?\}[ \t]*(?:%[^\n]*)?$", "", text)
    main.write_text(text)

    names = [fields["cauthor"], student_id]
    # The Chinese adviser field may have the title attached without whitespace.
    adviser = re.sub(r"\s*(?:副教授|教授|讲师|研究员)\s*$", "", fields["csupervisor"])
    names.append(adviser)
    publication_names = {fields["cauthor"]: "作者", adviser: "导师"}
    for field in ("eauthor", "esupervisor"):
        name = re.sub(r"^(?:Prof(?:essor)?|Dr)\.?\s+", "", fields[field], flags=re.I)
        variants = [name, " ".join(reversed(name.split()))]
        names.extend(variants)
        for variant in variants:
            publication_names[variant] = "author" if field == "eauthor" else "supervisor"
    owners = {compact(x) for x in [*owners, fields["eauthor"], " ".join(reversed(fields["eauthor"].split()))]}
    names.extend(owners)
    # Remove only the author's GitHub links. Keep third-party citations.
    personal_url = r"https?://(?:www\.)?github\.com/(?:" + "|".join(re.escape(x) for x in owners) + r")(?=/|[}])[^{}]*"
    link = r"\\url\{" + personal_url + r"\}"
    for path in work.rglob("*.tex"):
        original = path.read_text()
        edited = re.sub(r"（" + link + r"）|：" + link + "|" + link, "", original, flags=re.I)
        edited = re.sub(r"\\href\{" + personal_url + r"\}\{([^{}]*)\}", r"\1", edited, flags=re.I)
        if path == work / "back/publications.tex":
            for name, role in publication_names.items():
                if name:
                    edited = re.sub(re.escape(name), role, edited, flags=re.I)
        if edited != original:
            path.write_text(edited)
    return names


def check(pdf, work, names):
    def extract(*cmd):
        return subprocess.check_output([*cmd, str(pdf)], text=True)

    pages = subprocess.check_output(["pdftotext", "-layout", str(pdf), "-"], text=True).split("\f")
    combined = compact("".join(pages) + extract("pdfinfo") + extract("pdfinfo", "-meta") + extract("pdfinfo", "-url"))
    for name in names:
        if name and compact(name) in combined:
            raise ValueError(f"匿名核验发现身份信息：{name}")
    for title in ("学位论文原创性声明", "个人简历", "个人简介", "致谢"):
        if any(compact(line) == title for page in pages for line in page.splitlines()):
            raise ValueError(f"匿名稿含须删除的页面：{title}")
    for label in ("硕士研究生", "导师", "答辩日期"):
        if label + "：" not in [compact(line) for line in pages[0].splitlines()]:
            raise ValueError(f"匿名中文内扉页字段异常：{label}")
    if not re.search(r"(?m)^\s*摘[ \t]*要\s*$", pages[1]):
        raise ValueError("中文摘要没有紧随匿名内扉页")
    source = (work / "front/abstracts.tex").read_text()
    match = re.search(r"\\begin\{cabstract\}(.*?)\\end\{cabstract\}", source, re.S)
    if not match:
        raise ValueError("未找到中文摘要")
    abstract = match[1].strip()
    # The current thesis uses plain Chinese prose. Compare the whole body to
    # the typeset abstract, tolerating line wraps but not omitted sentences.
    body = []
    for page in pages[1:]:
        for line in page.splitlines():
            if compact(line).startswith("关键词："):
                if compact("".join(body)) != compact(abstract) or not abstract:
                    raise ValueError("摘要 TXT 与排版后的中文摘要不一致，请检查文本与 TeX 标记")
                return abstract + "\n"
            if compact(line) not in {"摘要", "哈尔滨工业大学硕士学位论文"} and not re.fullmatch(r"-[IVXLCDM]+-", "".join(line.split())):
                body.append(line)
    raise ValueError("中文摘要缺少关键词分界")


def publish(output, pdf, abstract, student_id):
    # Stage on the destination filesystem. Serialize writers and roll back the
    # first replacement if the second one fails.
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as tmp:
        stage = Path(tmp)
        prefix = f"10213_{student_id}"
        targets = [output / (prefix + suffix) for suffix in ("_LW.pdf", "_ZY.txt")]
        shutil.copyfile(pdf, stage / targets[0].name)
        (stage / targets[1].name).write_text(abstract, encoding="utf-8")
        fd = os.open(output, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            first, second = targets
            backup = stage / "previous.pdf"
            if first.exists():
                os.link(first, backup)
            (stage / first.name).replace(first)
            try:
                (stage / second.name).replace(second)
            except OSError:
                if backup.exists():
                    backup.replace(first)
                else:
                    first.unlink()
                raise
        finally:
            os.close(fd)
    return targets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="含 main.tex 和 build.sh 的论文目录")
    parser.add_argument("student_id", help="封面配置中的学号")
    parser.add_argument("output", type=Path, help="第三方微云的本地输出目录")
    parser.add_argument("--github-owner", action="append", default=[], help="附加的私人仓库账号，可重复")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9]+", args.student_id):
        parser.error("学号只允许英文字母与数字")
    project = args.project.resolve()
    with TemporaryDirectory(prefix="hitsz-blind-") as tmp:
        work = Path(tmp) / "thesis"
        names = prepare(project, work, args.student_id, args.github_owner)
        result = subprocess.run(["bash", "build.sh"], cwd=work, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)
        if result.returncode:
            raise ValueError("匿名编译失败\n" + "\n".join(result.stdout.splitlines()[-25:]))
        pdf = work / "build/main.pdf"
        abstract = check(pdf, work, names)
        for path in publish(args.output, pdf, abstract, args.student_id):
            print(path)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
