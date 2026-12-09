use egui::{
    pos2, CursorIcon, FontId, Frame, Id, Margin, RichText, Rounding, Sense, Stroke, Ui,
};

use crate::model::{TimingSource, WorkStep, WorkStepKind};
use crate::ui::i18n::{
    fmt_work_verb, fmt_worked_header, fmt_worked_summary, strings, Locale,
};
use crate::ui::icons::{icon_view, Icon};
use crate::ui::tokens::{colors, radii, spacing};
use crate::ui::views::AppAction;
use crate::ui::widgets::markdown::{render_markdown_virtual_body, text_doc_key};
use crate::ui::widgets::MarkdownCache;

fn load_bool_state(ui: &Ui, id: Id) -> bool {
    ui.ctx().data(|d| d.get_temp::<bool>(id).unwrap_or(false))
}

fn store_bool_state(ui: &Ui, id: Id, val: bool) {
    ui.ctx().data_mut(|d| d.insert_temp(id, val));
}

/// 在 Agent Reply 正文上方渲染 AGY 风格「Worked for Xs ▾」分段过程折叠栏（默认折叠）。
#[allow(clippy::too_many_arguments)]
pub(crate) fn render_worked_section(
    ui: &mut Ui,
    turn_index: usize,
    seg_idx: usize,
    steps: &[WorkStep],
    duration_secs: Option<u64>,
    timing_source: TimingSource,
    md_cache: &mut MarkdownCache,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    if steps.is_empty() {
        return;
    }

    let toggle_id = Id::new(("worked_section_open", turn_index, seg_idx));
    let mut is_open = load_bool_state(ui, toggle_id);

    let header = WorkedHeader { duration_secs, timing_source, step_count: steps.len() };
    if render_worked_header_row(ui, toggle_id, &header, is_open, md_cache.font_scale, locale) {
        is_open = !is_open;
        store_bool_state(ui, toggle_id, is_open);
    }

    if is_open {
        ui.add_space(spacing::XS);
        render_worked_body(ui, turn_index, seg_idx, steps, md_cache, locale, actions);
    }

    ui.add_space(spacing::SM);
}

/// Worked 折叠栏标题所需的时长、计时来源与步骤数。
struct WorkedHeader {
    duration_secs: Option<u64>,
    timing_source: TimingSource,
    step_count: usize,
}

fn render_worked_header_row(
    ui: &mut Ui,
    toggle_id: Id,
    header: &WorkedHeader,
    is_open: bool,
    scale: f32,
    locale: Locale,
) -> bool {
    let label = fmt_worked_header(locale, header.duration_secs, header.step_count);
    let chevron = if is_open {
        Icon::ChevronDown
    } else {
        Icon::ChevronRight
    };
    let hover_id = toggle_id.with("hover");
    let was_hovered = load_bool_state(ui, hover_id);
    let fg = if was_hovered {
        colors::TEXT_SECONDARY
    } else {
        colors::TEXT_MUTED
    };

    let row = ui
        .horizontal(|ui| {
            ui.spacing_mut().item_spacing.x = spacing::XS;
            let text_resp = ui.add(
                egui::Label::new(RichText::new(&label).size(12.0 * scale).color(fg))
                    .sense(Sense::click()),
            );
            let icon_resp = icon_view(ui, chevron, 11.0, fg).interact(Sense::click());
            text_resp.union(icon_resp)
        })
        .inner;

    let row = if header.duration_secs.is_some() {
        let s = strings(locale);
        row.on_hover_text(match header.timing_source {
            TimingSource::AgyDb => s.detail_worked_timing_db_tip,
            TimingSource::PublicLog => s.detail_worked_timing_log_tip,
        })
    } else {
        row
    };
    store_bool_state(ui, hover_id, row.hovered());
    if row.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }
    row.clicked()
}

