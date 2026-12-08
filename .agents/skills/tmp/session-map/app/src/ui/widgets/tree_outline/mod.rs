mod editors;
mod helpers;
mod row;
mod row_actions;

use std::collections::HashSet;

use egui::{
    Align, ComboBox, Frame, Layout, Margin, RichText, Rounding, ScrollArea, Sense, Stroke, Ui,
    Vec2,
};

use crate::model::{GraphDoc, HarnessKind, SessionInfo};
use crate::ui::atoms::{icon_button, icon_label_button, search_input, section_header};
use crate::ui::i18n::{fmt_outline_counts, fmt_outline_link_source, strings, Locale};
use crate::ui::icons::{paint_icon, Icon};
use crate::ui::tokens::{colors, radii, spacing};
use crate::ui::views::AppAction;

use self::editors::{render_inline_create_box, render_inline_move_picker};
use self::helpers::{
    compute_visible_nodes, count_nodes, node_short_label, paint_horizontal_divider, truncate_chars,
};
use self::row::render_node_row;

pub(super) const INDENT_STEP: f32 = 14.0;
pub(super) const ROW_HEIGHT: f32 = 29.0;
pub(super) const ACTION_BTN_SIZE: f32 = 18.0;
pub(super) const ACTION_BTN_GAP: f32 = 2.0;

#[derive(Debug, Default)]
pub struct OutlineState {
    pub search: String,
    pub creating_under: Option<String>,
    pub new_topic_title: String,
    pub renaming_node: Option<String>,
    pub rename_buffer: String,
    pub moving_node: Option<String>,
}

/// 渲染 L3 左侧可无限折叠时序思维树大纲微件。
#[allow(clippy::too_many_arguments)]
pub fn render_tree_outline(
    ui: &mut Ui,
    sessions: &[SessionInfo],
    active_session_idx: usize,
    doc: &GraphDoc,
    selected_node: Option<&str>,
    link_source: Option<&str>,
    state: &mut OutlineState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    prune_stale_state(doc, state);

    render_session_selector_row(ui, sessions, active_session_idx, locale, actions);
    ui.add_space(spacing::SM);

    let (topic_count, prompt_count) = count_nodes(doc);
    render_outline_header(ui, topic_count, prompt_count, locale, actions);

    ui.add_space(spacing::XS);

    // ── 搜索过滤框（带左侧放大镜与一键清空） ──
    let search_w = ui.available_width().max(100.0);
    search_input(ui, &mut state.search, s.outline_search_hint, search_w);

    ui.add_space(spacing::SM);
    render_new_branch_bar(ui, doc, selected_node, state, locale);

    if let Some(src_id) = link_source {
        ui.add_space(spacing::SM);
        render_link_mode_banner(ui, doc, src_id, locale, actions);
    }

    ui.add_space(spacing::SM);
    paint_horizontal_divider(ui);
    ui.add_space(spacing::SM);

    let query = state.search.trim().to_lowercase();
    let visible_set = (!query.is_empty()).then(|| compute_visible_nodes(doc, &query));

    render_tree_scroll_area(
        ui,
        doc,
        selected_node,
        link_source,
        visible_set.as_ref(),
        state,
        locale,
        actions,
    );
}

fn prune_stale_state(doc: &GraphDoc, state: &mut OutlineState) {
    if state
        .creating_under
        .as_deref()
        .is_some_and(|id| !doc.nodes.contains_key(id))
    {
        state.creating_under = None;
    }
    if state
        .renaming_node
        .as_deref()
        .is_some_and(|id| !doc.nodes.contains_key(id))
    {
        state.renaming_node = None;
    }
    if state
        .moving_node
        .as_deref()
        .is_some_and(|id| !doc.nodes.contains_key(id))
    {
        state.moving_node = None;
    }
}

