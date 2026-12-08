use egui::{
    pos2, Align, Align2, Color32, CursorIcon, FontId, Key, Layout, Painter, Rect, Response,
    RichText, Rounding, Sense, Stroke, Ui, Vec2,
};

use crate::model::{GraphDoc, GraphNode, NodeKind};
use crate::ui::atoms::inline_text_input;
use crate::ui::i18n::{strings, Locale};
use crate::ui::icons::{paint_icon, Icon};
use crate::ui::tokens::{colors, radii};
use crate::ui::views::AppAction;

use super::helpers::{first_line_clean, fit_text_to_width};
use super::row_actions::render_row_right_area;
use super::{OutlineState, INDENT_STEP, ROW_HEIGHT};

pub(super) struct RowFlags {
    pub(super) is_selected: bool,
    pub(super) is_active_topic: bool,
    pub(super) is_link_source: bool,
    pub(super) is_renaming: bool,
    pub(super) has_children: bool,
    pub(super) row_hovered: bool,
    pub(super) branch_accent: Option<Color32>,
}

impl RowFlags {
    #[allow(clippy::too_many_arguments)]
    fn build(
        ui: &Ui,
        doc: &GraphDoc,
        node: &GraphNode,
        row_rect: Rect,
        row_resp: &Response,
        branch_idx: Option<usize>,
        selected_node: Option<&str>,
        link_source: Option<&str>,
        state: &OutlineState,
    ) -> Self {
        let pointer_in_row = ui
            .ctx()
            .pointer_hover_pos()
            .is_some_and(|p| row_rect.contains(p));
        Self {
            is_selected: selected_node == Some(node.id.as_str()),
            is_active_topic: node.id == doc.active_topic_id,
            is_link_source: link_source == Some(node.id.as_str()),
            is_renaming: state.renaming_node.as_deref() == Some(node.id.as_str()),
            has_children: !node.children.is_empty(),
            row_hovered: row_resp.hovered() || pointer_in_row,
            branch_accent: branch_idx.map(colors::branch_color),
        }
    }
}

