pub mod code_block;
pub mod math_block;
pub mod math_engine;
pub mod parser;

use std::collections::hash_map::DefaultHasher;
use std::collections::{HashMap, VecDeque};
use std::hash::{Hash, Hasher};
use std::sync::Arc;

use egui::text::LayoutJob;
use egui::{
    pos2, vec2, Color32, CursorIcon, FontFamily, FontId, Frame, Margin, OpenUrl, RichText,
    Rounding, ScrollArea, Sense, Stroke, TextFormat, Ui,
};

use crate::ui::tokens::{colors, radii, spacing};

use self::code_block::CodeHighlighter;
use self::math_block::MathCache;
use self::parser::{parse_markdown, MdBlock, MdInline};

/// Markdown AST 热缓存容量上限（按 `(text_hash, byte_len)` 键控，避免每帧重复解析）。
const MAX_PARSED_DOCS: usize = 16;

/// Markdown 渲染缓存与抽屉显示状态（挂载于顶层 App，跨面板共享热缓存）。
#[derive(Default)]
pub struct MarkdownCache {
    pub code: CodeHighlighter,
    pub math: MathCache,
    pub raw_mode: bool,
    pub copied_raw_at: Option<f64>,
    ast_cache: HashMap<(u64, usize), Arc<Vec<MdBlock>>>,
    ast_order: VecDeque<(u64, usize)>,
}

impl MarkdownCache {
    /// 获取或解析 Markdown AST（O(1) `Arc` 克隆，避免每帧重复跑 `pulldown-cmark`）。
    fn get_or_parse(&mut self, text: &str) -> Arc<Vec<MdBlock>> {
        let mut hasher = DefaultHasher::new();
        text.hash(&mut hasher);
        let key = (hasher.finish(), text.len());

        if let Some(cached) = self.ast_cache.get(&key) {
            return Arc::clone(cached);
        }

        let parsed = Arc::new(parse_markdown(text));
        if self.ast_cache.len() >= MAX_PARSED_DOCS {
            if let Some(oldest) = self.ast_order.pop_front() {
                self.ast_cache.remove(&oldest);
            }
        }
        self.ast_order.push_back(key);
        self.ast_cache.insert(key, Arc::clone(&parsed));
        parsed
    }
}

/// 行内排版样式上下文，用于递归渲染粗体、斜体、删除线、标题等嵌套行内节点。
#[derive(Clone, Copy)]
struct InlineStyle {
    font_size: f32,
    color: Color32,
    strong: bool,
    italic: bool,
    strikethrough: bool,
}

impl InlineStyle {
    fn body() -> Self {
        Self {
            font_size: 13.5,
            color: colors::TEXT_SECONDARY,
            strong: false,
            italic: false,
            strikethrough: false,
        }
    }

    fn heading(level: u8) -> Self {
        let font_size = match level {
            1 => 18.0,
            2 => 16.0,
            3 => 14.5,
            _ => 13.5,
        };
        Self {
            font_size,
            color: colors::TEXT_PRIMARY,
            strong: true,
            italic: false,
            strikethrough: false,
        }
    }

    fn table_header() -> Self {
        Self {
            font_size: 12.5,
            color: colors::TEXT_PRIMARY,
            strong: true,
            italic: false,
            strikethrough: false,
        }
    }

    fn table_cell() -> Self {
        Self {
            font_size: 12.5,
            color: colors::TEXT_SECONDARY,
            strong: false,
            italic: false,
            strikethrough: false,
        }
    }

    fn effective_color(self) -> Color32 {
        if self.strong {
            colors::TEXT_PRIMARY
        } else {
            self.color
        }
    }

    fn to_text_format(self) -> TextFormat {
        let color = self.effective_color();
        TextFormat {
            font_id: FontId::new(self.font_size, FontFamily::Proportional),
            color,
            italics: self.italic,
            strikethrough: if self.strikethrough {
                Stroke::new(1.0, color)
            } else {
                Stroke::NONE
            },
            line_height: Some((self.font_size * 1.55).round()),
            ..Default::default()
        }
    }

