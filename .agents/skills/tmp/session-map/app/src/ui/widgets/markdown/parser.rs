use pulldown_cmark::{CodeBlockKind, Event, HeadingLevel, Options, Parser, Tag, TagEnd};

pub use super::preprocess::preprocess_math_delimiters;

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

struct ParserState {
    block_stack: Vec<BlockFrame>,
    inline_stack: Vec<InlineFrame>,
}

impl ParserState {
    fn new() -> Self {
        Self {
            block_stack: vec![BlockFrame::Root(Vec::new())],
            inline_stack: Vec::new(),
        }
    }

    fn into_blocks(self) -> Vec<MdBlock> {
        match self.block_stack.into_iter().next() {
            Some(BlockFrame::Root(blocks)) => blocks,
            _ => Vec::new(),
        }
    }

    fn handle_event(&mut self, event: Event<'_>) {
        match event {
            Event::Start(tag) => self.handle_start_tag(tag),
            Event::End(tag_end) => self.handle_end_tag(tag_end),
            Event::Text(text) => self.handle_text(text.into_string()),
            Event::Code(code) => self.push_inline(MdInline::Code(code.into_string())),
            Event::InlineMath(tex) => {
                self.push_inline(MdInline::InlineMath(tex.trim().to_string()));
            }
            Event::DisplayMath(tex) => self.handle_display_math(tex.trim().to_string()),
            Event::SoftBreak => self.handle_soft_break(),
            Event::HardBreak => self.push_inline(MdInline::HardBreak),
            Event::Rule => {
                flush_list_item_pending(&mut self.block_stack);
                push_block(&mut self.block_stack, MdBlock::ThematicBreak);
            }
            Event::TaskListMarker(checked) => {
                let marker = if checked { "[x] " } else { "[ ] " };
                self.push_inline(MdInline::Text(marker.to_string()));
            }
            Event::Html(html) | Event::InlineHtml(html) => self.handle_text(html.into_string()),
            Event::FootnoteReference(name) => {
                self.push_inline(MdInline::Text(format!("[^{name}]")));
            }
        }
    }

    fn handle_start_tag(&mut self, tag: Tag<'_>) {
        match tag {
            Tag::Heading { level, .. } => {
                self.block_stack.push(BlockFrame::Heading {
                    level: heading_level_to_u8(level),
                    inlines: Vec::new(),
                });
            }
            Tag::Paragraph => {
                flush_list_item_pending(&mut self.block_stack);
                self.block_stack.push(BlockFrame::Paragraph(Vec::new()));
            }
            Tag::CodeBlock(kind) => self.start_code_block(kind),
            Tag::BlockQuote(_) => {
                flush_list_item_pending(&mut self.block_stack);
                self.block_stack.push(BlockFrame::Quote(Vec::new()));
            }
            Tag::List(ordered_start) => {
                flush_list_item_pending(&mut self.block_stack);
                self.block_stack.push(BlockFrame::List {
                    ordered_start,
                    items: Vec::new(),
                });
            }
            Tag::Item => {
                self.block_stack.push(BlockFrame::ListItem {
                    blocks: Vec::new(),
                    pending_inlines: Vec::new(),
                });
            }
            Tag::Table(_) => self.start_table(),
            Tag::TableHead => self.reset_table_row(true),
            Tag::TableRow => self.reset_table_row(false),
            Tag::TableCell => self.block_stack.push(BlockFrame::TableCell(Vec::new())),
            Tag::Strong => self.inline_stack.push(InlineFrame::Strong(Vec::new())),
            Tag::Emphasis => self.inline_stack.push(InlineFrame::Emphasis(Vec::new())),
            Tag::Strikethrough => {
                self.inline_stack.push(InlineFrame::Strikethrough(Vec::new()));
            }
            Tag::Link { dest_url, .. } => {
                self.inline_stack.push(InlineFrame::Link {
                    url: dest_url.into_string(),
                    text: String::new(),
                });
            }
            _ => {}
        }
    }

