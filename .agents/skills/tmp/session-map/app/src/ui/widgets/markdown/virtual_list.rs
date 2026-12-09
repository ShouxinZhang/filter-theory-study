//! 块级虚拟化 Markdown 渲染：只排版/绘制视口内的块，帧耗时 O(可见块数)，拖拽面板时实时重排。
//!
//! 设计要点（详见 `layout_cache`）：
//! - 解析复用 `MarkdownCache` 的 AST 热缓存（`Arc<Vec<MdBlock>>`）；
//! - 按 `doc_key` 维护块高度表（前缀和），可见区间二分定位，上下用 `add_space` 占位；
//! - 视口顶部锚点 `(块, 块内比例)` 跨帧保存，布局键（宽度/字号）变化时**在 `ScrollArea` 构建前**
//!   预测新宽度并设置偏移，避免内容漂移；预测失误或上滚进入未测量块时用 `request_discard` 当帧纠正；
//! - 不走“拖拽冻结折行宽”路径：始终以真实宽度排版。

use std::hash::Hash;
use std::ops::Range;

use egui::{Frame, Id, ScrollArea, Ui};

use super::inline::InlineStyle;
use super::layout_cache::{BlockHeights, BlockKind, BlockSeed, LayoutKey, ViewState};
use super::parser::{MdBlock, MdInline};
use super::{block_gap, render_block, MarkdownCache};

/// 纠偏阈值（px）：小于该值的锚点偏差忽略，避免无谓的重绘。
const ANCHOR_EPS: f32 = 0.5;
/// 视口下方预渲染余量（以视口高度为单位）。
const OVERSCAN_BELOW: f32 = 1.0;
/// 每个顶层块为嵌套表格预留的 id 区间，保证表格横向滚动状态随块稳定。
const TABLE_IDS_PER_BLOCK: usize = 64;

/// 虚拟化渲染的外观选项。
#[derive(Clone, Copy, Default)]
pub struct VirtualMdOptions {
    /// 包裹正文的卡片外框（如文件预览的圆角卡片）；`None` 表示无外框。
    pub frame: Option<Frame>,
    /// 正文（及外框）之后的底部留白。
    pub bottom_padding: f32,
}

/// 单帧渲染统计，供 `PG_PERF` HUD 等度量使用。
#[derive(Debug, Clone, Default, PartialEq)]
pub struct VirtualRenderStats {
    pub total_blocks: usize,
    pub rendered: Range<usize>,
    pub content_height: f32,
    pub wrap_width: f32,
    /// 自带 `ScrollArea` 的持久 id（嵌入模式为 `None`），可用于程序化滚动。
    pub scroll_area_id: Option<Id>,
    /// 本帧是否触发了滚动锚点纠正（`request_discard` 或下一帧补偿）。
    pub anchor_corrected: bool,
}

impl VirtualRenderStats {
    /// HUD 附注文本：`blocks a..b (n/total) h=… w=…`。
    pub fn summary(&self) -> String {
        format!(
            "blocks {}..{} ({}/{}) h={:.0} w={:.0}",
            self.rendered.start,
            self.rendered.end,
            self.rendered.len(),
            self.total_blocks,
            self.content_height,
            self.wrap_width
        )
    }
}

/// 自带纵向 `ScrollArea` 的虚拟化 Markdown 渲染（无外框）。
///
/// `scroll_id` 同时作为 `ScrollArea::id_salt` 与锚点状态键；`doc_key` 标识文档（如路径哈希），
/// 内容变化时依据源文本签名自动重置高度表。返回本帧统计。
pub fn render_markdown_virtual(
    ui: &mut Ui,
    scroll_id: impl Hash,
    doc_key: u64,
    source: &str,
    cache: &mut MarkdownCache,
    clicked_links: &mut Vec<String>,
) -> VirtualRenderStats {
    let opts = VirtualMdOptions::default();
    render_markdown_virtual_with(ui, scroll_id, doc_key, source, cache, clicked_links, &opts)
}