    fn to_code_format(self) -> TextFormat {
        let code_size = (self.font_size - 1.0).max(11.0);
        TextFormat {
            font_id: FontId::new(code_size, FontFamily::Monospace),
            color: colors::TEXT_PRIMARY,
            background: colors::INLINE_CODE_BG,
            italics: self.italic,
            strikethrough: if self.strikethrough {
                Stroke::new(1.0, colors::TEXT_PRIMARY)
            } else {
                Stroke::NONE
            },
            line_height: Some((self.font_size * 1.55).round()),
            ..Default::default()
        }
    }
}

/// 将完整 Markdown 文本解析并渲染为 X Dark 风格富文本、语法高亮代码块与 Eq 数学公式。
pub fn render_markdown(ui: &mut Ui, text: &str, cache: &mut MarkdownCache) {
    let mut ignored_links = Vec::new();
    render_markdown_with_links(ui, text, cache, &mut ignored_links);
}

/// 渲染 Markdown 文本，并将用户点击的非外部链接（如 `file://`、绝对/相对本地路径）收集到 `clicked_links`。
pub fn render_markdown_with_links(
    ui: &mut Ui,
    text: &str,
    cache: &mut MarkdownCache,
    clicked_links: &mut Vec<String>,
) {
    let blocks = cache.get_or_parse(text);
    let mut table_counter = 0usize;
    render_blocks(
        ui,
        &blocks,
        cache,
        InlineStyle::body(),
        &mut table_counter,
        clicked_links,
    );
}

fn is_external_url(url: &str) -> bool {
    let lower = url.trim().to_ascii_lowercase();
    lower.starts_with("http://") || lower.starts_with("https://") || lower.starts_with("mailto:")
}

fn render_blocks(
    ui: &mut Ui,
    blocks: &[MdBlock],
    cache: &mut MarkdownCache,
    base_style: InlineStyle,
    table_counter: &mut usize,
    clicked_links: &mut Vec<String>,
) {
    for (idx, block) in blocks.iter().enumerate() {
        if idx > 0 {
            let gap = match block {
                MdBlock::Heading { level: 1 | 2, .. } => spacing::MD + 2.0,
                MdBlock::Heading { .. } => spacing::MD,
                MdBlock::CodeBlock { .. } | MdBlock::MathBlock { .. } | MdBlock::Table { .. } => {
                    spacing::MD
                }
                _ => spacing::SM + 2.0,
            };
            ui.add_space(gap);
        }

        render_block(ui, block, cache, base_style, table_counter, clicked_links);
    }
}