    fn start_code_block(&mut self, kind: CodeBlockKind<'_>) {
        flush_list_item_pending(&mut self.block_stack);
        let lang = match kind {
            CodeBlockKind::Fenced(info) => info.split_whitespace().next().unwrap_or("").to_string(),
            CodeBlockKind::Indented => String::new(),
        };
        self.block_stack.push(BlockFrame::CodeBlock {
            lang,
            code: String::new(),
        });
    }

    fn start_table(&mut self) {
        flush_list_item_pending(&mut self.block_stack);
        self.block_stack.push(BlockFrame::Table {
            headers: Vec::new(),
            rows: Vec::new(),
            in_head: false,
            current_row: Vec::new(),
        });
    }

    fn reset_table_row(&mut self, is_head: bool) {
        if let Some(BlockFrame::Table {
            in_head,
            current_row,
            ..
        }) = self.block_stack.last_mut()
        {
            *in_head = is_head;
            current_row.clear();
        }
    }

    fn handle_end_tag(&mut self, tag_end: TagEnd) {
        match tag_end {
            TagEnd::Heading(_)
            | TagEnd::Paragraph
            | TagEnd::CodeBlock
            | TagEnd::BlockQuote(_)
            | TagEnd::List(_)
            | TagEnd::Item => self.handle_end_block_tag(tag_end),
            TagEnd::TableHead | TagEnd::TableRow | TagEnd::TableCell | TagEnd::Table => {
                self.handle_end_table_tag(tag_end);
            }
            TagEnd::Strong | TagEnd::Emphasis | TagEnd::Strikethrough | TagEnd::Link => {
                self.handle_end_inline_tag(tag_end);
            }
            _ => {}
        }
    }

    fn handle_end_block_tag(&mut self, tag_end: TagEnd) {
        match tag_end {
            TagEnd::Heading(_) => {
                if let Some(BlockFrame::Heading { level, inlines }) = self.block_stack.pop() {
                    let resolved = raw_inlines_to_plain(inlines);
                    push_block(&mut self.block_stack, MdBlock::Heading {
                        level,
                        inlines: resolved,
                    });
                }
            }
            TagEnd::Paragraph => {
                if let Some(BlockFrame::Paragraph(inlines)) = self.block_stack.pop() {
                    for block in split_raw_inlines_to_blocks(inlines) {
                        push_block(&mut self.block_stack, block);
                    }
                }
            }
            TagEnd::CodeBlock => self.finish_code_block(),
            TagEnd::BlockQuote(_) => {
                if let Some(BlockFrame::Quote(blocks)) = self.block_stack.pop() {
                    push_block(&mut self.block_stack, MdBlock::Quote(blocks));
                }
            }
            TagEnd::List(_) => {
                if let Some(BlockFrame::List {
                    ordered_start,
                    items,
                }) = self.block_stack.pop()
                {
                    push_block(&mut self.block_stack, MdBlock::List {
                        ordered_start,
                        items,
                    });
                }
            }
            TagEnd::Item => self.finish_list_item(),
            _ => {}
        }
    }

    fn finish_code_block(&mut self) {
        let Some(BlockFrame::CodeBlock { lang, mut code }) = self.block_stack.pop() else {
            return;
        };
        if code.ends_with('\n') {
            code.pop();
            if code.ends_with('\r') {
                code.pop();
            }
        }
        push_block(&mut self.block_stack, MdBlock::CodeBlock { lang, code });
    }

    fn finish_list_item(&mut self) {
        let Some(BlockFrame::ListItem {
            mut blocks,
            pending_inlines,
        }) = self.block_stack.pop()
        else {
            return;
        };
        blocks.extend(split_raw_inlines_to_blocks(pending_inlines));
        if let Some(BlockFrame::List { items, .. }) = self.block_stack.last_mut() {
            items.push(blocks);
        }
    }

