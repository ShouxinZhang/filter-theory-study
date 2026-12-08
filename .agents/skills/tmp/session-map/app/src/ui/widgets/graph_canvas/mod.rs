mod card_paint;
mod cards;
mod edges;
mod hud;
mod viewport;

use std::collections::{HashMap, HashSet};

use egui::{vec2, Align2, Color32, FontId, Key, Painter, PointerButton, Pos2, Rect, Rounding, Sense, Ui};

use crate::layout::{GraphLayout, LayoutMode};
use crate::model::GraphDoc;
use crate::ui::i18n::{strings, Locale};
use crate::ui::tokens::colors;
use crate::ui::views::AppAction;

use self::cards::render_node_card;
use self::edges::{paint_cross_edge_and_label, paint_linking_guide, paint_tree_edge};
use self::hud::{
    render_canvas_hud, render_canvas_left_hud, render_link_confirm_popover, render_link_mode_banner,
};
use self::viewport::{
    effective_node_pos, handle_zoom_and_pan, paint_dot_grid, screen_to_world, world_to_screen,
    FIT_ZOOM_MAX, ZOOM_MIN,
};

/// 交互式 Tree + Graph 画布的局部视图状态。
#[derive(Debug, Clone)]
pub struct CanvasState {
    pub pan: [f32; 2],
    pub zoom: f32,
    pub dragging_node: Option<String>,
    pub drag_world_offset: [f32; 2],
    pub link_label_draft: String,
    pub pending_link_target: Option<String>,
    pub needs_fit: bool,
}

impl Default for CanvasState {
    fn default() -> Self {
        Self {
            pan: [0.0, 0.0],
            zoom: 1.0,
            dragging_node: None,
            drag_world_offset: [0.0, 0.0],
            link_label_draft: String::new(),
            pending_link_target: None,
            needs_fit: true,
        }
    }
}

impl CanvasState {
    /// 将整张布局居中并自适应缩放至当前视口内。
    pub fn fit_to_layout(&mut self, layout: &GraphLayout, viewport: Rect) {
        if viewport.width() <= 1.0 || viewport.height() <= 1.0 {
            return;
        }

        if layout.placements.is_empty() {
            self.zoom = 1.0;
            self.pan = [viewport.width() * 0.5, viewport.height() * 0.5];
            self.needs_fit = false;
            return;
        }

        let bounds_w = (layout.bounds_max[0] - layout.bounds_min[0]).max(1.0);
        let bounds_h = (layout.bounds_max[1] - layout.bounds_min[1]).max(1.0);
        let margin_x = (viewport.width() * 0.10).clamp(24.0, 72.0);
        let margin_y = (viewport.height() * 0.10).clamp(24.0, 72.0);
        let avail_w = (viewport.width() - margin_x * 2.0).max(40.0);
        let avail_h = (viewport.height() - margin_y * 2.0).max(40.0);

        let zoom = (avail_w / bounds_w)
            .min(avail_h / bounds_h)
            .clamp(ZOOM_MIN, FIT_ZOOM_MAX);

        let cx = (layout.bounds_min[0] + layout.bounds_max[0]) * 0.5;
        let cy = (layout.bounds_min[1] + layout.bounds_max[1]) * 0.5;

        self.zoom = zoom;
        self.pan = [
            viewport.width() * 0.5 - cx * zoom,
            viewport.height() * 0.5 - cy * zoom,
        ];
        self.needs_fit = false;
    }
}

/// 渲染深邃点阵无限画布、平滑树边、跨枝语义连线与可交互节点卡片。
#[allow(clippy::too_many_arguments)]
pub fn render_graph_canvas(
    ui: &mut Ui,
    doc: &GraphDoc,
    layout: &GraphLayout,
    layout_mode: LayoutMode,
    selected_node: Option<&str>,
    link_source: Option<&str>,
    state: &mut CanvasState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let (viewport, bg_resp, painter) = prepare_canvas_viewport(ui, layout, link_source, state, actions);

    let pointer_pos = ui.input(|i| i.pointer.hover_pos().or_else(|| i.pointer.interact_pos()));
    let pointer_world = pointer_pos.map(|p| screen_to_world(viewport, state, p));
    handle_zoom_and_pan(ui, viewport, &bg_resp, state);

    let active_drag_owned = compute_active_drag(state, pointer_world);
    let active_drag_pos = active_drag_owned.as_ref().map(|(id, p)| (id.as_str(), *p));
    let branch_colors = build_branch_color_map(doc);

    paint_all_edges(
        ui, &painter, viewport, state, layout, &branch_colors,
        selected_node, link_source, pointer_pos, active_drag_pos, locale, actions,
    );

    let finished_drag = render_all_node_cards(
        ui, &painter, viewport, doc, layout, &branch_colors,
        selected_node, link_source, state, pointer_world, active_drag_pos, locale, actions,
    );

    finalize_node_drag(ui, finished_drag, state, pointer_world, actions);

    // 空白画布点击：若正处于待确认目标浮条态，关闭目标草稿
    if bg_resp.clicked_by(PointerButton::Primary) && state.pending_link_target.is_some() {
        state.pending_link_target = None;
        state.link_label_draft.clear();
    }

    render_canvas_overlays(
        ui,
        &painter,
        viewport,
        doc,
        layout,
        layout_mode,
        selected_node,
        link_source,
        state,
        locale,
        actions,
    );
}