fn render_block(
    ui: &mut Ui,
    block: &MdBlock,
    cache: &mut MarkdownCache,
    base_style: InlineStyle,
    table_counter: &mut usize,
    clicked_links: &mut Vec<String>,
) {
    match block {
        MdBlock::Heading { level, inlines } => {
            let style = InlineStyle::heading(*level);
            render_inlines(ui, inlines, style, cache, clicked_links);
            if *level <= 2 {
                ui.add_space(spacing::XS + 1.0);
                paint_divider_line(ui, colors::with_alpha(colors::DIVIDER, 200));
            }
        }
        MdBlock::Paragraph(inlines) => {
            render_inlines(ui, inlines, base_style, cache, clicked_links);
        }
        MdBlock::CodeBlock { lang, code } => {
            code_block::render_code_block(ui, lang, code, &mut cache.code);
        }
        MdBlock::MathBlock { tex } => {
            math_block::render_math_block(ui, tex, &mut cache.math);
        }
        MdBlock::Quote(children) => {
            let quote_style = InlineStyle {
                color: colors::TEXT_MUTED,
                ..base_style
            };
            let resp = Frame::none()
                .inner_margin(Margin {
                    left: spacing::MD + 3.0,
                    right: spacing::XS,
                    top: spacing::XS,
                    bottom: spacing::XS,
                })
                .show(ui, |ui| {
                    ui.set_width(ui.available_width());
                    render_blocks(ui, children, cache, quote_style, table_counter, clicked_links);
                });

            let rect = resp.response.rect;
            if ui.is_rect_visible(rect) {
                let bar = egui::Rect::from_min_max(
                    pos2(rect.left() + 1.0, rect.top() + 2.0),
                    pos2(rect.left() + 4.0, rect.bottom() - 2.0),
                );
                if bar.height() > 2.0 {
                    ui.painter()
                        .rect_filled(bar, Rounding::same(1.5), colors::QUOTE_BAR);
                }
            }
        }
        MdBlock::List {
            ordered_start,
            items,
        } => {
            for (i, item_blocks) in items.iter().enumerate() {
                if i > 0 {
                    ui.add_space(spacing::XS + 2.0);
                }
                let marker = match ordered_start {
                    Some(start) => format!("{}.", start + i as u64),
                    None => "•".to_string(),
                };
                let marker_width = if ordered_start.is_some() { 22.0 } else { 14.0 };

                ui.horizontal_top(|ui| {
                    ui.spacing_mut().item_spacing.x = spacing::XS + 2.0;
                    ui.add_sized(
                        vec2(marker_width, 20.0),
                        egui::Label::new(
                            RichText::new(marker)
                                .size(base_style.font_size)
                                .color(colors::TEXT_MUTED),
                        ),
                    );
                    ui.vertical(|ui| {
                        ui.set_width(ui.available_width());
                        render_blocks(
                            ui,
                            item_blocks,
                            cache,
                            base_style,
                            table_counter,
                            clicked_links,
                        );
                    });
                });
            }
        }
        MdBlock::Table { headers, rows } => {
            let table_id = *table_counter;
            *table_counter += 1;

            Frame::none()
                .fill(colors::BG_CANVAS)
                .stroke(Stroke::new(1.0, colors::DIVIDER))
                .rounding(Rounding::same(radii::MD))
                .inner_margin(Margin::symmetric(spacing::MD, spacing::SM))
                .show(ui, |ui| {
                    ui.set_width(ui.available_width());
                    ScrollArea::horizontal()
                        .id_salt(("md_table_scroll", table_id))
                        .auto_shrink([false, true])
                        .show(ui, |ui| {
                            egui::Grid::new(("md_table_grid", table_id))
                                .striped(true)
                                .min_col_width(64.0)
                                .spacing(vec2(24.0, 10.0))
                                .show(ui, |ui| {
                                    if !headers.is_empty() {
                                        for cell in headers {
                                            Frame::none()
                                                .fill(colors::BG_ELEVATED)
                                                .rounding(Rounding::same(radii::SM))
                                                .inner_margin(Margin::symmetric(8.0, 4.0))
                                                .show(ui, |ui| {
                                                    render_table_cell_inlines(
                                                        ui,
                                                        cell,
                                                        InlineStyle::table_header(),
                                                        cache,
                                                        clicked_links,
                                                    );
                                                });
                                        }
                                        ui.end_row();
                                    }

                                    for row in rows {
                                        for cell in row {
                                            render_table_cell_inlines(
                                                ui,
                                                cell,
                                                InlineStyle::table_cell(),
                                                cache,
                                                clicked_links,
                                            );
                                        }
                                        ui.end_row();
                                    }
                                });
                        });
                });
        }
        MdBlock::ThematicBreak => {
            ui.add_space(spacing::XS);
            paint_divider_line(ui, colors::DIVIDER);
            ui.add_space(spacing::XS);
        }
    }
}

/// 表格单元格单行自然宽渲染：防止 `egui::Grid` 在 `ScrollArea::horizontal` 内将列宽压窄成竖排折行。
fn render_table_cell_inlines(
    ui: &mut Ui,
    inlines: &[MdInline],
    base_style: InlineStyle,
    cache: &mut MarkdownCache,
    clicked_links: &mut Vec<String>,
) {
    if inlines.is_empty() {
        return;
    }

    if !contains_interactive_or_math(inlines) {
        let mut job = LayoutJob::default();
        job.wrap.max_width = f32::INFINITY;
        append_inlines_to_job(&mut job, inlines, base_style);
        ui.add(egui::Label::new(job).extend().selectable(true));
        return;
    }

    let mut flat = Vec::new();
    flatten_inlines(inlines, base_style, &mut flat);

    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = 0.0;
        let mut pending_job = LayoutJob::default();
        pending_job.wrap.max_width = f32::INFINITY;
        let flush_job = |ui: &mut Ui, job: &mut LayoutJob| {
            if !job.is_empty() {
                let mut finished = std::mem::take(job);
                finished.wrap.max_width = f32::INFINITY;
                ui.add(egui::Label::new(finished).extend().selectable(true));
            }
        };

        for token in &flat {
            match token {
                FlatInline::Text(text, style) => {
                    pending_job.append(text, 0.0, style.to_text_format());
                }
                FlatInline::Code(code, style) => {
                    pending_job.append(&format!(" {code} "), 0.0, style.to_code_format());
                }
                FlatInline::SoftBreak(style) => {
                    pending_job.append(" ", 0.0, style.to_text_format());
                }
                FlatInline::HardBreak => {
                    pending_job.append(" ", 0.0, base_style.to_text_format());
                }
                FlatInline::InlineMath(tex) => {
                    flush_job(ui, &mut pending_job);
                    ui.add_space(2.0);
                    math_block::render_inline_math(ui, tex, &mut cache.math);
                    ui.add_space(2.0);
                }
                FlatInline::Link { text, url, style } => {
                    flush_job(ui, &mut pending_job);
                    let mut rt = RichText::new(*text)
                        .size(style.font_size)
                        .color(colors::NODE_ACTIVE_TOPIC)
                        .underline();
                    if style.strong {
                        rt = rt.strong();
                    }
                    let resp = ui
                        .add(egui::Label::new(rt).extend().sense(Sense::click()))
                        .on_hover_text(*url);
                    if resp.hovered() {
                        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
                    }
                    if resp.clicked() {
                        if is_external_url(url) {
                            ui.ctx().open_url(OpenUrl::new_tab((*url).to_string()));
                        } else {
                            clicked_links.push((*url).to_string());
                        }
                    }
                }
            }
        }
        flush_job(ui, &mut pending_job);
    });
}

