//! Markdown 行内样式与行内元素渲染（段落行内混排、表格单元格单行自然宽渲染与链接点击分发）。

use egui::text::LayoutJob;
use egui::{Color32, CursorIcon, FontFamily, FontId, OpenUrl, RichText, Sense, Stroke, TextFormat, Ui};

use crate::ui::tokens::{colors, spacing};

use super::math_block;
use super::parser::MdInline;
use super::MarkdownCache;

/// 行内排版样式上下文，用于递归渲染粗体、斜体、删除线、标题等嵌套行内节点。
#[derive(Clone, Copy)]
pub(super) struct InlineStyle {
    pub(super) font_size: f32,
    pub(super) color: Color32,
    pub(super) strong: bool,
    pub(super) italic: bool,
    pub(super) strikethrough: bool,
}

impl InlineStyle {
    fn sanitize_scale(scale: f32) -> f32 {
        if scale.is_finite() {
            scale.clamp(0.5, 3.0)
        } else {
            1.0
        }
    }

    pub(super) fn body(scale: f32) -> Self {
        Self {
            font_size: 13.5 * Self::sanitize_scale(scale),
            color: colors::TEXT_SECONDARY,
            strong: false,
            italic: false,
            strikethrough: false,
        }
    }

    pub(super) fn heading(level: u8, scale: f32) -> Self {
        let base_size = match level {
            1 => 18.0,
            2 => 16.0,
            3 => 14.5,
            _ => 13.5,
        };
        Self {
            font_size: base_size * Self::sanitize_scale(scale),
            color: colors::TEXT_PRIMARY,
            strong: true,
            italic: false,
            strikethrough: false,
        }
    }

    pub(super) fn table_header(scale: f32) -> Self {
        Self {
            font_size: 12.5 * Self::sanitize_scale(scale),
            color: colors::TEXT_PRIMARY,
            strong: true,
            italic: false,
            strikethrough: false,
        }
    }

    pub(super) fn table_cell(scale: f32) -> Self {
        Self {
            font_size: 12.5 * Self::sanitize_scale(scale),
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
        let code_size = (self.font_size - 1.0).max(9.0);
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
            // 行内代码不设 line_height：底色只包住字形，并与正文底部基线对齐
            line_height: None,
            ..Default::default()
        }
    }
}

/// 表格单元格单行自然宽渲染：防止 `egui::Grid` 在 `ScrollArea::horizontal` 内将列宽压窄成竖排折行。
pub(super) fn render_table_cell_inlines(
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

        for token in &flat {
            render_table_cell_token(ui, token, base_style, &mut pending_job, cache, clicked_links);
        }
        flush_layout_job(ui, &mut pending_job, true);
    });
}

/// 渲染一行或一段行内元素：
/// - 若不含 `InlineMath` 或 `Link`，整体编译为单个 `LayoutJob` 并按 `wrap_width` 缓存 `Galley`，拖拽面板时可保持 ~100% 命中率；
/// - 若包含 `InlineMath` 或 `Link`，按 `HardBreak` 分行后在 `horizontal_wrapped` 中混合排版。
pub(super) fn render_inlines(
    ui: &mut Ui,
    inlines: &[MdInline],
    base_style: InlineStyle,
    wrap_width: f32,
    cache: &mut MarkdownCache,
    clicked_links: &mut Vec<String>,
) {
    if inlines.is_empty() {
        return;
    }

    if !contains_interactive_or_math(inlines) {
        let mut job = LayoutJob::default();
        job.wrap.max_width = wrap_width.max(1.0);
        append_inlines_to_job(&mut job, inlines, base_style);
        let galley = ui.ctx().fonts(|f| f.layout_job(job));
        ui.add(egui::Label::new(galley).selectable(true));
        return;
    }

    // 含行内公式或链接时，先扁平化为线性 token，再按硬换行分行渲染，避免奇怪空隙。
    let mut flat = Vec::new();
    flatten_inlines(inlines, base_style, &mut flat);

    for (line_idx, line_tokens) in flat.split(|t| matches!(t, FlatInline::HardBreak)).enumerate() {
        if line_idx > 0 {
            ui.add_space(spacing::XS);
        }
        if !line_tokens.is_empty() {
            render_wrapped_inline_line(ui, line_tokens, wrap_width, cache, clicked_links);
        }
    }
}