/// 同 [`render_markdown_virtual`]，可指定外框与底部留白。
pub fn render_markdown_virtual_with(
    ui: &mut Ui,
    scroll_id: impl Hash,
    doc_key: u64,
    source: &str,
    cache: &mut MarkdownCache,
    clicked_links: &mut Vec<String>,
    opts: &VirtualMdOptions,
) -> VirtualRenderStats {
    let scroll_id = Id::new(scroll_id);
    let view_key = scroll_id.value();
    let (signature, blocks) = cache.get_or_parse_keyed(source);
    let outer_w = ui.available_width();
    let mut view = cache.virtual_store.view(view_key);
    if view.doc_key != doc_key || view.key.is_none() {
        view = ViewState { doc_key, width_delta: view.width_delta, ..ViewState::default() };
    }
    let predicted = LayoutKey::new(outer_w - view.width_delta, cache.font_scale);
    let mut doc = take_doc(cache, doc_key, signature, &blocks, predicted);
    let target = view.pending.take().or_else(|| predict_target(&mut doc, &view, predicted));

    let mut area = ScrollArea::vertical().id_salt(scroll_id).auto_shrink([false, false]);
    if let Some(t) = target {
        area = area.vertical_scroll_offset(t.max(0.0));
    }
    let mut stats = VirtualRenderStats::default();
    let output = area.show_viewport(ui, |ui, viewport| {
        ui.set_width(ui.available_width());
        let mut body = BodyCtx {
            doc: &mut doc,
            view: &mut view,
            blocks: &blocks,
            scroll_offset: Some(viewport.min.y),
            outer_w,
        };
        stats = show_framed(ui, opts.frame, |ui| render_body(ui, cache, clicked_links, &mut body));
        ui.add_space(opts.bottom_padding);
    });
    stats.scroll_area_id = Some(output.id);

    if view.pending.is_some() {
        stats.anchor_corrected = true;
        request_correction(ui.ctx());
    }
    cache.virtual_store.put_doc(doc_key, doc);
    cache.virtual_store.put_view(view_key, view);
    stats
}

/// 嵌入调用方已有滚动容器的虚拟化正文（按 `clip_rect` 推断可见区间，不做滚动锚定）。
///
/// 适合 `detail_drawer` 这类一个 `ScrollArea` 内混排多张卡片的场景；`view_salt` 区分同一文档的多处嵌入。
pub fn render_markdown_virtual_body(
    ui: &mut Ui,
    view_salt: impl Hash,
    doc_key: u64,
    source: &str,
    cache: &mut MarkdownCache,
    clicked_links: &mut Vec<String>,
) -> VirtualRenderStats {
    let view_key = Id::new(view_salt).value();
    let (signature, blocks) = cache.get_or_parse_keyed(source);
    let outer_w = ui.available_width();
    let key = LayoutKey::new(outer_w, cache.font_scale);
    let mut doc = take_doc(cache, doc_key, signature, &blocks, key);
    let mut view = cache.virtual_store.view(view_key);
    view.doc_key = doc_key;
    let mut body = BodyCtx {
        doc: &mut doc,
        view: &mut view,
        blocks: &blocks,
        scroll_offset: None,
        outer_w,
    };
    let stats = render_body(ui, cache, clicked_links, &mut body);
    cache.virtual_store.put_doc(doc_key, doc);
    cache.virtual_store.put_view(view_key, view);
    stats
}

struct BodyCtx<'a> {
    doc: &'a mut BlockHeights,
    view: &'a mut ViewState,
    blocks: &'a [MdBlock],
    /// 所属 `ScrollArea` 的纵向偏移；`None` 表示嵌入模式（不锚定）。
    scroll_offset: Option<f32>,
    outer_w: f32,
}

fn show_framed<R>(ui: &mut Ui, frame: Option<Frame>, add: impl FnOnce(&mut Ui) -> R) -> R {
    match frame {
        Some(frame) => {
            frame
                .show(ui, |ui| {
                    ui.set_width(ui.available_width());
                    add(ui)
                })
                .inner
        }
        None => add(ui),
    }
}

