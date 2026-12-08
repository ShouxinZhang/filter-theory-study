use pulldown_cmark::{CodeBlockKind, Event, HeadingLevel, Options, Parser, Tag, TagEnd};

/// Markdown 块级抽象语法树节点。
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum MdBlock {
    Heading {
        level: u8,
        inlines: Vec<MdInline>,
    },
    Paragraph(Vec<MdInline>),
    CodeBlock {
        lang: String,
        code: String,
    },
    MathBlock {
        tex: String,
    },
    Quote(Vec<MdBlock>),
    List {
        ordered_start: Option<u64>,
        items: Vec<Vec<MdBlock>>,
    },
    Table {
        headers: Vec<Vec<MdInline>>,
        rows: Vec<Vec<Vec<MdInline>>>,
    },
    ThematicBreak,
}

/// Markdown 行内抽象语法树节点。
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum MdInline {
    Text(String),
    Strong(Vec<MdInline>),
    Emphasis(Vec<MdInline>),
    Strikethrough(Vec<MdInline>),
    Code(String),
    InlineMath(String),
    Link {
        text: String,
        url: String,
    },
    SoftBreak,
    HardBreak,
}

/// 预处理 LaTeX 数学分隔符：仅在非 fenced code block（```` ``` ```` / `~~~`）
/// 与非 inline code（`` `...` ``）区域内，将 `\[...\]` 转为 `$$...$$`、
/// 将 `\(...\)` 转为 `$...$`。绝不破坏代码块内的 `$HOME` 或 `\[`。
pub fn preprocess_math_delimiters(input: &str) -> String {
    let mut out = String::with_capacity(input.len() + 16);
    let mut fence: Option<(char, usize)> = None;
    let mut in_display_math = false;
    let mut in_inline_math = false;

    for segment in input.split_inclusive('\n') {
        let (line_body, line_ending) = match segment.strip_suffix("\r\n") {
            Some(body) => (body, "\r\n"),
            None => match segment.strip_suffix('\n') {
                Some(body) => (body, "\n"),
                None => (segment, ""),
            },
        };

        if let Some((f_char, f_len)) = fence {
            out.push_str(segment);
            if is_closing_fence(line_body, f_char, f_len) {
                fence = None;
            }
            continue;
        }

        if !in_display_math && !in_inline_math {
            if let Some((f_char, f_len)) = detect_opening_fence(line_body) {
                fence = Some((f_char, f_len));
                out.push_str(segment);
                continue;
            }
        }

        process_line_math(
            line_body,
            &mut out,
            &mut in_display_math,
            &mut in_inline_math,
        );
        out.push_str(line_ending);
    }

    out
}

/// 检测行首（允许缩进与引用前缀 `>`）是否开启 fenced code block。
fn detect_opening_fence(line: &str) -> Option<(char, usize)> {
    let trimmed = strip_quote_and_indent(line);
    let first = trimmed.chars().next()?;
    if first != '`' && first != '~' {
        return None;
    }
    let count = trimmed.chars().take_while(|&c| c == first).count();
    if count < 3 {
        return None;
    }
    // CommonMark: backtick fence 的 info string 中不能包含反引号
    if first == '`' && trimmed[count..].contains('`') {
        return None;
    }
    Some((first, count))
}

/// 检测行首是否关闭当前 fenced code block。
fn is_closing_fence(line: &str, fence_char: char, min_len: usize) -> bool {
    let trimmed = strip_quote_and_indent(line);
    let count = trimmed.chars().take_while(|&c| c == fence_char).count();
    count >= min_len && trimmed[count..].trim().is_empty()
}

/// 剥离前导空白与块引用标记 `>`，用于识别嵌套在列表或引用中的围栏代码块。
fn strip_quote_and_indent(mut s: &str) -> &str {
    loop {
        s = s.trim_start_matches([' ', '\t']);
        if let Some(rest) = s.strip_prefix('>') {
            s = rest;
        } else {
            return s;
        }
    }
}