fn render_worked_body(
    ui: &mut Ui,
    turn_index: usize,
    seg_idx: usize,
    steps: &[WorkStep],
    md_cache: &mut MarkdownCache,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let summary = fmt_worked_summary(locale, steps);
    let body = Frame::none()
        .inner_margin(Margin {
            left: spacing::MD,
            right: 0.0,
            top: 2.0,
            bottom: 4.0,
        })
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            if !summary.is_empty() {
                ui.add(
                    egui::Label::new(
                        RichText::new(&summary)
                            .size(12.0 * md_cache.font_scale)
                            .color(colors::TEXT_SECONDARY),
                    )
                    .wrap(),
                );
                ui.add_space(spacing::XS + 2.0);
            }

            for (idx, step) in steps.iter().enumerate() {
                render_work_step_row(
                    ui, turn_index, seg_idx, idx, step, md_cache, locale, actions,
                );
                ui.add_space(3.0);
            }
        });

    paint_indent_guide(ui, body.response.rect);
}

fn paint_indent_guide(ui: &Ui, rect: egui::Rect) {
    if ui.is_rect_visible(rect) && rect.height() > 4.0 {
        let x = rect.left() + 3.0;
        ui.painter().line_segment(
            [pos2(x, rect.top() + 2.0), pos2(x, rect.bottom() - 2.0)],
            Stroke::new(1.5, colors::INDENT_GUIDE),
        );
    }
}

#[allow(clippy::too_many_arguments)]
fn render_work_step_row(
    ui: &mut Ui,
    turn_index: usize,
    seg_idx: usize,
    step_idx: usize,
    step: &WorkStep,
    md_cache: &mut MarkdownCache,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    let step_id = Id::new(("worked_step_open", turn_index, seg_idx, step_idx));
    let mut step_open = load_bool_state(ui, step_id);
    let verb = fmt_work_verb(locale, step.kind, &step.verb);
    let is_expandable = matches!(
        step.kind,
        WorkStepKind::Command | WorkStepKind::SubagentMessage
    ) && step.detail.is_some();

    let scale = md_cache.font_scale;
    if is_expandable {
        let tip = if step.kind == WorkStepKind::Command {
            Some(s.detail_worked_toggle_cmd_tip)
        } else {
            None
        };
        if render_plain_toggle_row(ui, step_id, verb, &step.target, step_open, scale, tip) {
            step_open = !step_open;
            store_bool_state(ui, step_id, step_open);
        }
        if step_open {
            if let Some(detail) = &step.detail {
                ui.add_space(3.0);
                if step.kind == WorkStepKind::SubagentMessage {
                    render_subagent_markdown_box(ui, detail, md_cache, actions);
                } else {
                    render_command_detail_box(ui, detail, scale);
                }
            }
        }
        return;
    }

    ui.horizontal_wrapped(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::XS + 1.0;
        ui.label(RichText::new(verb).size(11.5 * scale).color(colors::TEXT_MUTED));

        if let Some(url) = &step.link_url {
            if render_file_badge(ui, &step.target, url, scale, s.detail_worked_open_file_tip) {
                actions.push(AppAction::OpenLocalLink {
                    url: url.clone(),
                    base_dir: None,
                });
            }
        } else {
            ui.label(
                RichText::new(&step.target)
                    .size(11.5 * scale)
                    .color(colors::TEXT_SECONDARY),
            );
        }

        render_step_meta(ui, step, scale);
    });
}