fn request_correction(ctx: &egui::Context) {
    ctx.request_discard("markdown virtual scroll anchor");
    if !ctx.will_discard() {
        ctx.request_repaint();
    }
}

/// 取出（或按源签名重建）文档高度表。
fn take_doc(
    cache: &mut MarkdownCache,
    doc_key: u64,
    signature: (u64, usize),
    blocks: &[MdBlock],
    key: LayoutKey,
) -> BlockHeights {
    match cache.virtual_store.take_doc(doc_key) {
        Some(doc) if doc.signature() == signature && doc.len() == blocks.len() => doc,
        _ => BlockHeights::new(signature, build_seeds(blocks, key), key),
    }
}

/// 布局键将变化时，按上一帧锚点预测新的滚动偏移（在 `ScrollArea` 构建前调用）。
fn predict_target(doc: &mut BlockHeights, view: &ViewState, predicted: LayoutKey) -> Option<f32> {
    let anchor = view.anchor?;
    if view.key == Some(predicted) {
        return None;
    }
    doc.ensure_key(predicted);
    Some(view.pre + doc.offset_of(anchor))
}

fn render_body(
    ui: &mut Ui,
    cache: &mut MarkdownCache,
    clicked_links: &mut Vec<String>,
    body: &mut BodyCtx<'_>,
) -> VirtualRenderStats {
    ui.set_width(ui.available_width());
    let wrap_w = ui.available_width();
    let key = LayoutKey::new(wrap_w, cache.font_scale);
    body.view.width_delta = body.outer_w - wrap_w;
    let body_top = ui.cursor().top();
    let clip = ui.clip_rect();
    let local_top = clip.top() - body_top;
    let view_h = clip.height().max(1.0);

    let key_changed = body.view.key.is_some_and(|k| k != key);
    let mismatch_target = mismatch_target(body, key);
    body.doc.ensure_key(key);
    let anchor = body.doc.anchor_at(local_top);
    let range = body.doc.visible_range(local_top, local_top + view_h * (1.0 + OVERSCAN_BELOW));
    let anchor_exact = anchor.is_some_and(|a| body.doc.is_exact(a.idx));
    let anchor_h_before = anchor.map_or(0.0, |a| body.doc.height(a.idx));

    ui.add_space(body.doc.prefix(range.start));
    let base_style = InlineStyle::body(cache.font_scale);
    for idx in range.clone() {
        let y0 = ui.cursor().top();
        if idx > 0 {
            ui.add_space(block_gap(&body.blocks[idx]));
        }
        let mut table_counter = idx * TABLE_IDS_PER_BLOCK;
        let block = &body.blocks[idx];
        render_block(ui, block, cache, base_style, wrap_w, &mut table_counter, clicked_links);
        body.doc.record(idx, ui.cursor().top() - y0);
    }
    let total = body.doc.total();
    let used = ui.cursor().top() - body_top;
    ui.add_space((total - used).max(0.0));

    let grow = anchor.map_or(0.0, |a| body.doc.height(a.idx) - anchor_h_before);
    let scroll_up_fix = (!key_changed && !anchor_exact && grow.abs() > ANCHOR_EPS)
        .then(|| body.scroll_offset.map(|off| off + grow))
        .flatten();
    finish_view(body, key, anchor, local_top, mismatch_target.or(scroll_up_fix));
    VirtualRenderStats {
        total_blocks: body.blocks.len(),
        rendered: range,
        content_height: total,
        wrap_width: wrap_w,
        anchor_corrected: body.view.pending.is_some(),
        scroll_area_id: None,
    }
}

/// 预测宽度与实际正文宽度不一致时，按上一帧锚点求纠正后的偏移。
fn mismatch_target(body: &mut BodyCtx<'_>, key: LayoutKey) -> Option<f32> {
    let off = body.scroll_offset?;
    let anchor = body.view.anchor?;
    if body.view.key == Some(key) {
        return None;
    }
    body.doc.ensure_key(key);
    let want = body.view.pre + body.doc.offset_of(anchor);
    ((want - off).abs() > ANCHOR_EPS).then_some(want)
}