fn harness_short_tag(harness: HarnessKind) -> &'static str {
    match harness {
        HarnessKind::Antigravity => "AGY",
        HarnessKind::Codex => "Codex",
        HarnessKind::ClaudeCode => "Claude",
        HarnessKind::Unknown => "Other",
    }
}

fn format_session_label(session: &SessionInfo) -> String {
    format!("[{}] {}", harness_short_tag(session.harness), session.title)
}

fn render_session_selector_row(
    ui: &mut Ui,
    sessions: &[SessionInfo],
    active_session_idx: usize,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    let current_label = sessions
        .get(active_session_idx)
        .map(format_session_label)
        .unwrap_or_else(|| s.top_bar_no_sessions.to_string());

    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = 6.0;
        let combo_width = (ui.available_width() - 34.0).max(120.0);
        ComboBox::from_id_salt("outline_session_selector")
            .width(combo_width)
            .selected_text(current_label)
            .show_ui(ui, |ui| {
                if sessions.is_empty() {
                    ui.weak(s.top_bar_no_sessions_hint);
                    return;
                }
                for (idx, session) in sessions.iter().enumerate() {
                    let label = format_session_label(session);
                    let selected = idx == active_session_idx;
                    if ui.selectable_label(selected, label).clicked() && !selected {
                        actions.push(AppAction::SwitchSession(idx));
                    }
                }
            });

        if icon_button(ui, Icon::Refresh, s.top_bar_refresh_tip, false).clicked() {
            actions.push(AppAction::RefreshSessions);
        }
    });
}

fn render_outline_header(
    ui: &mut Ui,
    topic_count: usize,
    prompt_count: usize,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    ui.horizontal(|ui| {
        section_header(ui, s.outline_title);
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            if icon_button(ui, Icon::ChevronRight, s.outline_collapse_top_tip, false).clicked() {
                actions.push(AppAction::CollapseToTopLevel);
            }
            ui.label(
                RichText::new(fmt_outline_counts(locale, topic_count, prompt_count))
                    .size(11.0)
                    .color(colors::TEXT_MUTED),
            );
        });
    });
}

fn render_new_branch_bar(
    ui: &mut Ui,
    doc: &GraphDoc,
    selected_node: Option<&str>,
    state: &mut OutlineState,
    locale: Locale,
) {
    let s = strings(locale);
    let mut toggled = false;
    let is_creating = state.creating_under.is_some();

    ui.horizontal(|ui| {
        toggled = icon_label_button(
            ui,
            Icon::Plus,
            s.outline_new_branch,
            s.outline_new_branch_tip,
            is_creating,
        )
        .clicked();
    });

    if !toggled {
        return;
    }

    if is_creating {
        state.creating_under = None;
        state.new_topic_title.clear();
        return;
    }

    let target_parent = selected_node
        .filter(|id| doc.nodes.contains_key(*id))
        .or_else(|| {
            doc.nodes
                .contains_key(&doc.active_topic_id)
                .then_some(doc.active_topic_id.as_str())
        })
        .unwrap_or(doc.root_id.as_str())
        .to_string();
    state.creating_under = Some(target_parent);
    state.new_topic_title.clear();
    state.renaming_node = None;
    state.moving_node = None;
}

fn render_link_mode_banner(
    ui: &mut Ui,
    doc: &GraphDoc,
    src_id: &str,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let src_label = doc
        .nodes
        .get(src_id)
        .map(node_short_label)
        .unwrap_or_else(|| src_id.to_string());

    Frame::none()
        .fill(colors::CROSS_LINK_BG)
        .stroke(Stroke::new(1.0, colors::with_alpha(colors::CROSS_LINK, 160)))
        .rounding(Rounding::same(radii::SM))
        .inner_margin(Margin::symmetric(8.0, 5.0))
        .show(ui, |ui| {
            render_link_banner_inner(ui, &src_label, locale, actions);
        });
}