    fn handle_end_table_tag(&mut self, tag_end: TagEnd) {
        match tag_end {
            TagEnd::TableHead => {
                if let Some(BlockFrame::Table {
                    headers,
                    in_head,
                    current_row,
                    ..
                }) = self.block_stack.last_mut()
                {
                    *headers = std::mem::take(current_row);
                    *in_head = false;
                }
            }
            TagEnd::TableRow => {
                if let Some(BlockFrame::Table {
                    rows, current_row, ..
                }) = self.block_stack.last_mut()
                {
                    rows.push(std::mem::take(current_row));
                }
            }
            TagEnd::TableCell => self.finish_table_cell(),
            TagEnd::Table => {
                if let Some(BlockFrame::Table { headers, rows, .. }) = self.block_stack.pop() {
                    push_block(&mut self.block_stack, MdBlock::Table { headers, rows });
                }
            }
            _ => {}
        }
    }

    fn finish_table_cell(&mut self) {
        let Some(BlockFrame::TableCell(inlines)) = self.block_stack.pop() else {
            return;
        };
        let cell = raw_inlines_to_plain(inlines);
        if let Some(BlockFrame::Table { current_row, .. }) = self.block_stack.last_mut() {
            current_row.push(cell);
        }
    }

    fn handle_end_inline_tag(&mut self, tag_end: TagEnd) {
        match tag_end {
            TagEnd::Strong => {
                if let Some(InlineFrame::Strong(children)) = self.inline_stack.pop() {
                    self.push_inline(MdInline::Strong(children));
                }
            }
            TagEnd::Emphasis => {
                if let Some(InlineFrame::Emphasis(children)) = self.inline_stack.pop() {
                    self.push_inline(MdInline::Emphasis(children));
                }
            }
            TagEnd::Strikethrough => {
                if let Some(InlineFrame::Strikethrough(children)) = self.inline_stack.pop() {
                    self.push_inline(MdInline::Strikethrough(children));
                }
            }
            TagEnd::Link => {
                if let Some(InlineFrame::Link { url, text }) = self.inline_stack.pop() {
                    let display_text = if text.is_empty() { url.clone() } else { text };
                    self.push_inline(MdInline::Link {
                        text: display_text,
                        url,
                    });
                }
            }
            _ => {}
        }
    }

    fn handle_text(&mut self, text: String) {
        if let Some(BlockFrame::CodeBlock { code, .. }) = self.block_stack.last_mut() {
            code.push_str(&text);
        } else {
            self.push_inline(MdInline::Text(text));
        }
    }

    fn handle_soft_break(&mut self) {
        if let Some(BlockFrame::CodeBlock { code, .. }) = self.block_stack.last_mut() {
            code.push('\n');
        } else {
            self.push_inline(MdInline::SoftBreak);
        }
    }

    fn handle_display_math(&mut self, cleaned: String) {
        if !self.inline_stack.is_empty() {
            self.push_inline(MdInline::InlineMath(cleaned));
            return;
        }
        match self.block_stack.last() {
            Some(BlockFrame::Paragraph(_)) | Some(BlockFrame::ListItem { .. }) => {
                push_raw_inline(&mut self.block_stack, RawInline::DisplayMath(cleaned));
            }
            Some(BlockFrame::Root(_)) | Some(BlockFrame::Quote(_)) => {
                push_block(&mut self.block_stack, MdBlock::MathBlock { tex: cleaned });
            }
            _ => self.push_inline(MdInline::InlineMath(cleaned)),
        }
    }

    fn push_inline(&mut self, inline: MdInline) {
        push_inline(&mut self.block_stack, &mut self.inline_stack, inline);
    }
}

/// 解析 Markdown 文本为结构化 `Vec<MdBlock>` AST。
pub fn parse_markdown(input: &str) -> Vec<MdBlock> {
    let preprocessed = preprocess_math_delimiters(input);
    let options = Options::ENABLE_TABLES
        | Options::ENABLE_STRIKETHROUGH
        | Options::ENABLE_TASKLISTS
        | Options::ENABLE_MATH;

    let mut state = ParserState::new();
    for event in Parser::new_ext(&preprocessed, options) {
        state.handle_event(event);
    }
    state.into_blocks()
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
