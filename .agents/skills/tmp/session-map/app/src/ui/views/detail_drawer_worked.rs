use egui::{
    pos2, CursorIcon, FontId, Frame, Id, Margin, RichText, Rounding, Sense, Stroke, Ui,
};

use crate::model::{TurnDetail, WorkStep, WorkStepKind};
use crate::ui::i18n::{
    fmt_work_verb, fmt_worked_header, fmt_worked_summary, strings, Locale,
};
use crate::ui::icons::{icon_view, Icon};
use crate::ui::tokens::{colors, radii, spacing};
use crate::ui::views::AppAction;

fn load_bool_state(ui: &Ui, id: Id) -> bool {
    ui.ctx().data(|d| d.get_temp::<bool>(id).unwrap_or(false))
}

fn store_bool_state(ui: &Ui, id: Id, val: bool) {
    ui.ctx().data_mut(|d| d.insert_temp(id, val));
}

/// 在 Agent Reply 卡片正文上方渲染 AGY 风格「Worked for Xm ▾」过程折叠栏（默认折叠）。
pub(crate) fn render_worked_section(
    ui: &mut Ui,
    turn_detail: &TurnDetail,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    if turn_detail.work_steps.is_empty() {
        return;
    }

    let toggle_id = Id::new(("worked_section_open", turn_detail.turn_index));
    let mut is_open = load_bool_state(ui, toggle_id);

    if render_worked_header_row(ui, turn_detail, is_open, locale) {
        is_open = !is_open;
        store_bool_state(ui, toggle_id, is_open);
    }

    if is_open {
        ui.add_space(spacing::XS);
        render_worked_body(ui, turn_detail, locale, actions);
    }

    ui.add_space(spacing::SM);
}

fn render_worked_header_row(
    ui: &mut Ui,
    turn_detail: &TurnDetail,
    is_open: bool,
    locale: Locale,
) -> bool {
    let label = fmt_worked_header(
        locale,
        turn_detail.duration_secs,
        turn_detail.work_steps.len(),
    );
    let chevron = if is_open {
        Icon::ChevronDown
    } else {
        Icon::ChevronRight
    };

    let row = ui
        .horizontal(|ui| {
            ui.spacing_mut().item_spacing.x = spacing::XS;
            let text_resp = ui.add(
                egui::Label::new(RichText::new(&label).size(12.0).color(colors::TEXT_MUTED))
                    .sense(Sense::click()),
            );
            let icon_resp = icon_view(ui, chevron, 11.0, colors::TEXT_MUTED)
                .interact(Sense::click());
            text_resp.union(icon_resp)
        })
        .inner;

    if row.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }
    row.clicked()
}

fn render_worked_body(
    ui: &mut Ui,
    turn_detail: &TurnDetail,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let summary = fmt_worked_summary(locale, &turn_detail.work_steps);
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
                            .size(12.0)
                            .color(colors::TEXT_SECONDARY),
                    )
                    .wrap(),
                );
                ui.add_space(spacing::XS + 2.0);
            }

            for (idx, step) in turn_detail.work_steps.iter().enumerate() {
                render_work_step_row(ui, turn_detail.turn_index, idx, step, locale, actions);
                ui.add_space(3.0);
            }
        });

    let rect = body.response.rect;
    if ui.is_rect_visible(rect) && rect.height() > 4.0 {
        let x = rect.left() + 3.0;
        ui.painter().line_segment(
            [pos2(x, rect.top() + 2.0), pos2(x, rect.bottom() - 2.0)],
            Stroke::new(1.5, colors::INDENT_GUIDE),
        );
    }
}

fn render_work_step_row(
    ui: &mut Ui,
    turn_index: usize,
    step_idx: usize,
    step: &WorkStep,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    let cmd_id = Id::new(("worked_cmd_open", turn_index, step_idx));
    let mut cmd_open = load_bool_state(ui, cmd_id);
    let verb = fmt_work_verb(locale, step.kind, &step.verb);

    ui.horizontal_wrapped(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::XS + 1.0;
        ui.label(RichText::new(verb).size(11.5).color(colors::TEXT_MUTED));

        if let Some(url) = &step.link_url {
            if render_file_badge(ui, &step.target, url, s.detail_worked_open_file_tip) {
                actions.push(AppAction::OpenLocalLink {
                    url: url.clone(),
                    base_dir: None,
                });
            }
        } else if step.kind == WorkStepKind::Command && step.detail.is_some() {
            if render_command_toggle(ui, &step.target, cmd_open, s.detail_worked_toggle_cmd_tip) {
                cmd_open = !cmd_open;
                store_bool_state(ui, cmd_id, cmd_open);
            }
        } else {
            ui.label(
                RichText::new(&step.target)
                    .size(11.5)
                    .color(colors::TEXT_SECONDARY),
            );
        }

        render_step_meta(ui, step);
    });

    if cmd_open {
        if let Some(detail) = &step.detail {
            ui.add_space(2.0);
            render_command_detail_box(ui, detail);
        }
    }
}

fn render_step_meta(ui: &mut Ui, step: &WorkStep) {
    if let Some(hint) = &step.line_hint {
        ui.label(
            RichText::new(hint)
                .font(FontId::monospace(11.0))
                .color(colors::TEXT_MUTED),
        );
    }
    if let Some((added, removed)) = step.diff_stats {
        if added > 0 {
            ui.label(
                RichText::new(format!("+{added}"))
                    .font(FontId::monospace(11.0))
                    .color(colors::LIVE_GREEN),
            );
        }
        if removed > 0 {
            ui.label(
                RichText::new(format!("-{removed}"))
                    .font(FontId::monospace(11.0))
                    .color(colors::DANGER),
            );
        }
    }
}

fn render_file_badge(ui: &mut Ui, filename: &str, url: &str, tip: &str) -> bool {
    let resp = Frame::none()
        .fill(colors::BG_ELEVATED)
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(Rounding::same(radii::SM))
        .inner_margin(Margin::symmetric(5.0, 1.0))
        .show(ui, |ui| {
            ui.label(
                RichText::new(filename)
                    .font(FontId::monospace(11.0))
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

fn render_command_toggle(ui: &mut Ui, summary: &str, is_open: bool, tip: &str) -> bool {
    let chevron = if is_open {
        Icon::ChevronDown
    } else {
        Icon::ChevronRight
    };
    let resp = Frame::none()
        .fill(colors::BG_PILL)
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(Rounding::same(radii::SM))
        .inner_margin(Margin::symmetric(5.0, 1.0))
        .show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = 3.0;
                ui.label(
                    RichText::new(summary)
                        .size(11.5)
                        .color(colors::TEXT_SECONDARY),
                );
                icon_view(ui, chevron, 10.0, colors::TEXT_MUTED);
            });
        })
        .response
        .interact(Sense::click());

    if resp.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }
    resp.on_hover_text(tip).clicked()
}

fn render_command_detail_box(ui: &mut Ui, cmd_line: &str) {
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
                        .font(FontId::monospace(11.0))
                        .color(colors::TEXT_SECONDARY),
                )
                .wrap()
                .selectable(true),
            );
        });
}
