use std::collections::HashSet;

use egui::{
    pos2, Align, Frame, Key, Layout, Margin, Rect, RichText, Rounding, ScrollArea, Stroke, Ui, Vec2,
};

use crate::model::GraphDoc;
use crate::ui::atoms::{ghost_pill_button, icon_button, inline_text_input};
use crate::ui::i18n::{strings, Locale};
use crate::ui::icons::Icon;
use crate::ui::tokens::{colors, radii};
use crate::ui::views::AppAction;

use super::helpers::{node_short_label, truncate_chars};
use super::{OutlineState, INDENT_STEP};

/// 在目标父节点下方内联渲染“新建子主题”输入卡片。
pub(super) fn render_inline_create_box(
    ui: &mut Ui,
    parent_id: &str,
    depth: usize,
    state: &mut OutlineState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let indent = (depth as f32 * INDENT_STEP).min(96.0);
    let mut outcome = (false, false);

    ui.horizontal(|ui| {
        ui.add_space(indent);
        let frame_resp = Frame::none()
            .fill(colors::BG_ELEVATED)
            .stroke(Stroke::new(
                1.0,
                colors::with_alpha(colors::NODE_ACTIVE_TOPIC, 150),
            ))
            .rounding(Rounding::same(radii::MD))
            .inner_margin(Margin::symmetric(8.0, 7.0))
            .show(ui, |ui| {
                outcome = render_create_box_inner(ui, state, locale);
            });

        paint_frame_top_highlight(ui, frame_resp.response.rect, radii::MD);
    });

    let (submit, cancel) = outcome;
    if submit {
        let title = state.new_topic_title.trim().to_string();
        if !title.is_empty() {
            actions.push(AppAction::CreateChildTopic {
                parent_id: parent_id.to_string(),
                title,
            });
            state.creating_under = None;
            state.new_topic_title.clear();
        }
    } else if cancel {
        state.creating_under = None;
        state.new_topic_title.clear();
    }
}

fn render_create_box_inner(
    ui: &mut Ui,
    state: &mut OutlineState,
    locale: Locale,
) -> (bool, bool) {
    let s = strings(locale);
    let box_w = (ui.available_width() - 8.0).max(120.0);
    ui.set_width(box_w);

    let mut submit = false;
    let mut cancel = false;

    ui.vertical(|ui| {
        ui.spacing_mut().item_spacing.y = 6.0;
        let _resp = inline_text_input(
            ui,
            &mut state.new_topic_title,
            s.outline_new_topic_hint,
            box_w,
        );
        if ui.input(|i| i.key_pressed(Key::Enter)) {
            submit = true;
        } else if ui.input(|i| i.key_pressed(Key::Escape)) {
            cancel = true;
        }

        let (btn_submit, btn_cancel) =
            render_create_box_buttons(ui, !state.new_topic_title.trim().is_empty(), locale);
        submit |= btn_submit;
        cancel |= btn_cancel;
    });

    (submit, cancel)
}

fn render_create_box_buttons(ui: &mut Ui, can_submit: bool, locale: Locale) -> (bool, bool) {
    let s = strings(locale);
    let mut submit = false;
    let mut cancel = false;

    let fg = if can_submit {
        colors::PILL_ACTIVE_FG
    } else {
        colors::TEXT_MUTED
    };
    let bg = if can_submit {
        colors::PILL_ACTIVE_BG
    } else {
        colors::BG_PILL
    };

    ui.horizontal(|ui| {
        let create_btn = egui::Button::new(RichText::new(s.outline_create).size(11.5).color(fg))
            .fill(bg)
            .rounding(Rounding::same(radii::PILL));
        if ui.add_enabled(can_submit, create_btn).clicked() {
            submit = true;
        }
        if ghost_pill_button(ui, s.outline_cancel, false).clicked() {
            cancel = true;
        }
    });

    (submit, cancel)
}

fn paint_frame_top_highlight(ui: &Ui, rect: Rect, radius: f32) {
    if !ui.is_rect_visible(rect) {
        return;
    }
    ui.painter().line_segment(
        [
            pos2(rect.left() + radius, rect.top() + 1.0),
            pos2(rect.right() - radius, rect.top() + 1.0),
        ],
        Stroke::new(1.0, colors::TOP_HIGHLIGHT),
    );
}