/// 逐字节扫描单行非代码块文本，跳过 inline code span 并转换 `\[...\]` / `\(...\)`。
fn process_line_math(
    line: &str,
    out: &mut String,
    in_display_math: &mut bool,
    in_inline_math: &mut bool,
) {
    let bytes = line.as_bytes();
    let len = bytes.len();
    let mut i = 0;

    while i < len {
        // 在非数学环境中优先跳过 inline code span（`...` / ``...``）
        if !*in_display_math && !*in_inline_math && bytes[i] == b'`' {
            let tick_start = i;
            while i < len && bytes[i] == b'`' {
                i += 1;
            }
            let tick_count = i - tick_start;

            if let Some(close_end) = find_closing_backticks(bytes, i, tick_count) {
                out.push_str(&line[tick_start..close_end]);
                i = close_end;
            } else {
                out.push_str(&line[tick_start..i]);
            }
            continue;
        }

        if bytes[i] == b'\\' && i + 1 < len {
            let next = bytes[i + 1];
            match next {
                // 双反斜杠原样保留并前进 2 字节，防止 `\\[` 或 `\\]` 误匹配
                b'\\' => {
                    out.push_str("\\\\");
                    i += 2;
                    continue;
                }
                b'[' if !*in_display_math && !*in_inline_math => {
                    *in_display_math = true;
                    out.push_str("$$");
                    i += 2;
                    continue;
                }
                b']' if *in_display_math => {
                    *in_display_math = false;
                    out.push_str("$$");
                    i += 2;
                    continue;
                }
                b'(' if !*in_display_math && !*in_inline_math => {
                    *in_inline_math = true;
                    out.push('$');
                    i += 2;
                    continue;
                }
                b')' if *in_inline_math => {
                    *in_inline_math = false;
                    out.push('$');
                    i += 2;
                    continue;
                }
                _ => {}
            }
        }

        // 安全按 UTF-8 字符边界复制
        let ch = line[i..].chars().next().unwrap();
        out.push(ch);
        i += ch.len_utf8();
    }
}

/// 在当前行中查找与 `tick_count` 等长的闭合反引号序列，返回闭合后的字节偏移。
fn find_closing_backticks(bytes: &[u8], start: usize, tick_count: usize) -> Option<usize> {
    let len = bytes.len();
    let mut j = start;
    while j < len {
        if bytes[j] == b'`' {
            let run_start = j;
            while j < len && bytes[j] == b'`' {
                j += 1;
            }
            if j - run_start == tick_count {
                return Some(j);
            }
        } else {
            j += 1;
        }
    }
    None
}

/// 内部中间行内节点：在规约段落时区分 `DisplayMath`，便于提升为独立 `MdBlock::MathBlock`。
#[derive(Debug, Clone)]
enum RawInline {
    Inline(MdInline),
    DisplayMath(String),
}

enum BlockFrame {
    Root(Vec<MdBlock>),
    Heading {
        level: u8,
        inlines: Vec<RawInline>,
    },
    Paragraph(Vec<RawInline>),
    CodeBlock {
        lang: String,
        code: String,
    },
    Quote(Vec<MdBlock>),
    List {
        ordered_start: Option<u64>,
        items: Vec<Vec<MdBlock>>,
    },
    ListItem {
        blocks: Vec<MdBlock>,
        pending_inlines: Vec<RawInline>,
    },
    Table {
        headers: Vec<Vec<MdInline>>,
        rows: Vec<Vec<Vec<MdInline>>>,
        in_head: bool,
        current_row: Vec<Vec<MdInline>>,
    },
    TableCell(Vec<RawInline>),
}

enum InlineFrame {
    Strong(Vec<MdInline>),
    Emphasis(Vec<MdInline>),
    Strikethrough(Vec<MdInline>),
    Link { url: String, text: String },
}