#[allow(clippy::too_many_arguments)]
pub(super) fn render_node_row(
    ui: &mut Ui,
    doc: &GraphDoc,
    node: &GraphNode,
    depth: usize,
    branch_idx: Option<usize>,
    selected_node: Option<&str>,
    link_source: Option<&str>,
    state: &mut OutlineState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let row_width = ui.available_width().max(120.0);
    let (row_rect, row_resp) =
        ui.allocate_exact_size(Vec2::new(row_width, ROW_HEIGHT), Sense::click());
    let flags = RowFlags::build(
        ui,
        doc,
        node,
        row_rect,
        &row_resp,
        branch_idx,
        selected_node,
        link_source,
        state,
    );

    if flags.row_hovered && !flags.is_renaming {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    paint_row_chrome(ui, row_rect, depth, &flags);

    let indent_x = row_rect.left() + 6.0 + depth as f32 * INDENT_STEP;
    let chevron_rect = Rect::from_center_size(
        pos2(indent_x + 7.0, row_rect.center().y),
        Vec2::splat(16.0),
    );
    let chevron_clicked = flags.has_children && render_chevron(ui, node, chevron_rect, actions);

    let (action_clicked, right_edge) = render_row_right_area(
        ui,
        doc,
        node,
        row_rect,
        chevron_rect.right(),
        &flags,
        link_source,
        state,
        locale,
        actions,
    );

    let content_left = chevron_rect.right() + 4.0;
    let content_rect = Rect::from_min_max(
        pos2(content_left, row_rect.top()),
        pos2(right_edge.max(content_left + 12.0), row_rect.bottom()),
    );

    if flags.is_renaming {
        render_inline_rename(ui, node, content_rect, state, locale, actions);
    } else if ui.is_rect_visible(content_rect) {
        paint_row_content(ui.painter(), node, content_rect, &flags, locale);
    }

    handle_row_interactions(
        &row_resp,
        doc,
        node,
        chevron_clicked,
        action_clicked,
        &flags,
        link_source,
        state,
        locale,
        actions,
    );
}

#[allow(clippy::too_many_arguments)]
fn handle_row_interactions(
    row_resp: &Response,
    doc: &GraphDoc,
    node: &GraphNode,
    chevron_clicked: bool,
    action_clicked: bool,
    flags: &RowFlags,
    link_source: Option<&str>,
    state: &mut OutlineState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    handle_row_clicks(
        row_resp,
        node,
        chevron_clicked,
        action_clicked,
        flags.is_renaming,
        state,
        actions,
    );
    render_row_context_menu(
        row_resp,
        doc,
        node,
        flags.is_active_topic,
        link_source,
        state,
        locale,
        actions,
    );
}

fn paint_row_chrome(ui: &Ui, row_rect: Rect, depth: usize, flags: &RowFlags) {
    if !ui.is_rect_visible(row_rect) {
        return;
    }
    let painter = ui.painter();

    // 行底色：连线起点 > 选中 > 当前活跃主题极淡底色 > 悬停
    let bg = if flags.is_link_source {
        colors::CROSS_LINK_BG
    } else if flags.is_selected {
        colors::BG_ACTIVE_ROW
    } else if flags.is_active_topic {
        colors::with_alpha(colors::NODE_ACTIVE_TOPIC, 18)
    } else if flags.row_hovered {
        colors::BG_HOVER
    } else {
        Color32::TRANSPARENT
    };

    if bg != Color32::TRANSPARENT {
        painter.rect_filled(row_rect, Rounding::same(radii::SM), bg);
    }

    if flags.is_selected && !flags.is_link_source {
        painter.line_segment(
            [
                pos2(row_rect.left() + radii::SM, row_rect.top() + 0.5),
                pos2(row_rect.right() - radii::SM, row_rect.top() + 0.5),
            ],
            Stroke::new(1.0, colors::TOP_HIGHLIGHT),
        );
    }

    // 树形缩进引导竖线（depth >= 1，精准对齐各级折叠箭头中心）
    if depth >= 1 {
        let guide_stroke = Stroke::new(1.0, colors::INDENT_GUIDE);
        for level in 0..depth {
            let gx = row_rect.left() + 13.0 + level as f32 * INDENT_STEP;
            painter.line_segment(
                [
                    pos2(gx, row_rect.top() - 1.0),
                    pos2(gx, row_rect.bottom() + 1.0),
                ],
                guide_stroke,
            );
        }
    }

    paint_row_status_bar(painter, row_rect, flags);
}

fn paint_row_status_bar(painter: &Painter, row_rect: Rect, flags: &RowFlags) {
    if flags.is_link_source {
        painter.rect_stroke(
            row_rect,
            Rounding::same(radii::SM),
            Stroke::new(1.0, colors::CROSS_LINK),
        );
    } else if flags.is_active_topic {
        let bar_rect = Rect::from_min_max(
            pos2(row_rect.left() + 1.0, row_rect.top() + 4.0),
            pos2(row_rect.left() + 3.5, row_rect.bottom() - 4.0),
        );
        painter.rect_filled(bar_rect, Rounding::same(1.5), colors::NODE_ACTIVE_TOPIC);
    } else if flags.is_selected {
        let bar_color = flags.branch_accent.unwrap_or(colors::NODE_SELECTED_BORDER);
        let bar_rect = Rect::from_min_max(
            pos2(row_rect.left() + 1.0, row_rect.top() + 5.0),
            pos2(row_rect.left() + 3.0, row_rect.bottom() - 5.0),
        );
        painter.rect_filled(bar_rect, Rounding::same(1.5), bar_color);
    }
}

fn render_chevron(
    ui: &mut Ui,
    node: &GraphNode,
    chevron_rect: Rect,
    actions: &mut Vec<AppAction>,
) -> bool {
    let chevron_id = ui.id().with(("outline_chevron", &node.id));
    let chevron_resp = ui.interact(chevron_rect, chevron_id, Sense::click());
    if chevron_resp.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }
    let clicked = chevron_resp.clicked();
    if clicked {
        actions.push(AppAction::ToggleCollapse(node.id.clone()));
    }
    if ui.is_rect_visible(chevron_rect) {
        let icon = if node.collapsed {
            Icon::ChevronRight
        } else {
            Icon::ChevronDown
        };
        let color = if chevron_resp.hovered() {
            colors::TEXT_PRIMARY
        } else {
            colors::TEXT_MUTED
        };
        let icon_draw = Rect::from_center_size(chevron_rect.center(), Vec2::splat(10.5));
        paint_icon(ui.painter(), icon_draw, icon, color);
    }
    clicked
}