fn render_link_banner_inner(
    ui: &mut Ui,
    src_label: &str,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = 5.0;
        let (icon_rect, _) = ui.allocate_exact_size(Vec2::splat(12.0), Sense::hover());
        if ui.is_rect_visible(icon_rect) {
            paint_icon(ui.painter(), icon_rect, Icon::Link, colors::CROSS_LINK);
        }
        ui.label(
            RichText::new(fmt_outline_link_source(
                locale,
                &truncate_chars(src_label, 12),
            ))
            .size(11.5)
            .color(colors::CROSS_LINK),
        );
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            let cancel_btn = egui::Button::new(
                RichText::new(s.outline_cancel)
                    .size(11.0)
                    .color(colors::TEXT_PRIMARY),
            )
            .fill(colors::BG_ELEVATED)
            .rounding(Rounding::same(radii::SM));
            if ui.add(cancel_btn).clicked() {
                actions.push(AppAction::CancelLinkMode);
            }
        });
    });
}

#[allow(clippy::too_many_arguments)]
fn render_tree_scroll_area(
    ui: &mut Ui,
    doc: &GraphDoc,
    selected_node: Option<&str>,
    link_source: Option<&str>,
    visible_set: Option<&HashSet<String>>,
    state: &mut OutlineState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    ScrollArea::vertical()
        .id_salt("tree_outline_scroll")
        .auto_shrink([false, false])
        .show(ui, |ui| {
            ui.spacing_mut().item_spacing.y = 2.0;

            if !doc.nodes.contains_key(&doc.root_id) {
                ui.add_space(spacing::MD);
                ui.label(
                    RichText::new(s.outline_empty_tree)
                        .size(12.5)
                        .color(colors::TEXT_MUTED),
                );
                return;
            }

            if visible_set.is_some_and(HashSet::is_empty) {
                ui.add_space(spacing::MD);
                ui.label(
                    RichText::new(s.outline_no_matches)
                        .size(12.5)
                        .color(colors::TEXT_MUTED),
                );
                return;
            }

            let mut visited = HashSet::new();
            render_subtree(
                ui,
                doc,
                &doc.root_id,
                0,
                None,
                selected_node,
                link_source,
                visible_set,
                state,
                locale,
                actions,
                &mut visited,
            );
            ui.add_space(spacing::LG);
        });
}

#[allow(clippy::too_many_arguments)]
fn render_subtree(
    ui: &mut Ui,
    doc: &GraphDoc,
    node_id: &str,
    depth: usize,
    branch_idx: Option<usize>,
    selected_node: Option<&str>,
    link_source: Option<&str>,
    visible_set: Option<&HashSet<String>>,
    state: &mut OutlineState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
    visited: &mut HashSet<String>,
) {
    if !visited.insert(node_id.to_string()) {
        return;
    }
    if visible_set.is_some_and(|visible| !visible.contains(node_id)) {
        return;
    }
    let Some(node) = doc.nodes.get(node_id) else {
        return;
    };

    render_node_row(
        ui,
        doc,
        node,
        depth,
        branch_idx,
        selected_node,
        link_source,
        state,
        locale,
        actions,
    );

    if state.creating_under.as_deref() == Some(node_id) {
        render_inline_create_box(ui, node_id, depth + 1, state, locale, actions);
    }
    if state.moving_node.as_deref() == Some(node_id) {
        render_inline_move_picker(ui, doc, node_id, depth + 1, state, locale, actions);
    }

    let force_expand = visible_set.is_some() || state.creating_under.as_deref() == Some(node_id);
    if node.collapsed && !force_expand {
        return;
    }

    for (child_pos, child_id) in node.children.iter().enumerate() {
        // 与画布一致：root_id 的直接子节点按顺序分配一级分支色 0, 1, 2...
        let child_branch = if depth == 0 {
            Some(child_pos)
        } else {
            branch_idx
        };
        render_subtree(
            ui,
            doc,
            child_id,
            depth + 1,
            child_branch,
            selected_node,
            link_source,
            visible_set,
            state,
            locale,
            actions,
            visited,
        );
    }
}
