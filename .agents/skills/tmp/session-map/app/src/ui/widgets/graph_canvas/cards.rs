use egui::{pos2, vec2, Color32, CursorIcon, Id, Painter, PointerButton, Rect, Sense, Ui, Vec2};

use crate::layout::NodePlacement;
use crate::model::{GraphDoc, GraphNode, NodeKind};
use crate::ui::i18n::{strings, Locale};
use crate::ui::views::AppAction;

use super::card_paint::{paint_collapse_badge, paint_prompt_card, paint_topic_card};
use super::viewport::{effective_node_pos, world_to_screen};
use super::CanvasState;

/// 渲染单个节点卡片（Topic 圆角卡片 / Prompt 暗卡片）及全部节点内交互。
#[allow(clippy::too_many_arguments)]
pub(super) fn render_node_card(
    ui: &mut Ui,
    painter: &Painter,
    viewport: Rect,
    doc: &GraphDoc,
    node: &GraphNode,
    placement: &NodePlacement,
    branch_color: Color32,
    selected_node: Option<&str>,
    link_source: Option<&str>,
    state: &mut CanvasState,
    pointer_world: Option<[f32; 2]>,
    active_drag_pos: Option<(&str, [f32; 2])>,
    finished_drag: &mut Option<(String, [f32; 2])>,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let world_pos = effective_node_pos(placement, active_drag_pos);
    let top_left = world_to_screen(viewport, state, world_pos);
    let size = vec2(placement.size[0] * state.zoom, placement.size[1] * state.zoom);
    let card_rect = Rect::from_min_size(top_left, size);
    if !card_rect.expand(48.0).intersects(viewport) {
        return;
    }

    let has_children = !node.children.is_empty();
    let collapse_btn_rect = compute_collapse_btn_rect(card_rect, node, placement, state.zoom, has_children);
    let reply_btn_rect = compute_reply_btn_rect(card_rect, node, collapse_btn_rect, state.zoom);

    // 注册主卡片交互与子按钮交互（后注册优先捕获事件）
    let card_resp = ui.interact(
        card_rect,
        Id::new(("graph_node_card", &node.id)),
        Sense::click_and_drag(),
    );
    let reply_resp = reply_btn_rect.map(|r| {
        ui.interact(r, Id::new(("node_reply_btn", &node.id)), Sense::click())
    });
    let collapse_resp = collapse_btn_rect.map(|r| {
        ui.interact(r, Id::new(("node_collapse_btn", &node.id)), Sense::click())
    });

    let pointer_on_sub_btn = ui.input(|i| i.pointer.interact_pos()).is_some_and(|p| {
        reply_btn_rect.is_some_and(|r| r.contains(p))
            || collapse_btn_rect.is_some_and(|r| r.contains(p))
    });
    let hovered = card_resp.hovered() && !pointer_on_sub_btn;

    paint_node_card_visuals(
        ui,
        painter,
        doc,
        node,
        placement,
        card_rect,
        branch_color,
        selected_node,
        link_source,
        state,
        hovered,
        has_children,
        reply_btn_rect,
        reply_resp.as_ref().is_some_and(|r| r.hovered()),
        collapse_btn_rect,
        collapse_resp.as_ref(),
        locale,
    );

    dispatch_card_interactions(
        ui,
        node,
        placement,
        &card_resp,
        reply_resp,
        collapse_resp,
        hovered,
        pointer_on_sub_btn,
        link_source,
        state,
        pointer_world,
        finished_drag,
        locale,
        actions,
    );
}

fn compute_collapse_btn_rect(
    card_rect: Rect,
    node: &GraphNode,
    placement: &NodePlacement,
    zoom: f32,
    has_children: bool,
) -> Option<Rect> {
    if !has_children {
        return None;
    }
    let badge_h = (18.0 * zoom).clamp(14.0, 26.0);
    let badge_w = if node.collapsed {
        let hidden = placement.hidden_descendants.max(node.children.len());
        let digits = hidden.to_string().len() as f32;
        ((16.0 + digits * 6.5) * zoom).clamp(22.0, 44.0)
    } else {
        badge_h
    };
    Some(Rect::from_center_size(
        pos2(card_rect.right(), card_rect.center().y),
        vec2(badge_w, badge_h),
    ))
}

fn compute_reply_btn_rect(
    card_rect: Rect,
    node: &GraphNode,
    collapse_btn_rect: Option<Rect>,
    zoom: f32,
) -> Option<Rect> {
    if node.kind != NodeKind::Prompt {
        return None;
    }
    let max_btn = (card_rect.height() * 0.66).clamp(14.0, 28.0);
    let btn_side = (card_rect.height() * 0.60).clamp(14.0, max_btn);
    let pad_r = (8.0 * zoom).clamp(4.0, 12.0);
    let collapse_clearance = collapse_btn_rect.map_or(0.0, |r| r.width() * 0.5 + 4.0);
    Some(Rect::from_center_size(
        pos2(
            card_rect.right() - pad_r - collapse_clearance - btn_side * 0.5,
            card_rect.center().y,
        ),
        Vec2::splat(btn_side),
    ))
}