fn render_inline_rename(
    ui: &mut Ui,
    node: &GraphNode,
    content_rect: Rect,
    state: &mut OutlineState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    let mut commit = false;
    let mut cancel = false;

    ui.allocate_new_ui(egui::UiBuilder::new().max_rect(content_rect), |ui| {
        ui.with_layout(Layout::left_to_right(Align::Center), |ui| {
            let edit_w = (content_rect.width() - 4.0).max(50.0);
            let resp =
                inline_text_input(ui, &mut state.rename_buffer, s.outline_rename_hint, edit_w);
            if ui.input(|i| i.key_pressed(Key::Enter)) {
                commit = true;
            } else if ui.input(|i| i.key_pressed(Key::Escape)) {
                cancel = true;
            } else if resp.lost_focus() && !state.rename_buffer.trim().is_empty() {
                commit = true;
            }
        });
    });

    if commit {
        let trimmed = state.rename_buffer.trim().to_string();
        if !trimmed.is_empty() {
            actions.push(AppAction::RenameNode {
                node_id: node.id.clone(),
                new_title: trimmed,
            });
        }
        state.renaming_node = None;
        state.rename_buffer.clear();
    } else if cancel {
        state.renaming_node = None;
        state.rename_buffer.clear();
    }
}

fn paint_row_content(
    painter: &Painter,
    node: &GraphNode,
    content_rect: Rect,
    flags: &RowFlags,
    locale: Locale,
) {
    match node.kind {
        NodeKind::Topic => paint_topic_content(painter, node, content_rect, flags),
        NodeKind::Prompt => paint_prompt_content(painter, node, content_rect, flags, locale),
    }
}

fn paint_topic_content(painter: &Painter, node: &GraphNode, content_rect: Rect, flags: &RowFlags) {
    let text_left = if let Some(b_color) = flags.branch_accent {
        // 一级及以下分支主题：6px 直径分支色实心圆点（与画布视觉联动）
        let dot_center = pos2(content_rect.left() + 6.0, content_rect.center().y);
        if flags.is_active_topic || flags.is_selected {
            painter.circle_filled(dot_center, 5.0, colors::with_alpha(b_color, 46));
        }
        painter.circle_filled(dot_center, 3.0, b_color);
        dot_center.x + 9.0
    } else {
        // 根节点使用思维树图标
        let icon_rect = Rect::from_center_size(
            pos2(content_rect.left() + 7.0, content_rect.center().y),
            Vec2::splat(13.0),
        );
        let icon_color = if flags.is_active_topic {
            colors::NODE_ACTIVE_TOPIC
        } else if flags.is_selected {
            colors::TEXT_PRIMARY
        } else {
            colors::TEXT_SECONDARY
        };
        paint_icon(painter, icon_rect, Icon::Tree, icon_color);
        icon_rect.right() + 6.0
    };

    let avail_text_w = (content_rect.right() - text_left).max(16.0);
    let display_title = fit_text_to_width(
        painter,
        first_line_clean(&node.title),
        FontId::proportional(13.0),
        avail_text_w,
    );
    let text_color = if flags.is_selected || flags.is_active_topic {
        colors::TEXT_PRIMARY
    } else {
        colors::PILL_INACTIVE_FG
    };
    painter.text(
        pos2(text_left, content_rect.center().y),
        Align2::LEFT_CENTER,
        display_title,
        FontId::proportional(13.0),
        text_color,
    );
}

fn paint_prompt_content(
    painter: &Painter,
    node: &GraphNode,
    content_rect: Rect,
    flags: &RowFlags,
    locale: Locale,
) {
    let s = strings(locale);
    let tag = match node.turn_index {
        Some(idx) => format!("p{}", idx + 1),
        None => "p?".to_string(),
    };
    let mono_font = FontId::monospace(11.5);
    let tag_color = if flags.is_selected {
        flags.branch_accent.unwrap_or(colors::NODE_ACTIVE_TOPIC)
    } else if flags.row_hovered {
        colors::TEXT_SECONDARY
    } else {
        colors::TEXT_MUTED
    };
    let tag_galley = painter.layout_no_wrap(tag, mono_font, tag_color);
    let tag_w = tag_galley.size().x;
    painter.galley(
        pos2(
            content_rect.left(),
            content_rect.center().y - tag_galley.size().y * 0.5,
        ),
        tag_galley,
        tag_color,
    );

    // Prompt 节点仅展示人类输入首行文字，绝不展示 Agent 回复
    let text_left = content_rect.left() + tag_w + 6.0;
    let avail_text_w = (content_rect.right() - text_left).max(16.0);
    let prompt_line = first_line_clean(&node.title);
    let display_text = if prompt_line.is_empty() {
        s.outline_empty_prompt.to_string()
    } else {
        fit_text_to_width(
            painter,
            prompt_line,
            FontId::proportional(12.5),
            avail_text_w,
        )
    };
    let text_color = if flags.is_selected {
        colors::TEXT_PRIMARY
    } else {
        colors::TEXT_SECONDARY
    };
    painter.text(
        pos2(text_left, content_rect.center().y),
        Align2::LEFT_CENTER,
        display_text,
        FontId::proportional(12.5),
        text_color,
    );
}