/// 在目标节点下方内联渲染“移动到其他节点...”候选父节点选择器。
pub(super) fn render_inline_move_picker(
    ui: &mut Ui,
    doc: &GraphDoc,
    moving_id: &str,
    depth: usize,
    state: &mut OutlineState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let indent = (depth as f32 * INDENT_STEP).min(72.0);
    let current_parent = doc
        .nodes
        .get(moving_id)
        .and_then(|n| n.parent_id.as_deref());

    // 收集按树前序排列的合法目标节点（排除自身与所有后代）
    let mut candidates: Vec<(String, usize)> = Vec::new();
    let mut visited = HashSet::new();
    collect_move_candidates(doc, &doc.root_id, 0, moving_id, &mut visited, &mut candidates);

    let mut chosen_parent: Option<String> = None;
    let mut close_picker = false;

    ui.horizontal(|ui| {
        ui.add_space(indent);
        Frame::none()
            .fill(colors::BG_ELEVATED)
            .stroke(Stroke::new(1.0, colors::NODE_TOPIC_BORDER))
            .rounding(Rounding::same(radii::MD))
            .inner_margin(Margin::symmetric(8.0, 6.0))
            .show(ui, |ui| {
                let box_w = (ui.available_width() - 8.0).max(140.0);
                ui.set_width(box_w);
                ui.vertical(|ui| {
                    ui.spacing_mut().item_spacing.y = 4.0;
                    close_picker = render_move_picker_header(ui, locale);
                    chosen_parent = render_move_candidate_list(
                        ui,
                        doc,
                        moving_id,
                        current_parent,
                        &candidates,
                        box_w,
                        locale,
                    );
                });
            });
    });

    if let Some(new_parent_id) = chosen_parent {
        actions.push(AppAction::MoveNode {
            node_id: moving_id.to_string(),
            new_parent_id,
        });
        state.moving_node = None;
    } else if close_picker || ui.input(|i| i.key_pressed(Key::Escape)) {
        state.moving_node = None;
    }
}

fn render_move_picker_header(ui: &mut Ui, locale: Locale) -> bool {
    let s = strings(locale);
    let mut closed = false;
    ui.horizontal(|ui| {
        ui.label(
            RichText::new(s.outline_move_picker_title)
                .size(11.5)
                .strong()
                .color(colors::TEXT_SECONDARY),
        );
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            if icon_button(ui, Icon::Close, s.outline_move_cancel_tip, false).clicked() {
                closed = true;
            }
        });
    });
    closed
}

fn render_move_candidate_list(
    ui: &mut Ui,
    doc: &GraphDoc,
    moving_id: &str,
    current_parent: Option<&str>,
    candidates: &[(String, usize)],
    box_w: f32,
    locale: Locale,
) -> Option<String> {
    let s = strings(locale);
    let mut chosen_parent = None;

    ScrollArea::vertical()
        .id_salt(("move_picker_scroll", moving_id))
        .max_height(150.0)
        .auto_shrink([false, true])
        .show(ui, |ui| {
            ui.spacing_mut().item_spacing.y = 2.0;
            for (cand_id, cand_depth) in candidates {
                let Some(cand_node) = doc.nodes.get(cand_id) else {
                    continue;
                };
                let is_current = current_parent == Some(cand_id.as_str());
                let prefix = "  ".repeat((*cand_depth).min(6));
                let suffix = if is_current {
                    s.outline_move_current_suffix
                } else {
                    ""
                };
                let label = format!(
                    "{prefix}{}{suffix}",
                    truncate_chars(&node_short_label(cand_node), 20)
                );
                let text_color = if is_current {
                    colors::TEXT_MUTED
                } else {
                    colors::TEXT_PRIMARY
                };
                let btn = egui::Button::new(RichText::new(label).size(12.0).color(text_color))
                    .fill(colors::BG_SURFACE)
                    .rounding(Rounding::same(radii::SM))
                    .min_size(Vec2::new((box_w - 8.0).max(80.0), 22.0));

                if ui.add_enabled(!is_current, btn).clicked() {
                    chosen_parent = Some(cand_id.clone());
                }
            }
        });

    chosen_parent
}

fn collect_move_candidates(
    doc: &GraphDoc,
    node_id: &str,
    depth: usize,
    moving_id: &str,
    visited: &mut HashSet<String>,
    out: &mut Vec<(String, usize)>,
) {
    // 跳过自身及其整个子树，防止成环
    if node_id == moving_id || !visited.insert(node_id.to_string()) {
        return;
    }
    let Some(node) = doc.nodes.get(node_id) else {
        return;
    };
    out.push((node_id.to_string(), depth));
    for child in &node.children {
        collect_move_candidates(doc, child, depth + 1, moving_id, visited, out);
    }
}
