use std::path::Path;

use egui::text::LayoutJob;
use egui::{
    pos2, vec2, Color32, FontId, Frame, Margin, Rect, RichText, Rounding, ScrollArea, Stroke,
    TextFormat, Ui,
};

use crate::ui::tokens::{colors, radii, spacing};
use crate::ui::widgets::MarkdownCache;

struct CodeRowStyle<'a> {
    ext: &'a str,
    raw_mode: bool,
    digits: usize,
    row_height: f32,
    gutter_width: f32,
    font_id: FontId,
}

/// 渲染带左侧定宽行号列、目标行底色高亮、语法高亮/原文双模式与横纵双向滚动的代码区。
#[allow(clippy::too_many_arguments)]
pub(super) fn render_code_lines_view(
    ui: &mut Ui,
    path: &Path,
    ext: &str,
    content: &str,
    line_range: Option<(usize, usize)>,
    raw_mode: bool,
    md_cache: &mut MarkdownCache,
    scroll_to_line_pending: &mut bool,
) {
    let lines: Vec<&str> = if content.is_empty() {
        vec![""]
    } else {
        content.lines().collect()
    };
    let scale = md_cache.font_scale;
    let row_height = (19.0 * scale).round();
    let total_lines = lines.len();
    let digits = total_lines.max(1).to_string().len().max(3);
    let style = CodeRowStyle {
        ext,
        raw_mode,
        digits,
        row_height,
        gutter_width: (digits as f32) * 7.8 * scale + 16.0,
        font_id: FontId::monospace(12.2 * scale),
    };

    Frame::none()
        .fill(colors::BG_CANVAS)
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(Rounding::same(radii::MD))
        .inner_margin(Margin::symmetric(0.0, spacing::SM))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.set_min_height(ui.available_height());

            let mut scroll = ScrollArea::both()
                .id_salt(("file_viewer_code_scroll", path, raw_mode))
                .auto_shrink([false, false]);

            if *scroll_to_line_pending {
                if let Some((start, _)) = line_range {
                    let row_step = row_height + ui.spacing().item_spacing.y;
                    let target_y = ((start.saturating_sub(1) as f32) * row_step - 120.0).max(0.0);
                    scroll = scroll.vertical_scroll_offset(target_y);
                }
                *scroll_to_line_pending = false;
            }

            scroll.show_rows(ui, row_height, total_lines, |ui, row_range| {
                ui.spacing_mut().item_spacing.y = 0.0;
                for idx in row_range {
                    let line_no = idx + 1;
                    let line_text = lines.get(idx).copied().unwrap_or("");
                    let highlighted = line_range.is_some_and(|(s, e)| line_no >= s && line_no <= e);
                    render_code_row(ui, line_no, line_text, highlighted, &style, md_cache);
                }
            });
        });
}

fn render_code_row(
    ui: &mut Ui,
    line_no: usize,
    line_text: &str,
    is_highlighted: bool,
    style: &CodeRowStyle<'_>,
    md_cache: &mut MarkdownCache,
) {
    let row_bg = if is_highlighted {
        colors::NODE_ACTIVE_TOPIC_BG
    } else {
        Color32::TRANSPARENT
    };
    let num_color = if is_highlighted {
        colors::NODE_ACTIVE_TOPIC
    } else {
        colors::TEXT_MUTED
    };

    let row_resp = Frame::none()
        .fill(row_bg)
        .inner_margin(Margin::symmetric(spacing::SM, 0.0))
        .show(ui, |ui| {
            ui.set_min_height(style.row_height);
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = spacing::SM;

                let num_str = format!("{line_no:>width$}", width = style.digits);
                ui.add_sized(
                    vec2(style.gutter_width, style.row_height),
                    egui::Label::new(
                        RichText::new(num_str)
                            .font(style.font_id.clone())
                            .color(num_color),
                    ),
                );

                let (_, sep_rect) = ui.allocate_space(vec2(1.0, style.row_height));
                if ui.is_rect_visible(sep_rect) {
                    ui.painter().line_segment(
                        [sep_rect.center_top(), sep_rect.center_bottom()],
                        Stroke::new(1.0, colors::with_alpha(colors::DIVIDER, 180)),
                    );
                }

                let job = build_code_line_job(line_text, style, md_cache);
                ui.add(egui::Label::new(job).selectable(true));
            });
        })
        .response;

    if is_highlighted && ui.is_rect_visible(row_resp.rect) {
        let bar = Rect::from_min_max(
            pos2(row_resp.rect.left(), row_resp.rect.top()),
            pos2(row_resp.rect.left() + 2.5, row_resp.rect.bottom()),
        );
        ui.painter()
            .rect_filled(bar, Rounding::ZERO, colors::NODE_ACTIVE_TOPIC);
    }
}

fn build_code_line_job(
    line_text: &str,
    style: &CodeRowStyle<'_>,
    md_cache: &mut MarkdownCache,
) -> LayoutJob {
    let mut job = LayoutJob::default();
    job.wrap.max_width = f32::INFINITY;
    if style.raw_mode || style.ext.is_empty() {
        job.append(
            line_text,
            0.0,
            TextFormat::simple(style.font_id.clone(), colors::TEXT_PRIMARY),
        );
        return job;
    }

    let spans = md_cache.code.highlight_spans(style.ext, line_text);
    if spans.is_empty() {
        job.append(
            "",
            0.0,
            TextFormat::simple(style.font_id.clone(), colors::TEXT_PRIMARY),
        );
        return job;
    }

    for (segment, color) in spans {
        job.append(&segment, 0.0, TextFormat::simple(style.font_id.clone(), color));
    }
    job
}