/// 解析 Markdown 文本为结构化 `Vec<MdBlock>` AST。
pub fn parse_markdown(input: &str) -> Vec<MdBlock> {
    let preprocessed = preprocess_math_delimiters(input);
    let options = Options::ENABLE_TABLES
        | Options::ENABLE_STRIKETHROUGH
        | Options::ENABLE_TASKLISTS
        | Options::ENABLE_MATH;

    let parser = Parser::new_ext(&preprocessed, options);

    let mut block_stack: Vec<BlockFrame> = vec![BlockFrame::Root(Vec::new())];
    let mut inline_stack: Vec<InlineFrame> = Vec::new();

    for event in parser {
        match event {
            Event::Start(tag) => match tag {
                Tag::Heading { level, .. } => {
                    block_stack.push(BlockFrame::Heading {
                        level: heading_level_to_u8(level),
                        inlines: Vec::new(),
                    });
                }
                Tag::Paragraph => {
                    flush_list_item_pending(&mut block_stack);
                    block_stack.push(BlockFrame::Paragraph(Vec::new()));
                }
                Tag::CodeBlock(kind) => {
                    flush_list_item_pending(&mut block_stack);
                    let lang = match kind {
                        CodeBlockKind::Fenced(info) => {
                            info.split_whitespace().next().unwrap_or("").to_string()
                        }
                        CodeBlockKind::Indented => String::new(),
                    };
                    block_stack.push(BlockFrame::CodeBlock {
                        lang,
                        code: String::new(),
                    });
                }
                Tag::BlockQuote(_) => {
                    flush_list_item_pending(&mut block_stack);
                    block_stack.push(BlockFrame::Quote(Vec::new()));
                }
                Tag::List(ordered_start) => {
                    flush_list_item_pending(&mut block_stack);
                    block_stack.push(BlockFrame::List {
                        ordered_start,
                        items: Vec::new(),
                    });
                }
                Tag::Item => {
                    block_stack.push(BlockFrame::ListItem {
                        blocks: Vec::new(),
                        pending_inlines: Vec::new(),
                    });
                }
                Tag::Table(_) => {
                    flush_list_item_pending(&mut block_stack);
                    block_stack.push(BlockFrame::Table {
                        headers: Vec::new(),
                        rows: Vec::new(),
                        in_head: false,
                        current_row: Vec::new(),
                    });
                }
                Tag::TableHead => {
                    if let Some(BlockFrame::Table {
                        in_head,
                        current_row,
                        ..
                    }) = block_stack.last_mut()
                    {
                        *in_head = true;
                        current_row.clear();
                    }
                }
                Tag::TableRow => {
                    if let Some(BlockFrame::Table {
                        in_head,
                        current_row,
                        ..
                    }) = block_stack.last_mut()
                    {
                        *in_head = false;
                        current_row.clear();
                    }
                }
                Tag::TableCell => {
                    block_stack.push(BlockFrame::TableCell(Vec::new()));
                }
                Tag::Strong => {
                    inline_stack.push(InlineFrame::Strong(Vec::new()));
                }
                Tag::Emphasis => {
                    inline_stack.push(InlineFrame::Emphasis(Vec::new()));
                }
                Tag::Strikethrough => {
                    inline_stack.push(InlineFrame::Strikethrough(Vec::new()));
                }
                Tag::Link { dest_url, .. } => {
                    inline_stack.push(InlineFrame::Link {
                        url: dest_url.into_string(),
                        text: String::new(),
                    });
                }
                _ => {}
            },
            Event::End(tag_end) => match tag_end {
                TagEnd::Heading(_) => {
                    if let Some(BlockFrame::Heading { level, inlines }) = block_stack.pop() {
                        let resolved = raw_inlines_to_plain(inlines);
                        push_block(&mut block_stack, MdBlock::Heading {
                            level,
                            inlines: resolved,
                        });
                    }
                }
                TagEnd::Paragraph => {
                    if let Some(BlockFrame::Paragraph(inlines)) = block_stack.pop() {
                        for block in split_raw_inlines_to_blocks(inlines) {
                            push_block(&mut block_stack, block);
                        }
                    }
                }
                TagEnd::CodeBlock => {
                    if let Some(BlockFrame::CodeBlock { lang, mut code }) = block_stack.pop() {
                        if code.ends_with('\n') {
                            code.pop();
                            if code.ends_with('\r') {
                                code.pop();
                            }
                        }
                        push_block(&mut block_stack, MdBlock::CodeBlock { lang, code });
                    }
                }
                TagEnd::BlockQuote(_) => {
                    if let Some(BlockFrame::Quote(blocks)) = block_stack.pop() {
                        push_block(&mut block_stack, MdBlock::Quote(blocks));
                    }
                }
                TagEnd::List(_) => {
                    if let Some(BlockFrame::List {
                        ordered_start,
                        items,
                    }) = block_stack.pop()
                    {
                        push_block(&mut block_stack, MdBlock::List {
                            ordered_start,
                            items,
                        });
                    }
                }
                TagEnd::Item => {
                    if let Some(BlockFrame::ListItem {
                        mut blocks,
                        pending_inlines,
                    }) = block_stack.pop()
                    {
                        blocks.extend(split_raw_inlines_to_blocks(pending_inlines));
                        if let Some(BlockFrame::List { items, .. }) = block_stack.last_mut() {
                            items.push(blocks);
                        }
                    }
                }
                TagEnd::TableHead => {
                    if let Some(BlockFrame::Table {
                        headers,
                        in_head,
                        current_row,
                        ..
                    }) = block_stack.last_mut()
                    {
                        *headers = std::mem::take(current_row);
                        *in_head = false;
                    }
                }
                TagEnd::TableRow => {
                    if let Some(BlockFrame::Table {
                        rows, current_row, ..
                    }) = block_stack.last_mut()
                    {
                        rows.push(std::mem::take(current_row));
                    }
                }
                TagEnd::TableCell => {
                    if let Some(BlockFrame::TableCell(inlines)) = block_stack.pop() {
                        let cell = raw_inlines_to_plain(inlines);
                        if let Some(BlockFrame::Table { current_row, .. }) = block_stack.last_mut()
                        {
                            current_row.push(cell);
                        }
                    }
                }
                TagEnd::Table => {
                    if let Some(BlockFrame::Table { headers, rows, .. }) = block_stack.pop() {
                        push_block(&mut block_stack, MdBlock::Table { headers, rows });
                    }
                }
                TagEnd::Strong => {
                    if let Some(InlineFrame::Strong(children)) = inline_stack.pop() {
                        push_inline(
                            &mut block_stack,
                            &mut inline_stack,
                            MdInline::Strong(children),
                        );
                    }
                }
                TagEnd::Emphasis => {
                    if let Some(InlineFrame::Emphasis(children)) = inline_stack.pop() {
                        push_inline(
                            &mut block_stack,
                            &mut inline_stack,
                            MdInline::Emphasis(children),
                        );
                    }
                }
                TagEnd::Strikethrough => {
                    if let Some(InlineFrame::Strikethrough(children)) = inline_stack.pop() {
                        push_inline(
                            &mut block_stack,
                            &mut inline_stack,
                            MdInline::Strikethrough(children),
                        );
                    }
                }
                TagEnd::Link => {
                    if let Some(InlineFrame::Link { url, text }) = inline_stack.pop() {
                        let display_text = if text.is_empty() { url.clone() } else { text };
                        push_inline(
                            &mut block_stack,
                            &mut inline_stack,
                            MdInline::Link {
                                text: display_text,
                                url,
                            },
                        );
                    }
                }
                _ => {}
            },
            Event::Text(text) => {
                if let Some(BlockFrame::CodeBlock { code, .. }) = block_stack.last_mut() {
                    code.push_str(&text);
                } else {
                    push_inline(
                        &mut block_stack,
                        &mut inline_stack,
                        MdInline::Text(text.into_string()),
                    );
                }
            }
            Event::Code(code) => {
                push_inline(
                    &mut block_stack,
                    &mut inline_stack,
                    MdInline::Code(code.into_string()),
                );
            }
            Event::InlineMath(tex) => {
                push_inline(
                    &mut block_stack,
                    &mut inline_stack,
                    MdInline::InlineMath(tex.trim().to_string()),
                );
            }
            Event::DisplayMath(tex) => {
                let cleaned = tex.trim().to_string();
                if matches!(
                    block_stack.last(),
                    Some(BlockFrame::Paragraph(_)) | Some(BlockFrame::ListItem { .. })
                ) && inline_stack.is_empty()
                {
                    push_raw_inline(&mut block_stack, RawInline::DisplayMath(cleaned));
                } else if matches!(
                    block_stack.last(),
                    Some(BlockFrame::Root(_)) | Some(BlockFrame::Quote(_))
                ) && inline_stack.is_empty()
                {
                    push_block(&mut block_stack, MdBlock::MathBlock { tex: cleaned });
                } else {
                    push_inline(
                        &mut block_stack,
                        &mut inline_stack,
                        MdInline::InlineMath(cleaned),
                    );
                }
            }
            Event::SoftBreak => {
                if let Some(BlockFrame::CodeBlock { code, .. }) = block_stack.last_mut() {
                    code.push('\n');
                } else {
                    push_inline(&mut block_stack, &mut inline_stack, MdInline::SoftBreak);
                }
            }
            Event::HardBreak => {
                push_inline(&mut block_stack, &mut inline_stack, MdInline::HardBreak);
            }
            Event::Rule => {
                flush_list_item_pending(&mut block_stack);
                push_block(&mut block_stack, MdBlock::ThematicBreak);
            }
            Event::TaskListMarker(checked) => {
                let marker = if checked { "[x] " } else { "[ ] " };
                push_inline(
                    &mut block_stack,
                    &mut inline_stack,
                    MdInline::Text(marker.to_string()),
                );
            }
            Event::Html(html) | Event::InlineHtml(html) => {
                if let Some(BlockFrame::CodeBlock { code, .. }) = block_stack.last_mut() {
                    code.push_str(&html);
                } else {
                    push_inline(
                        &mut block_stack,
                        &mut inline_stack,
                        MdInline::Text(html.into_string()),
                    );
                }
            }
            Event::FootnoteReference(name) => {
                push_inline(
                    &mut block_stack,
                    &mut inline_stack,
                    MdInline::Text(format!("[^{name}]")),
                );
            }
        }
    }

    match block_stack.into_iter().next() {
        Some(BlockFrame::Root(blocks)) => blocks,
        _ => Vec::new(),
    }
}