#[allow(clippy::too_many_arguments)]
fn paint_node_card_visuals(
    ui: &Ui,
    painter: &Painter,
    doc: &GraphDoc,
    node: &GraphNode,
    placement: &NodePlacement,
    card_rect: Rect,
    branch_color: Color32,
    selected_node: Option<&str>,
    link_source: Option<&str>,
    state: &CanvasState,
    hovered: bool,
    has_children: bool,
    reply_btn_rect: Option<Rect>,
    reply_hovered: bool,
    collapse_btn_rect: Option<Rect>,
    collapse_resp: Option<&egui::Response>,
    locale: Locale,
) {
    let s = strings(locale);
    let is_selected = selected_node == Some(node.id.as_str());
    let is_active_topic = node.kind == NodeKind::Topic && doc.active_topic_id == node.id;
    let is_link_highlight = link_source == Some(node.id.as_str())
        || state.pending_link_target.as_deref() == Some(node.id.as_str());

    match node.kind {
        NodeKind::Topic => {
            paint_topic_card(
                painter,
                card_rect,
                node,
                branch_color,
                state.zoom,
                is_selected,
                is_active_topic,
                is_link_highlight,
                hovered,
                has_children,
                s.canvas_unnamed_topic,
            );
        }
        NodeKind::Prompt => {
            paint_prompt_card(
                painter,
                card_rect,
                node,
                branch_color,
                state.zoom,
                is_selected,
                is_link_highlight,
                hovered,
                reply_btn_rect,
                reply_hovered,
                s.canvas_empty_input,
            );
        }
    }

    if let (Some(btn_rect), Some(btn_resp)) = (collapse_btn_rect, collapse_resp) {
        paint_collapse_badge(
            painter,
            btn_rect,
            node.collapsed,
            placement.hidden_descendants.max(node.children.len()),
            branch_color,
            state.zoom,
            btn_resp.hovered(),
        );
        if btn_resp.hovered() {
            ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn dispatch_card_interactions(
    ui: &Ui,
    node: &GraphNode,
    placement: &NodePlacement,
    card_resp: &egui::Response,
    reply_resp: Option<egui::Response>,
    collapse_resp: Option<egui::Response>,
    hovered: bool,
    pointer_on_sub_btn: bool,
    link_source: Option<&str>,
    state: &mut CanvasState,
    pointer_world: Option<[f32; 2]>,
    finished_drag: &mut Option<(String, [f32; 2])>,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    let sub_btn_clicked = reply_resp.as_ref().is_some_and(|r| r.clicked())
        || collapse_resp.as_ref().is_some_and(|r| r.clicked());

    if hovered {
        if state.dragging_node.as_deref() == Some(node.id.as_str()) {
            ui.ctx().set_cursor_icon(CursorIcon::Grabbing);
        } else if link_source.is_some() {
            ui.ctx().set_cursor_icon(CursorIcon::Crosshair);
        } else {
            ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
        }
    }

    if let Some(resp) = reply_resp {
        if resp.hovered() {
            ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
        }
        if resp.clicked_by(PointerButton::Primary) {
            actions.push(AppAction::InspectPromptReply(node.id.clone()));
        }
        resp.on_hover_text(s.canvas_inspect_reply_tip);
    }

    if let Some(resp) = collapse_resp {
        if resp.clicked_by(PointerButton::Primary) {
            actions.push(AppAction::ToggleCollapse(node.id.clone()));
        }
        resp.on_hover_text(if node.collapsed {
            s.canvas_expand_branch_tip
        } else {
            s.canvas_collapse_branch_tip
        });
    }

    if !sub_btn_clicked {
        handle_card_primary_actions(
            node,
            placement,
            card_resp,
            pointer_on_sub_btn,
            link_source,
            state,
            pointer_world,
            finished_drag,
            actions,
        );
    }
}

#[allow(clippy::too_many_arguments)]
fn handle_card_primary_actions(
    node: &GraphNode,
    placement: &NodePlacement,
    card_resp: &egui::Response,
    pointer_on_sub_btn: bool,
    link_source: Option<&str>,
    state: &mut CanvasState,
    pointer_world: Option<[f32; 2]>,
    finished_drag: &mut Option<(String, [f32; 2])>,
    actions: &mut Vec<AppAction>,
) {
    if card_resp.clicked_by(PointerButton::Primary) {
        if let Some(src_id) = link_source {
            if src_id != node.id {
                state.pending_link_target = Some(node.id.clone());
                state.link_label_draft.clear();
            }
        } else {
            actions.push(AppAction::SelectNode(node.id.clone()));
        }
    }

    // 普通模式左键拖拽更新节点位置
    if link_source.is_none() && !pointer_on_sub_btn {
        if card_resp.drag_started_by(PointerButton::Primary) {
            if let Some(pw) = pointer_world {
                state.dragging_node = Some(node.id.clone());
                state.drag_world_offset = [pw[0] - placement.pos[0], pw[1] - placement.pos[1]];
            }
        }
        if state.dragging_node.as_deref() == Some(node.id.as_str())
            && card_resp.drag_stopped_by(PointerButton::Primary)
        {
            if let Some(pw) = pointer_world {
                *finished_drag = Some((
                    node.id.clone(),
                    [
                        pw[0] - state.drag_world_offset[0],
                        pw[1] - state.drag_world_offset[1],
                    ],
                ));
            }
        }
    }
}