fn prepare_canvas_viewport(
    ui: &mut Ui,
    layout: &GraphLayout,
    link_source: Option<&str>,
    state: &mut CanvasState,
    actions: &mut Vec<AppAction>,
) -> (Rect, egui::Response, Painter) {
    // 非连线模式下自动清理残留连线草稿
    if link_source.is_none() && state.pending_link_target.is_some() {
        state.pending_link_target = None;
        state.link_label_draft.clear();
    }

    let available = ui.available_size().max(vec2(1.0, 1.0));
    let (viewport, bg_resp) = ui.allocate_exact_size(available, Sense::click_and_drag());
    if state.needs_fit {
        state.fit_to_layout(layout, viewport);
    }

    let painter = ui.painter_at(viewport);
    painter.rect_filled(viewport, Rounding::ZERO, colors::BG_CANVAS);
    paint_dot_grid(&painter, viewport, state);

    // Esc 退出连线模式
    if link_source.is_some() && ui.input(|i| i.key_pressed(Key::Escape)) {
        state.pending_link_target = None;
        state.link_label_draft.clear();
        actions.push(AppAction::CancelLinkMode);
    }

    (viewport, bg_resp, painter)
}

fn compute_active_drag(
    state: &CanvasState,
    pointer_world: Option<[f32; 2]>,
) -> Option<(String, [f32; 2])> {
    match (state.dragging_node.as_ref(), pointer_world) {
        (Some(drag_id), Some(pw)) => Some((
            drag_id.clone(),
            [
                pw[0] - state.drag_world_offset[0],
                pw[1] - state.drag_world_offset[1],
            ],
        )),
        _ => None,
    }
}

#[allow(clippy::too_many_arguments)]
fn paint_all_edges(
    ui: &mut Ui,
    painter: &Painter,
    viewport: Rect,
    state: &CanvasState,
    layout: &GraphLayout,
    branch_colors: &HashMap<String, Color32>,
    selected_node: Option<&str>,
    link_source: Option<&str>,
    pointer_pos: Option<Pos2>,
    active_drag_pos: Option<(&str, [f32; 2])>,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    // 1. 绘制平滑三次贝塞尔树边与端口圆点
    for edge in &layout.tree_edges {
        let edge_branch_color = branch_color_for(branch_colors, &edge.to);
        paint_tree_edge(
            painter,
            viewport,
            state,
            layout,
            edge,
            edge_branch_color,
            selected_node,
            active_drag_pos,
        );
    }

    // 2. 绘制跨枝语义连线与中点标签胶囊
    for edge in &layout.cross_edges {
        paint_cross_edge_and_label(
            ui,
            painter,
            viewport,
            state,
            layout,
            edge,
            active_drag_pos,
            locale,
            actions,
        );
    }

    // 3. 连线模式下绘制实时暖琥珀引导线
    if let Some(src_id) = link_source {
        paint_active_linking_guide(
            painter,
            viewport,
            state,
            layout,
            src_id,
            pointer_pos,
            active_drag_pos,
        );
    }
}

fn paint_active_linking_guide(
    painter: &Painter,
    viewport: Rect,
    state: &CanvasState,
    layout: &GraphLayout,
    src_id: &str,
    pointer_pos: Option<Pos2>,
    active_drag_pos: Option<(&str, [f32; 2])>,
) {
    let Some(src_placement) = layout.placements.get(src_id) else {
        return;
    };
    let src_pos = effective_node_pos(src_placement, active_drag_pos);
    let src_center = world_to_screen(
        viewport,
        state,
        [
            src_pos[0] + src_placement.size[0] * 0.5,
            src_pos[1] + src_placement.size[1] * 0.5,
        ],
    );
    let target_screen = state
        .pending_link_target
        .as_deref()
        .and_then(|tid| layout.placements.get(tid))
        .map(|tp| {
            let tpos = effective_node_pos(tp, active_drag_pos);
            world_to_screen(
                viewport,
                state,
                [tpos[0] + tp.size[0] * 0.5, tpos[1] + tp.size[1] * 0.5],
            )
        })
        .or(pointer_pos);

    if let Some(dst_screen) = target_screen {
        paint_linking_guide(painter, src_center, dst_screen, state.zoom);
    }
}