fn render_wrapped_inline_line(
    ui: &mut Ui,
    line_tokens: &[FlatInline<'_>],
    wrap_width: f32,
    cache: &mut MarkdownCache,
    clicked_links: &mut Vec<String>,
) {
    let freeze_width = cache.is_panel_resizing;
    ui.scope(|ui| {
        if freeze_width {
            ui.set_width(wrap_width.max(1.0));
        }
        ui.horizontal_wrapped(|ui| {
            ui.spacing_mut().item_spacing.x = 0.0;
            ui.spacing_mut().item_spacing.y = 4.0;

            let mut pending_job = LayoutJob::default();
            for token in line_tokens {
                render_wrapped_token(ui, token, &mut pending_job, cache, clicked_links);
            }
            flush_layout_job(ui, &mut pending_job, false);
        });
    });
}

fn render_table_cell_token(
    ui: &mut Ui,
    token: &FlatInline<'_>,
    base_style: InlineStyle,
    pending_job: &mut LayoutJob,
    cache: &mut MarkdownCache,
    clicked_links: &mut Vec<String>,
) {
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
            flush_layout_job(ui, pending_job, true);
            ui.add_space(2.0);
            math_block::render_inline_math(ui, tex, cache.font_scale, &mut cache.math);
            ui.add_space(2.0);
        }
        FlatInline::Link { text, url, style } => {
            flush_layout_job(ui, pending_job, true);
            render_clickable_link(ui, text, url, *style, true, clicked_links);
        }
    }
}

fn render_wrapped_token(
    ui: &mut Ui,
    token: &FlatInline<'_>,
    pending_job: &mut LayoutJob,
    cache: &mut MarkdownCache,
    clicked_links: &mut Vec<String>,
) {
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
            flush_layout_job(ui, pending_job, false);
            ui.add_space(2.0);
            math_block::render_inline_math(ui, tex, cache.font_scale, &mut cache.math);
            ui.add_space(2.0);
        }
        FlatInline::Link { text, url, style } => {
            flush_layout_job(ui, pending_job, false);
            render_clickable_link(ui, text, url, *style, false, clicked_links);
        }
        FlatInline::HardBreak => {}
    }
}

fn flush_layout_job(ui: &mut Ui, job: &mut LayoutJob, extend_single_line: bool) {
    if job.is_empty() {
        return;
    }
    let mut finished = std::mem::take(job);
    if extend_single_line {
        finished.wrap.max_width = f32::INFINITY;
        ui.add(egui::Label::new(finished).extend().selectable(true));
    } else {
        ui.add(egui::Label::new(finished).wrap().selectable(true));
    }
}

fn render_clickable_link(
    ui: &mut Ui,
    text: &str,
    url: &str,
    style: InlineStyle,
    extend_single_line: bool,
    clicked_links: &mut Vec<String>,
) {
    let mut rt = RichText::new(text)
        .size(style.font_size)
        .color(colors::NODE_ACTIVE_TOPIC)
        .underline();
    if style.strong {
        rt = rt.strong();
    }
    if !extend_single_line && style.italic {
        rt = rt.italics();
    }
    if !extend_single_line && style.strikethrough {
        rt = rt.strikethrough();
    }

    let label = if extend_single_line {
        egui::Label::new(rt).extend().sense(Sense::click())
    } else {
        egui::Label::new(rt).sense(Sense::click())
    };
    let resp = ui.add(label).on_hover_text(url);
    if resp.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }
    if resp.clicked() {
        dispatch_link_click(ui, url, clicked_links);
    }
}

fn dispatch_link_click(ui: &Ui, url: &str, clicked_links: &mut Vec<String>) {
    if is_external_url(url) {
        ui.ctx().open_url(OpenUrl::new_tab(url.to_string()));
    } else {
        clicked_links.push(url.to_string());
    }
}

fn is_external_url(url: &str) -> bool {
    let lower = url.trim().to_ascii_lowercase();
    lower.starts_with("http://") || lower.starts_with("https://") || lower.starts_with("mailto:")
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