fn finish_view(
    body: &mut BodyCtx<'_>,
    key: LayoutKey,
    anchor: Option<super::layout_cache::Anchor>,
    local_top: f32,
    pending: Option<f32>,
) {
    let view = &mut *body.view;
    view.key = Some(key);
    let Some(off) = body.scroll_offset else { return };
    if let Some(target) = pending {
        // 保留上一帧意图锚点，由下一 pass 的目标偏移重新求得。
        view.pending = Some(target);
        return;
    }
    view.anchor = anchor;
    view.pre = off - local_top;
}

/// 由 AST 生成块描述（类别、块前间距、启发式高度）。
pub(super) fn build_seeds(blocks: &[MdBlock], key: LayoutKey) -> Vec<BlockSeed> {
    let wrap_w = key.width_px.max(1) as f32;
    let scale = key.scale_pct.max(1) as f32 / 100.0;
    blocks
        .iter()
        .enumerate()
        .map(|(i, block)| BlockSeed {
            kind: block_kind(block),
            gap: if i > 0 { block_gap(block) } else { 0.0 },
            content_estimate: estimate_block(block, wrap_w, scale),
        })
        .collect()
}

fn block_kind(block: &MdBlock) -> BlockKind {
    match block {
        MdBlock::Heading { .. } | MdBlock::Paragraph(_) | MdBlock::Quote(_) | MdBlock::List { .. } => {
            BlockKind::Text
        }
        MdBlock::CodeBlock { .. }
        | MdBlock::MathBlock { .. }
        | MdBlock::Table { .. }
        | MdBlock::ThematicBreak => BlockKind::Fixed,
    }
}

/// 未测量块的启发式高度（px），只求量级正确，进入视口后即被精确值替换。
fn estimate_block(block: &MdBlock, wrap_w: f32, scale: f32) -> f32 {
    let body_font = 13.5 * scale;
    match block {
        MdBlock::Heading { level, inlines } => {
            let font = match level {
                1 => 18.0,
                2 => 16.0,
                3 => 14.5,
                _ => 13.5,
            } * scale;
            let rule = if *level <= 2 { 6.0 } else { 0.0 };
            text_height(inlines_em(inlines), font, wrap_w) + rule
        }
        MdBlock::Paragraph(inlines) => text_height(inlines_em(inlines), body_font, wrap_w),
        MdBlock::CodeBlock { code, .. } => {
            let lines = code.lines().count().max(1) as f32;
            36.0 * scale + lines * body_font * 1.45 + 16.0
        }
        MdBlock::MathBlock { .. } => 48.0 * scale + 16.0,
        MdBlock::Quote(children) => nested_height(children, wrap_w - 20.0, scale) + 8.0,
        MdBlock::List { items, .. } => items
            .iter()
            .map(|item| nested_height(item, wrap_w - 28.0 * scale, scale) + 6.0)
            .sum(),
        MdBlock::Table { rows, .. } => (rows.len() as f32 + 1.0) * 30.0 * scale + 20.0,
        MdBlock::ThematicBreak => 9.0,
    }
}

fn nested_height(children: &[MdBlock], wrap_w: f32, scale: f32) -> f32 {
    let w = wrap_w.max(48.0);
    children
        .iter()
        .enumerate()
        .map(|(i, b)| estimate_block(b, w, scale) + if i > 0 { block_gap(b) } else { 0.0 })
        .sum()
}

fn text_height(em: f32, font: f32, wrap_w: f32) -> f32 {
    let lines = (em * font / wrap_w.max(1.0)).ceil().max(1.0);
    lines * font * 1.5
}