/// 渲染一行或一段行内元素：
/// - 若不含 `InlineMath` 或 `Link`，整体编译为单个 `LayoutJob`，自动换行流畅且支持跨格式自由框选复制；
/// - 若包含 `InlineMath` 或 `Link`，按 `HardBreak` 分行后在 `horizontal_wrapped` 中混合排版。
fn render_inlines(
    ui: &mut Ui,
    inlines: &[MdInline],
    base_style: InlineStyle,
    cache: &mut MarkdownCache,
    clicked_links: &mut Vec<String>,
) {
    if inlines.is_empty() {
        return;
    }

    if !contains_interactive_or_math(inlines) {
        let mut job = LayoutJob::default();
        append_inlines_to_job(&mut job, inlines, base_style);
        ui.add(egui::Label::new(job).wrap().selectable(true));
        return;
    }

    // 含行内公式或链接时，先扁平化为线性 token，再按硬换行分行渲染，避免奇怪空隙。
    let mut flat = Vec::new();
    flatten_inlines(inlines, base_style, &mut flat);

    for (line_idx, line_tokens) in flat.split(|t| matches!(t, FlatInline::HardBreak)).enumerate() {
        if line_idx > 0 {
            ui.add_space(spacing::XS);
        }
        if line_tokens.is_empty() {
            continue;
        }

        ui.horizontal_wrapped(|ui| {
            ui.spacing_mut().item_spacing.x = 0.0;
            ui.spacing_mut().item_spacing.y = 4.0;

            let mut pending_job = LayoutJob::default();
            let flush_job = |ui: &mut Ui, job: &mut LayoutJob| {
                if !job.is_empty() {
                    let finished = std::mem::take(job);
                    ui.add(egui::Label::new(finished).wrap().selectable(true));
                }
            };

            for token in line_tokens {
                match token {
                    FlatInline::Text(text, style) => {
                        pending_job.append(text, 0.0, style.to_text_format());
                    }
                    FlatInline::Code(code, style) => {
                        pending_job.append(&format!(" {code} "), 0.0, style.to_code_format());
                    }
                    FlatInline::SoftBreak(style) => {
                        pending_job.append(" ", 0.0, style.to_text_format());
                    }
                    FlatInline::InlineMath(tex) => {
                        flush_job(ui, &mut pending_job);
                        ui.add_space(2.0);
                        math_block::render_inline_math(ui, tex, &mut cache.math);
                        ui.add_space(2.0);
                    }
                    FlatInline::Link { text, url, style } => {
                        flush_job(ui, &mut pending_job);
                        let mut rt = RichText::new(*text)
                            .size(style.font_size)
                            .color(colors::NODE_ACTIVE_TOPIC)
                            .underline();
                        if style.strong {
                            rt = rt.strong();
                        }
                        if style.italic {
                            rt = rt.italics();
                        }
                        if style.strikethrough {
                            rt = rt.strikethrough();
                        }
                        let resp = ui
                            .add(egui::Label::new(rt).sense(Sense::click()))
                            .on_hover_text(*url);
                        if resp.hovered() {
                            ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
                        }
                        if resp.clicked() {
                            if is_external_url(url) {
                                ui.ctx().open_url(OpenUrl::new_tab((*url).to_string()));
                            } else {
                                clicked_links.push((*url).to_string());
                            }
                        }
                    }
                    FlatInline::HardBreak => {}
                }
            }

            flush_job(ui, &mut pending_job);
        });
    }
}