fn handle_row_clicks(
    row_resp: &Response,
    node: &GraphNode,
    chevron_clicked: bool,
    action_clicked: bool,
    is_renaming: bool,
    state: &mut OutlineState,
    actions: &mut Vec<AppAction>,
) {
    if chevron_clicked || action_clicked || is_renaming {
        return;
    }
    if row_resp.double_clicked() {
        start_renaming_node(state, node);
    } else if row_resp.clicked() {
        actions.push(AppAction::SelectNode(node.id.clone()));
    }
}

#[allow(clippy::too_many_arguments)]
fn render_row_context_menu(
    row_resp: &Response,
    doc: &GraphDoc,
    node: &GraphNode,
    is_active_topic: bool,
    link_source: Option<&str>,
    state: &mut OutlineState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    row_resp.context_menu(|ui| {
        ui.set_min_width(196.0);

        if ui.button(s.outline_add_child_tip).clicked() {
            start_creating_under(state, &node.id);
            ui.close_menu();
        }

        let active_label = if is_active_topic {
            s.outline_ctx_is_active
        } else {
            s.outline_ctx_set_active
        };
        if ui
            .add_enabled(!is_active_topic, egui::Button::new(active_label))
            .clicked()
        {
            actions.push(AppAction::SetActiveTopic(node.id.clone()));
            ui.close_menu();
        }

        if ui.button(s.outline_link_start_tip).clicked() {
            actions.push(AppAction::StartLinkFrom(node.id.clone()));
            ui.close_menu();
        }

        if let Some(src_id) = link_source {
            if src_id != node.id && ui.button(s.outline_link_complete_tip).clicked() {
                actions.push(AppAction::CompleteLink {
                    from: src_id.to_string(),
                    to: node.id.clone(),
                    label: s.outline_default_link_label.to_string(),
                });
                ui.close_menu();
            }
        }

        ui.separator();
        render_context_menu_edit_items(ui, doc, node, state, locale, actions);
    });
}

fn render_context_menu_edit_items(
    ui: &mut Ui,
    doc: &GraphDoc,
    node: &GraphNode,
    state: &mut OutlineState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    if ui.button(s.outline_rename).clicked() {
        start_renaming_node(state, node);
        ui.close_menu();
    }

    if node.id != doc.root_id && ui.button(s.outline_ctx_move_to).clicked() {
        state.moving_node = Some(node.id.clone());
        state.creating_under = None;
        state.renaming_node = None;
        ui.close_menu();
    }

    if node.kind == NodeKind::Prompt {
        ui.separator();
        if ui.button(s.outline_inspect_reply).clicked() {
            actions.push(AppAction::InspectPromptReply(node.id.clone()));
            ui.close_menu();
        }
    }

    if node.kind == NodeKind::Topic && node.id != doc.root_id {
        ui.separator();
        if ui
            .button(RichText::new(s.outline_delete_topic_tip).color(colors::DANGER))
            .clicked()
        {
            actions.push(AppAction::DeleteTopic(node.id.clone()));
            ui.close_menu();
        }
    }
}

pub(super) fn start_renaming_node(state: &mut OutlineState, node: &GraphNode) {
    state.renaming_node = Some(node.id.clone());
    state.rename_buffer = node.title.clone();
    state.creating_under = None;
    state.moving_node = None;
}

pub(super) fn start_creating_under(state: &mut OutlineState, node_id: &str) {
    state.creating_under = Some(node_id.to_string());
    state.new_topic_title.clear();
    state.renaming_node = None;
    state.moving_node = None;
}