/// AGY 极简无框纯文字折叠行（悬停仅文字微亮 + 手型光标 + 末尾极淡 `>` / `▾`）。
fn render_plain_toggle_row(
    ui: &mut Ui,
    step_id: Id,
    verb: &str,
    target: &str,
    is_open: bool,
    scale: f32,
    tip: Option<&str>,
) -> bool {
    let hover_id = step_id.with("hover");
    let was_hovered = load_bool_state(ui, hover_id);
    let target_color = if was_hovered {
        colors::TEXT_PRIMARY
    } else {
        colors::TEXT_SECONDARY
    };
    let chevron = if is_open {
        Icon::ChevronDown
    } else {
        Icon::ChevronRight
    };

    let row = ui
        .horizontal_wrapped(|ui| {
            ui.spacing_mut().item_spacing.x = spacing::XS + 1.0;
            let verb_resp = ui.add(
                egui::Label::new(
                    RichText::new(verb)
                        .size(11.5 * scale)
                        .color(colors::TEXT_MUTED),
                )
                .sense(Sense::click()),
            );
            let target_resp = ui.add(
                egui::Label::new(
                    RichText::new(target)
                        .size(11.5 * scale)
                        .color(target_color),
                )
                .sense(Sense::click()),
            );
            let icon_resp =
                icon_view(ui, chevron, 10.0, colors::TEXT_MUTED).interact(Sense::click());
            verb_resp.union(target_resp).union(icon_resp)
        })
        .inner;

    store_bool_state(ui, hover_id, row.hovered());
    if row.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }
    let row = if let Some(t) = tip {
        row.on_hover_text(t)
    } else {
        row
    };
    row.clicked()
}

fn render_step_meta(ui: &mut Ui, step: &WorkStep, scale: f32) {
    if let Some(hint) = &step.line_hint {
        ui.label(
            RichText::new(hint)
                .font(FontId::monospace(11.0 * scale))
                .color(colors::TEXT_MUTED),
        );
    }
    if let Some((added, removed)) = step.diff_stats {
        if added > 0 {
            ui.label(
                RichText::new(format!("+{added}"))
                    .font(FontId::monospace(11.0 * scale))
                    .color(colors::LIVE_GREEN),
            );
        }
        if removed > 0 {
            ui.label(
                RichText::new(format!("-{removed}"))
                    .font(FontId::monospace(11.0 * scale))
                    .color(colors::DANGER),
            );
        }
    }
}

fn render_file_badge(ui: &mut Ui, filename: &str, url: &str, scale: f32, tip: &str) -> bool {
    let resp = Frame::none()
        .fill(colors::BG_ELEVATED)
        .stroke(Stroke::new(1.0, colors::with_alpha(colors::DIVIDER, 140)))
        .rounding(Rounding::same(radii::SM))
        .inner_margin(Margin::symmetric(5.0, 1.0))
        .show(ui, |ui| {
            ui.label(
                RichText::new(filename)
                    .font(FontId::monospace(11.0 * scale))
                    .color(colors::TEXT_PRIMARY),
            );
        })
        .response
        .interact(Sense::click());

    if resp.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }
    let hover_text = format!("{tip}\n{}", url.trim_start_matches("file://"));
    resp.on_hover_text(hover_text).clicked()
}

fn render_subagent_markdown_box(
    ui: &mut Ui,
    body_md: &str,
    md_cache: &mut MarkdownCache,
    actions: &mut Vec<AppAction>,
) {
    let mut clicked_links = Vec::new();
    let frame = Frame::none()
        .inner_margin(Margin {
            left: spacing::MD,
            right: spacing::XS,
            top: 4.0,
            bottom: 4.0,
        })
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            let doc_key = text_doc_key(body_md);
            let salt = ("detail_subagent", ui.id(), doc_key);
            render_markdown_virtual_body(ui, salt, doc_key, body_md, md_cache, &mut clicked_links);
        });
    paint_indent_guide(ui, frame.response.rect);
    for url in clicked_links {
        actions.push(AppAction::OpenLocalLink {
            url,
            base_dir: None,
        });
    }
}

fn render_command_detail_box(ui: &mut Ui, cmd_line: &str, scale: f32) {
    Frame::none()
        .fill(colors::BG_CANVAS)
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(Rounding::same(radii::SM))
        .inner_margin(Margin::symmetric(spacing::SM, spacing::XS + 1.0))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.add(
                egui::Label::new(
                    RichText::new(cmd_line)
                        .font(FontId::monospace(11.0 * scale))
                        .color(colors::TEXT_SECONDARY),
                )
                .wrap()
                .selectable(true),
            );
        });
}