fn contains_interactive_or_math(inlines: &[MdInline]) -> bool {
    inlines.iter().any(|item| match item {
        MdInline::InlineMath(_) | MdInline::Link { .. } => true,
        MdInline::Strong(children)
        | MdInline::Emphasis(children)
        | MdInline::Strikethrough(children) => contains_interactive_or_math(children),
        _ => false,
    })
}

fn append_inlines_to_job(job: &mut LayoutJob, inlines: &[MdInline], style: InlineStyle) {
    for inline in inlines {
        match inline {
            MdInline::Text(text) => {
                job.append(text, 0.0, style.to_text_format());
            }
            MdInline::Strong(children) => {
                let next = InlineStyle {
                    strong: true,
                    ..style
                };
                append_inlines_to_job(job, children, next);
            }
            MdInline::Emphasis(children) => {
                let next = InlineStyle {
                    italic: true,
                    ..style
                };
                append_inlines_to_job(job, children, next);
            }
            MdInline::Strikethrough(children) => {
                let next = InlineStyle {
                    strikethrough: true,
                    ..style
                };
                append_inlines_to_job(job, children, next);
            }
            MdInline::Code(code) => {
                job.append(&format!(" {code} "), 0.0, style.to_code_format());
            }
            MdInline::SoftBreak => {
                job.append(" ", 0.0, style.to_text_format());
            }
            MdInline::HardBreak => {
                job.append("\n", 0.0, style.to_text_format());
            }
            MdInline::InlineMath(tex) => {
                job.append(tex, 0.0, style.to_code_format());
            }
            MdInline::Link { text, .. } => {
                let mut fmt = style.to_text_format();
                fmt.color = colors::NODE_ACTIVE_TOPIC;
                fmt.underline = Stroke::new(1.0, colors::NODE_ACTIVE_TOPIC);
                job.append(text, 0.0, fmt);
            }
        }
    }
}

enum FlatInline<'a> {
    Text(&'a str, InlineStyle),
    Code(&'a str, InlineStyle),
    InlineMath(&'a str),
    Link {
        text: &'a str,
        url: &'a str,
        style: InlineStyle,
    },
    SoftBreak(InlineStyle),
    HardBreak,
}

fn flatten_inlines<'a>(
    inlines: &'a [MdInline],
    style: InlineStyle,
    out: &mut Vec<FlatInline<'a>>,
) {
    for inline in inlines {
        match inline {
            MdInline::Text(s) => out.push(FlatInline::Text(s.as_str(), style)),
            MdInline::Strong(children) => {
                flatten_inlines(
                    children,
                    InlineStyle {
                        strong: true,
                        ..style
                    },
                    out,
                );
            }
            MdInline::Emphasis(children) => {
                flatten_inlines(
                    children,
                    InlineStyle {
                        italic: true,
                        ..style
                    },
                    out,
                );
            }
            MdInline::Strikethrough(children) => {
                flatten_inlines(
                    children,
                    InlineStyle {
                        strikethrough: true,
                        ..style
                    },
                    out,
                );
            }
            MdInline::Code(code) => out.push(FlatInline::Code(code.as_str(), style)),
            MdInline::InlineMath(tex) => out.push(FlatInline::InlineMath(tex.as_str())),
            MdInline::Link { text, url } => out.push(FlatInline::Link {
                text: text.as_str(),
                url: url.as_str(),
                style,
            }),
            MdInline::SoftBreak => out.push(FlatInline::SoftBreak(style)),
            MdInline::HardBreak => out.push(FlatInline::HardBreak),
        }
    }
}

fn paint_divider_line(ui: &mut Ui, color: Color32) {
    let (_, rect) = ui.allocate_space(vec2(ui.available_width(), 1.0));
    if ui.is_rect_visible(rect) {
        ui.painter().line_segment(
            [rect.left_center(), rect.right_center()],
            Stroke::new(1.0, color),
        );
    }
}