fn heading_level_to_u8(level: HeadingLevel) -> u8 {
    match level {
        HeadingLevel::H1 => 1,
        HeadingLevel::H2 => 2,
        HeadingLevel::H3 => 3,
        HeadingLevel::H4 => 4,
        HeadingLevel::H5 => 5,
        HeadingLevel::H6 => 6,
    }
}

fn flush_list_item_pending(block_stack: &mut [BlockFrame]) {
    if let Some(BlockFrame::ListItem {
        blocks,
        pending_inlines,
    }) = block_stack.last_mut()
    {
        if !pending_inlines.is_empty() {
            let drained = std::mem::take(pending_inlines);
            blocks.extend(split_raw_inlines_to_blocks(drained));
        }
    }
}

fn push_block(block_stack: &mut [BlockFrame], block: MdBlock) {
    match block_stack.last_mut() {
        Some(BlockFrame::Root(blocks)) | Some(BlockFrame::Quote(blocks)) => {
            blocks.push(block);
        }
        Some(BlockFrame::ListItem { blocks, .. }) => {
            blocks.push(block);
        }
        _ => {}
    }
}

fn push_raw_inline(block_stack: &mut [BlockFrame], raw: RawInline) {
    match block_stack.last_mut() {
        Some(BlockFrame::Paragraph(inlines))
        | Some(BlockFrame::Heading { inlines, .. })
        | Some(BlockFrame::TableCell(inlines))
        | Some(BlockFrame::ListItem {
            pending_inlines: inlines,
            ..
        }) => {
            if let RawInline::Inline(MdInline::Text(ref new_txt)) = raw {
                if let Some(RawInline::Inline(MdInline::Text(prev))) = inlines.last_mut() {
                    prev.push_str(new_txt);
                    return;
                }
            }
            inlines.push(raw);
        }
        _ => {}
    }
}