/// 行内节点的估算宽度（以字号 em 为单位：ASCII ≈ 0.55em，CJK 等宽字符 ≈ 1em）。
fn inlines_em(inlines: &[MdInline]) -> f32 {
    inlines
        .iter()
        .map(|inline| match inline {
            MdInline::Text(s) | MdInline::Code(s) | MdInline::InlineMath(s) => str_em(s),
            MdInline::Link { text, .. } => str_em(text),
            MdInline::Strong(c) | MdInline::Emphasis(c) | MdInline::Strikethrough(c) => {
                inlines_em(c)
            }
            MdInline::SoftBreak => 0.3,
            MdInline::HardBreak => 0.0,
        })
        .sum()
}

fn str_em(s: &str) -> f32 {
    s.chars().map(|c| if c.is_ascii() { 0.55 } else { 1.0 }).sum()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ui::widgets::markdown::parser::parse_markdown;

    #[test]
    fn seeds_classify_kinds_and_gaps() {
        let blocks = parse_markdown("# T\n\npara text\n\n```rs\nfn a() {}\n```\n\n$$x^2$$\n");
        let seeds = build_seeds(&blocks, LayoutKey::new(400.0, 1.0));
        assert_eq!(seeds.len(), blocks.len());
        assert_eq!(seeds[0].gap, 0.0);
        assert_eq!(seeds[0].kind, BlockKind::Text);
        assert!(seeds.iter().any(|s| s.kind == BlockKind::Fixed));
        assert!(seeds.iter().all(|s| s.content_estimate > 0.0));
    }

    fn run_frame(ctx: &egui::Context, cache: &mut MarkdownCache, src: &str, w: f32) -> VirtualRenderStats {
        let input = egui::RawInput {
            screen_rect: Some(egui::Rect::from_min_size(egui::Pos2::ZERO, egui::vec2(w, 600.0))),
            ..Default::default()
        };
        let mut stats = VirtualRenderStats::default();
        let _ = ctx.run(input, |ctx| {
            egui::CentralPanel::default().show(ctx, |ui| {
                let mut links = Vec::new();
                stats = render_markdown_virtual(ui, "t_scroll", 7, src, cache, &mut links);
            });
        });
        stats
    }

    #[test]
    fn renders_only_visible_blocks_and_keeps_anchor_on_resize() {
        let src: String = (0..2000)
            .map(|i| format!("Paragraph {i} lorem ipsum dolor sit amet consectetur adipiscing elit.\n\n"))
            .collect();
        let ctx = egui::Context::default();
        let mut cache = MarkdownCache::default();
        for _ in 0..3 {
            run_frame(&ctx, &mut cache, &src, 800.0);
        }
        let stats = run_frame(&ctx, &mut cache, &src, 800.0);
        assert_eq!(stats.total_blocks, 2000);
        assert!(stats.rendered.len() < 100, "rendered {:?}", stats.rendered);
        assert!(stats.content_height > 10_000.0);

        let area_id = stats.scroll_area_id.expect("scroll id");
        let mut state = egui::scroll_area::State::load(&ctx, area_id).expect("scroll state");
        state.offset.y = 20_000.0;
        state.store(&ctx, area_id);
        run_frame(&ctx, &mut cache, &src, 800.0);
        let before = run_frame(&ctx, &mut cache, &src, 800.0).rendered.start;
        let after = run_frame(&ctx, &mut cache, &src, 300.0).rendered.start;
        assert!(before > 100, "scrolled start {before}");
        assert!(before.abs_diff(after) <= 1, "anchor drift {before} -> {after}");
        let mut w = 300.0;
        while w < 900.0 {
            w += 7.0;
            let s = run_frame(&ctx, &mut cache, &src, w);
            assert!(s.rendered.start.abs_diff(before) <= 1, "drift at w={w}: {:?}", s.rendered);
        }
    }

    #[test]
    fn long_paragraph_estimate_grows_when_narrow() {
        let text = "字".repeat(400);
        let blocks = parse_markdown(&text);
        let wide = build_seeds(&blocks, LayoutKey::new(800.0, 1.0))[0].content_estimate;
        let narrow = build_seeds(&blocks, LayoutKey::new(200.0, 1.0))[0].content_estimate;
        assert!(narrow > wide * 3.0);
    }
}
