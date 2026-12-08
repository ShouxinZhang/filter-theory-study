pub mod code_block;
pub mod math_block;
pub mod math_engine;
pub mod parser;

mod inline;
mod preprocess;
mod table;

use std::collections::hash_map::DefaultHasher;
use std::collections::{HashMap, VecDeque};
use std::hash::{Hash, Hasher};
use std::sync::Arc;

use egui::{pos2, vec2, Color32, Frame, Margin, RichText, Rounding, Stroke, Ui};

use crate::ui::tokens::{colors, spacing};

use self::code_block::CodeHighlighter;
use self::inline::{render_inlines, InlineStyle};
use self::math_block::MathCache;
use self::parser::{parse_markdown, MdBlock};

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
            ui.add_space(block_gap(block));
        }
        render_block(ui, block, cache, base_style, table_counter, clicked_links);
    }
}

fn block_gap(block: &MdBlock) -> f32 {
    match block {
        MdBlock::Heading { level: 1 | 2, .. } => spacing::MD + 2.0,
        MdBlock::Heading { .. } => spacing::MD,
        MdBlock::CodeBlock { .. } | MdBlock::MathBlock { .. } | MdBlock::Table { .. } => {
            spacing::MD
        }
        _ => spacing::SM + 2.0,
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
            render_quote_block(ui, children, cache, base_style, table_counter, clicked_links);
        }
        MdBlock::List {
            ordered_start,
            items,
        } => {
            render_list_block(
                ui,
                *ordered_start,
                items,
                cache,
                base_style,
                table_counter,
                clicked_links,
            );
        }
        MdBlock::Table { headers, rows } => {
            let table_id = *table_counter;
            *table_counter += 1;
            table::render_table(ui, headers, rows, table_id, cache, clicked_links);
        }
        MdBlock::ThematicBreak => {
            ui.add_space(spacing::XS);
            paint_divider_line(ui, colors::DIVIDER);
            ui.add_space(spacing::XS);
        }
    }
}

fn render_quote_block(
    ui: &mut Ui,
    children: &[MdBlock],
    cache: &mut MarkdownCache,
    base_style: InlineStyle,
    table_counter: &mut usize,
    clicked_links: &mut Vec<String>,
) {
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

    paint_quote_bar(ui, resp.response.rect);
}

fn paint_quote_bar(ui: &Ui, rect: egui::Rect) {
    if !ui.is_rect_visible(rect) {
        return;
    }
    let bar = egui::Rect::from_min_max(
        pos2(rect.left() + 1.0, rect.top() + 2.0),
        pos2(rect.left() + 4.0, rect.bottom() - 2.0),
    );
    if bar.height() > 2.0 {
        ui.painter()
            .rect_filled(bar, Rounding::same(1.5), colors::QUOTE_BAR);
    }
}

fn render_list_block(
    ui: &mut Ui,
    ordered_start: Option<u64>,
    items: &[Vec<MdBlock>],
    cache: &mut MarkdownCache,
    base_style: InlineStyle,
    table_counter: &mut usize,
    clicked_links: &mut Vec<String>,
) {
    let marker_width = if ordered_start.is_some() { 22.0 } else { 14.0 };
    for (i, item_blocks) in items.iter().enumerate() {
        if i > 0 {
            ui.add_space(spacing::XS + 2.0);
        }
        let marker = match ordered_start {
            Some(start) => format!("{}.", start + i as u64),
            None => "•".to_string(),
        };
        render_list_item(
            ui,
            &marker,
            marker_width,
            item_blocks,
            cache,
            base_style,
            table_counter,
            clicked_links,
        );
    }
}

#[allow(clippy::too_many_arguments)]
fn render_list_item(
    ui: &mut Ui,
    marker: &str,
    marker_width: f32,
    item_blocks: &[MdBlock],
    cache: &mut MarkdownCache,
    base_style: InlineStyle,
    table_counter: &mut usize,
    clicked_links: &mut Vec<String>,
) {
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
            render_blocks(ui, item_blocks, cache, base_style, table_counter, clicked_links);
        });
    });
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