fn push_inline(
    block_stack: &mut [BlockFrame],
    inline_stack: &mut [InlineFrame],
    inline: MdInline,
) {
    if let Some(frame) = inline_stack.last_mut() {
        match frame {
            InlineFrame::Strong(children)
            | InlineFrame::Emphasis(children)
            | InlineFrame::Strikethrough(children) => {
                append_inline_merged(children, inline);
            }
            InlineFrame::Link { text, .. } => {
                append_inline_as_plain_text(text, &inline);
            }
        }
    } else {
        push_raw_inline(block_stack, RawInline::Inline(inline));
    }
}

fn append_inline_merged(target: &mut Vec<MdInline>, inline: MdInline) {
    if let MdInline::Text(ref new_txt) = inline {
        if let Some(MdInline::Text(prev)) = target.last_mut() {
            prev.push_str(new_txt);
            return;
        }
    }
    target.push(inline);
}

fn append_inline_as_plain_text(buf: &mut String, inline: &MdInline) {
    match inline {
        MdInline::Text(s) | MdInline::Code(s) | MdInline::InlineMath(s) => buf.push_str(s),
        MdInline::Strong(v) | MdInline::Emphasis(v) | MdInline::Strikethrough(v) => {
            for child in v {
                append_inline_as_plain_text(buf, child);
            }
        }
        MdInline::Link { text, .. } => buf.push_str(text),
        MdInline::SoftBreak | MdInline::HardBreak => buf.push(' '),
    }
}