#[allow(clippy::too_many_arguments)]
fn render_all_node_cards(
    ui: &mut Ui,
    painter: &Painter,
    viewport: Rect,
    doc: &GraphDoc,
    layout: &GraphLayout,
    branch_colors: &HashMap<String, Color32>,
    selected_node: Option<&str>,
    link_source: Option<&str>,
    state: &mut CanvasState,
    pointer_world: Option<[f32; 2]>,
    active_drag_pos: Option<(&str, [f32; 2])>,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) -> Option<(String, [f32; 2])> {
    let mut finished_drag: Option<(String, [f32; 2])> = None;
    for (node_id, placement) in &layout.placements {
        let Some(node) = doc.nodes.get(node_id) else {
            continue;
        };
        let node_branch_color = branch_color_for(branch_colors, node_id);
        render_node_card(
            ui,
            painter,
            viewport,
            doc,
            node,
            placement,
            node_branch_color,
            selected_node,
            link_source,
            state,
            pointer_world,
            active_drag_pos,
            &mut finished_drag,
            locale,
            actions,
        );
    }
    finished_drag
}

fn finalize_node_drag(
    ui: &Ui,
    finished_drag: Option<(String, [f32; 2])>,
    state: &mut CanvasState,
    pointer_world: Option<[f32; 2]>,
    actions: &mut Vec<AppAction>,
) {
    if let Some((drag_id, final_pos)) = finished_drag {
        actions.push(AppAction::SetNodePositionOverride {
            node_id: drag_id,
            pos: final_pos,
        });
        state.dragging_node = None;
    } else if state.dragging_node.is_some() && !ui.input(|i| i.pointer.primary_down()) {
        if let (Some(drag_id), Some(pw)) = (state.dragging_node.take(), pointer_world) {
            actions.push(AppAction::SetNodePositionOverride {
                node_id: drag_id,
                pos: [
                    pw[0] - state.drag_world_offset[0],
                    pw[1] - state.drag_world_offset[1],
                ],
            });
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn render_canvas_overlays(
    ui: &mut Ui,
    painter: &Painter,
    viewport: Rect,
    doc: &GraphDoc,
    layout: &GraphLayout,
    layout_mode: LayoutMode,
    selected_node: Option<&str>,
    link_source: Option<&str>,
    state: &mut CanvasState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    // 空图谱引导提示
    if layout.placements.is_empty() {
        painter.text(
            viewport.center(),
            Align2::CENTER_CENTER,
            s.canvas_empty_hint,
            FontId::proportional(14.0),
            colors::TEXT_MUTED,
        );
    }

    // 连线模式顶栏提示与内联标签确认浮条
    if let Some(src_id) = link_source {
        render_link_mode_banner(ui, viewport, doc, src_id, state, locale, actions);
        if let Some(target_id) = state.pending_link_target.clone() {
            render_link_confirm_popover(
                ui,
                viewport,
                doc,
                layout,
                src_id,
                &target_id,
                state,
                locale,
                actions,
            );
        }
    }

    // 左下角悬浮图谱模式与连线控制条（Floating Left Canvas HUD）
    render_canvas_left_hud(
        ui,
        viewport,
        doc,
        layout_mode,
        selected_node,
        link_source,
        locale,
        actions,
    );

    // 右下角悬浮画布控制条（Floating Canvas HUD）
    render_canvas_hud(ui, viewport, state, locale, actions);
}

/// 构建节点 ID -> 分支语义色映射表：
/// 根节点采用 `NODE_ACTIVE_TOPIC`，根节点的直接子节点按顺序对应 `branch_color(0, 1, 2...)`，
/// 各一级分支下的所有后代节点继承同一分支色。
fn build_branch_color_map(doc: &GraphDoc) -> HashMap<String, Color32> {
    let mut map = HashMap::with_capacity(doc.nodes.len());
    map.insert(doc.root_id.clone(), colors::NODE_ACTIVE_TOPIC);

    let Some(root) = doc.nodes.get(&doc.root_id) else {
        return map;
    };

    let mut visited = HashSet::with_capacity(doc.nodes.len());
    visited.insert(doc.root_id.as_str());

    for (branch_idx, child_id) in root.children.iter().enumerate() {
        let color = colors::branch_color(branch_idx);
        let mut stack = vec![child_id.as_str()];
        while let Some(curr_id) = stack.pop() {
            if !visited.insert(curr_id) {
                continue;
            }
            map.insert(curr_id.to_string(), color);
            if let Some(node) = doc.nodes.get(curr_id) {
                for next in &node.children {
                    stack.push(next.as_str());
                }
            }
        }
    }

    map
}

#[inline]
fn branch_color_for(map: &HashMap<String, Color32>, node_id: &str) -> Color32 {
    map.get(node_id).copied().unwrap_or(colors::NODE_ACTIVE_TOPIC)
}