fn raw_inlines_to_plain(raws: Vec<RawInline>) -> Vec<MdInline> {
    let mut out = Vec::with_capacity(raws.len());
    for raw in raws {
        match raw {
            RawInline::Inline(inline) => append_inline_merged(&mut out, inline),
            RawInline::DisplayMath(tex) => out.push(MdInline::InlineMath(tex)),
        }
    }
    out
}

/// 将段落内的行内序列拆分为 `Paragraph` 与独立 `MathBlock`。
/// 当段落仅含单个 `DisplayMath`（允许周围仅空白/换行）时，直接规约为单个 `MdBlock::MathBlock`。
fn split_raw_inlines_to_blocks(raws: Vec<RawInline>) -> Vec<MdBlock> {
    let mut blocks = Vec::new();
    let mut current: Vec<MdInline> = Vec::new();

    for raw in raws {
        match raw {
            RawInline::Inline(inline) => append_inline_merged(&mut current, inline),
            RawInline::DisplayMath(tex) => {
                trim_edge_breaks(&mut current);
                if has_non_whitespace_inline(&current) {
                    blocks.push(MdBlock::Paragraph(std::mem::take(&mut current)));
                } else {
                    current.clear();
                }
                blocks.push(MdBlock::MathBlock { tex });
            }
        }
    }

    trim_edge_breaks(&mut current);
    if has_non_whitespace_inline(&current) {
        blocks.push(MdBlock::Paragraph(current));
    }

    blocks
}

fn trim_edge_breaks(inlines: &mut Vec<MdInline>) {
    while matches!(inlines.first(), Some(MdInline::SoftBreak)) {
        inlines.remove(0);
    }
    while matches!(inlines.last(), Some(MdInline::SoftBreak)) {
        inlines.pop();
    }
}

fn has_non_whitespace_inline(inlines: &[MdInline]) -> bool {
    inlines.iter().any(|item| match item {
        MdInline::Text(s) => !s.trim().is_empty(),
        MdInline::SoftBreak => false,
        _ => true,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_headings_lists_and_tables() {
        let md = "\
# 一级标题

## 二级标题

- 第一项
- 第二项

1. 有序一
2. 有序二

| 列A | 列B |
| --- | --- |
| **粗体** | `code` |
";
        let blocks = parse_markdown(md);
        assert!(matches!(
            &blocks[0],
            MdBlock::Heading { level: 1, inlines }
                if inlines == &[MdInline::Text("一级标题".into())]
        ));
        assert!(matches!(
            &blocks[1],
            MdBlock::Heading { level: 2, inlines }
                if inlines == &[MdInline::Text("二级标题".into())]
        ));
        assert!(matches!(
            &blocks[2],
            MdBlock::List {
                ordered_start: None,
                items,
            } if items.len() == 2
        ));
        assert!(matches!(
            &blocks[3],
            MdBlock::List {
                ordered_start: Some(1),
                items,
            } if items.len() == 2
        ));
        match &blocks[4] {
            MdBlock::Table { headers, rows } => {
                assert_eq!(headers.len(), 2);
                assert_eq!(rows.len(), 1);
                assert_eq!(
                    rows[0][0],
                    vec![MdInline::Strong(vec![MdInline::Text("粗体".into())])]
                );
                assert_eq!(rows[0][1], vec![MdInline::Code("code".into())]);
            }
            other => panic!("expected Table, got {other:?}"),
        }
    }

    #[test]
    fn parses_display_math_dollar_and_bracket() {
        let md = "\
$$
\\int_0^1 x^2 \\, dx = \\frac{1}{3}
$$

\\[
E = mc^2
\\]
";
        let blocks = parse_markdown(md);
        assert_eq!(blocks.len(), 2);
        assert_eq!(
            blocks[0],
            MdBlock::MathBlock {
                tex: "\\int_0^1 x^2 \\, dx = \\frac{1}{3}".into()
            }
        );
        assert_eq!(
            blocks[1],
            MdBlock::MathBlock {
                tex: "E = mc^2".into()
            }
        );
    }

    #[test]
    fn parses_inline_math_dollar_and_paren() {
        let md = "已知 $a^2 + b^2 = c^2$ 以及 \\(\\alpha + \\beta = \\pi\\)。";
        let blocks = parse_markdown(md);
        assert_eq!(blocks.len(), 1);
        match &blocks[0] {
            MdBlock::Paragraph(inlines) => {
                assert!(inlines.contains(&MdInline::InlineMath("a^2 + b^2 = c^2".into())));
                assert!(inlines.contains(&MdInline::InlineMath("\\alpha + \\beta = \\pi".into())));
            }
            other => panic!("expected Paragraph, got {other:?}"),
        }
    }

    #[test]
    fn preserves_dollars_and_brackets_in_fenced_and_inline_code() {
        let md = "\
行内代码 `$HOME` 与 `\\[not_math\\]` 和 `\\(also_not\\)` 不应转换。

```bash
echo $HOME
echo \\[literal\\]
echo \\(literal\\)
```

~~~python
price = \"$100 and $200\"
~~~
";
        let pre = preprocess_math_delimiters(md);
        assert!(pre.contains("`$HOME`"));
        assert!(pre.contains("`\\[not_math\\]`"));
        assert!(pre.contains("`\\(also_not\\)`"));
        assert!(pre.contains("echo $HOME"));
        assert!(pre.contains("echo \\[literal\\]"));
        assert!(pre.contains("echo \\(literal\\)"));
        assert!(pre.contains("price = \"$100 and $200\""));

        let blocks = parse_markdown(md);
        assert_eq!(blocks.len(), 3);
        match &blocks[0] {
            MdBlock::Paragraph(inlines) => {
                assert!(inlines.contains(&MdInline::Code("$HOME".into())));
                assert!(inlines.contains(&MdInline::Code("\\[not_math\\]".into())));
                assert!(inlines.contains(&MdInline::Code("\\(also_not\\)".into())));
                assert!(!inlines.iter().any(|i| matches!(i, MdInline::InlineMath(_))));
            }
            other => panic!("expected Paragraph, got {other:?}"),
        }
        match &blocks[1] {
            MdBlock::CodeBlock { lang, code } => {
                assert_eq!(lang, "bash");
                assert!(code.contains("echo $HOME"));
                assert!(code.contains("echo \\[literal\\]"));
            }
            other => panic!("expected CodeBlock, got {other:?}"),
        }
        match &blocks[2] {
            MdBlock::CodeBlock { lang, code } => {
                assert_eq!(lang, "python");
                assert!(code.contains("$100 and $200"));
            }
            other => panic!("expected CodeBlock, got {other:?}"),
        }
    }
}
