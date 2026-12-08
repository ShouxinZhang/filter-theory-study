use std::collections::{HashMap, HashSet};

use egui::{
    pos2, vec2, Align2, Area, Color32, CursorIcon, FontId, Frame, Id, Key, Margin, Order, Painter,
    PointerButton, Pos2, Rect, Rounding, Sense, Shape, Stroke, TextEdit, Ui, Vec2,
};

use crate::layout::{CrossEdgeCurve, GraphLayout, NodePlacement, TreeEdge};
use crate::model::{GraphDoc, GraphNode, NodeKind};
use crate::ui::i18n::{fmt_canvas_link_banner, strings, Locale};
use crate::ui::icons::{paint_icon, Icon};
use crate::ui::tokens::{colors, radii, spacing};
use crate::ui::views::AppAction;

const ZOOM_MIN: f32 = 0.35;
const ZOOM_MAX: f32 = 2.20;
const FIT_ZOOM_MAX: f32 = 1.35;
const BASE_GRID_STEP: f32 = 28.0;
const TREE_BEZIER_SEGMENTS: usize = 24;
const CROSS_BEZIER_SEGMENTS: usize = 32;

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
    selected_node: Option<&str>,
    link_source: Option<&str>,
    state: &mut CanvasState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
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

    let pointer_pos = ui.input(|i| i.pointer.hover_pos().or_else(|| i.pointer.interact_pos()));
    let pointer_world = pointer_pos.map(|p| screen_to_world(viewport, state, p));

    // 处理缩放与画布平移
    handle_zoom_and_pan(ui, viewport, &bg_resp, state);

    // 拖拽预览坐标（单节点跟随，克隆 ID 避免借用冲突）
    let active_drag_owned: Option<(String, [f32; 2])> =
        match (state.dragging_node.as_ref(), pointer_world) {
            (Some(drag_id), Some(pw)) => Some((
                drag_id.clone(),
                [
                    pw[0] - state.drag_world_offset[0],
                    pw[1] - state.drag_world_offset[1],
                ],
            )),
            _ => None,
        };
    let active_drag_pos: Option<(&str, [f32; 2])> =
        active_drag_owned.as_ref().map(|(id, p)| (id.as_str(), *p));

    // 预计算每个节点所属的一级分支语义色（根节点使用 NODE_ACTIVE_TOPIC，直接子节点依次分配色带，后代继承）
    let branch_colors = build_branch_color_map(doc);

    // 1. 绘制平滑三次贝塞尔树边与端口圆点
    for edge in &layout.tree_edges {
        let edge_branch_color = branch_color_for(&branch_colors, &edge.to);
        paint_tree_edge(
            &painter,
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
            &painter,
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
        if let Some(src_placement) = layout.placements.get(src_id) {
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
                paint_linking_guide(&painter, src_center, dst_screen, state.zoom);
            }
        }
    }

    // 4. 绘制节点卡片与交互（含折叠角标、Prompt 回复角标、拖拽覆盖位置）
    let mut finished_drag: Option<(String, [f32; 2])> = None;
    for (node_id, placement) in &layout.placements {
        let Some(node) = doc.nodes.get(node_id) else {
            continue;
        };
        let node_branch_color = branch_color_for(&branch_colors, node_id);
        render_node_card(
            ui,
            &painter,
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

    // 若拖拽中在卡片外部释放左键，兜底提交位置覆盖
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

    // 空白画布点击：若正处于待确认目标浮条态，关闭目标草稿
    if bg_resp.clicked_by(PointerButton::Primary) && state.pending_link_target.is_some() {
        state.pending_link_target = None;
        state.link_label_draft.clear();
    }

    // 5. 空图谱引导提示
    if layout.placements.is_empty() {
        painter.text(
            viewport.center(),
            Align2::CENTER_CENTER,
            s.canvas_empty_hint,
            FontId::proportional(14.0),
            colors::TEXT_MUTED,
        );
    }

    // 6. 连线模式顶栏提示与内联标签确认浮条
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

    // 7. 右下角悬浮画布控制条（Floating Canvas HUD）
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

/// 围绕屏幕锚点平滑更新缩放比例，保持锚点对应的世界坐标不动。
fn zoom_around_screen_point(viewport: Rect, state: &mut CanvasState, anchor: Pos2, target_zoom: f32) {
    let world_before = screen_to_world(viewport, state, anchor);
    let new_zoom = target_zoom.clamp(ZOOM_MIN, ZOOM_MAX);
    if (new_zoom - state.zoom).abs() > 1e-5 {
        state.zoom = new_zoom;
        state.pan[0] = anchor.x - viewport.min.x - world_before[0] * new_zoom;
        state.pan[1] = anchor.y - viewport.min.y - world_before[1] * new_zoom;
    }
}

/// 将世界坐标转换为画布屏幕坐标。
#[inline]
fn world_to_screen(viewport: Rect, state: &CanvasState, world: [f32; 2]) -> Pos2 {
    pos2(
        viewport.min.x + state.pan[0] + world[0] * state.zoom,
        viewport.min.y + state.pan[1] + world[1] * state.zoom,
    )
}

/// 将画布屏幕坐标转换为世界坐标。
#[inline]
fn screen_to_world(viewport: Rect, state: &CanvasState, screen: Pos2) -> [f32; 2] {
    let inv_zoom = 1.0 / state.zoom.max(1e-4);
    [
        (screen.x - viewport.min.x - state.pan[0]) * inv_zoom,
        (screen.y - viewport.min.y - state.pan[1]) * inv_zoom,
    ]
}

/// 获取节点当前帧的有效世界坐标（若正在拖拽该节点则使用实时拖拽坐标）。
#[inline]
fn effective_node_pos(
    placement: &NodePlacement,
    active_drag_pos: Option<(&str, [f32; 2])>,
) -> [f32; 2] {
    if let Some((drag_id, pos)) = active_drag_pos {
        if placement.node_id == drag_id {
            return pos;
        }
    }
    placement.pos
}

/// 绘制随 `pan/zoom` 连续平移缩放的克制点阵背景。
fn paint_dot_grid(painter: &Painter, viewport: Rect, state: &CanvasState) {
    let safe_zoom = if state.zoom.is_finite() {
        state.zoom.max(0.05)
    } else {
        1.0
    };
    let mut step = BASE_GRID_STEP * safe_zoom;
    while step < 14.0 {
        step *= 2.0;
    }
    while step > 72.0 {
        step *= 0.5;
    }

    let offset_x = state.pan[0].rem_euclid(step);
    let offset_y = state.pan[1].rem_euclid(step);
    let radius = (1.15 * state.zoom).clamp(0.8, 1.8);

    let mut y = viewport.min.y + offset_y;
    while y <= viewport.max.y {
        let mut x = viewport.min.x + offset_x;
        while x <= viewport.max.x {
            painter.circle_filled(pos2(x, y), radius, colors::CANVAS_GRID_DOT);
            x += step;
        }
        y += step;
    }
}

/// 处理以指针为中心的平滑滚轮缩放，以及空白左键/中键/右键拖拽平移。
fn handle_zoom_and_pan(
    ui: &mut Ui,
    viewport: Rect,
    bg_resp: &egui::Response,
    state: &mut CanvasState,
) {
    let pointer_pos = ui.input(|i| i.pointer.hover_pos());
    let pointer_on_overlay = pointer_pos.is_some_and(|p| {
        ui.ctx()
            .layer_id_at(p)
            .is_some_and(|layer| layer != bg_resp.layer_id)
    });
    let pointer_in_viewport =
        pointer_pos.is_some_and(|p| viewport.contains(p)) && !pointer_on_overlay;

    // 以指针为中心平滑缩放
    if pointer_in_viewport && state.pending_link_target.is_none() {
        let (scroll_y, pinch_zoom) = ui.input(|i| (i.smooth_scroll_delta.y, i.zoom_delta()));
        let mut factor = pinch_zoom;
        if scroll_y.abs() > 0.01 {
            factor *= (scroll_y * 0.0018).exp();
        }
        if (factor - 1.0).abs() > 1e-4 {
            if let Some(anchor) = pointer_pos {
                zoom_around_screen_point(viewport, state, anchor, state.zoom * factor);
            }
        }
    }

    // 中键/右键全局拖拽平移（画布内任意位置），或空白处左键拖拽平移
    let mid_or_right_pan = pointer_in_viewport
        && state.dragging_node.is_none()
        && ui.input(|i| i.pointer.middle_down() || i.pointer.secondary_down());
    let primary_bg_pan =
        !pointer_on_overlay && state.dragging_node.is_none() && bg_resp.dragged_by(PointerButton::Primary);

    if mid_or_right_pan || primary_bg_pan {
        let delta = ui.input(|i| i.pointer.delta());
        if delta != Vec2::ZERO {
            state.pan[0] += delta.x;
            state.pan[1] += delta.y;
            ui.ctx().set_cursor_icon(CursorIcon::Grabbing);
        }
    }
}

/// 采样三次贝塞尔曲线为折线点列。
fn sample_cubic_bezier(p0: Pos2, c1: Pos2, c2: Pos2, p3: Pos2, segments: usize) -> Vec<Pos2> {
    let segs = segments.max(2);
    let mut pts = Vec::with_capacity(segs + 1);
    for i in 0..=segs {
        let t = i as f32 / segs as f32;
        let u = 1.0 - t;
        let u2 = u * u;
        let t2 = t * t;
        let x = u2 * u * p0.x + 3.0 * u2 * t * c1.x + 3.0 * u * t2 * c2.x + t2 * t * p3.x;
        let y = u2 * u * p0.y + 3.0 * u2 * t * c1.y + 3.0 * u * t2 * c2.y + t2 * t * p3.y;
        pts.push(pos2(x, y));
    }
    pts
}

/// 沿折线绘制等距虚线（状态机递进，避免 `f32` `rem_euclid` 精度停滞死循环）。
fn paint_dashed_polyline(
    painter: &Painter,
    pts: &[Pos2],
    dash_len: f32,
    gap_len: f32,
    stroke: Stroke,
) {
    if pts.len() < 2 {
        return;
    }
    let dash = dash_len.max(2.0);
    let gap = gap_len.max(2.0);
    let mut in_dash = true;
    let mut phase_rem = dash;

    for pair in pts.windows(2) {
        let a = pair[0];
        let b = pair[1];
        let seg_vec = b - a;
        let seg_len = seg_vec.length();
        if !seg_len.is_finite() || seg_len < 1e-3 {
            continue;
        }
        let dir = seg_vec / seg_len;
        let mut cursor = 0.0_f32;

        while cursor < seg_len {
            let remain_in_seg = seg_len - cursor;
            let step = phase_rem.min(remain_in_seg);
            if !step.is_finite() || step <= 1e-4 {
                break;
            }
            if in_dash {
                let p_start = a + dir * cursor;
                let p_end = a + dir * (cursor + step);
                painter.line_segment([p_start, p_end], stroke);
            }
            cursor += step;
            phase_rem -= step;
            if phase_rem <= 1e-4 {
                in_dash = !in_dash;
                phase_rem = if in_dash { dash } else { gap };
            }
        }
    }
}

/// 在曲线终点绘制实心小箭头。
fn paint_arrowhead(
    painter: &Painter,
    tip: Pos2,
    tangent: Vec2,
    size: f32,
    color: egui::Color32,
) {
    let len = tangent.length();
    if len < 1e-3 {
        return;
    }
    let dir = tangent / len;
    let perp = vec2(-dir.y, dir.x);
    let base = tip - dir * size;
    let half_w = size * 0.48;
    let tri = vec![tip, base + perp * half_w, base - perp * half_w];
    painter.add(Shape::convex_polygon(tri, color, Stroke::NONE));
}

/// 绘制平滑三次贝塞尔树边（克制分支着色 + 选中柔光 + 3px 端口圆点）。
#[allow(clippy::too_many_arguments)]
fn paint_tree_edge(
    painter: &Painter,
    viewport: Rect,
    state: &CanvasState,
    layout: &GraphLayout,
    edge: &TreeEdge,
    branch_color: Color32,
    selected_node: Option<&str>,
    active_drag_pos: Option<(&str, [f32; 2])>,
) {
    let from_delta = drag_delta_for_node(&edge.from, layout, active_drag_pos);
    let to_delta = drag_delta_for_node(&edge.to, layout, active_drag_pos);

    let p0 = world_to_screen(viewport, state, add_vec2(edge.p0, from_delta));
    let c1 = world_to_screen(viewport, state, add_vec2(edge.c1, from_delta));
    let c2 = world_to_screen(viewport, state, add_vec2(edge.c2, to_delta));
    let p3 = world_to_screen(viewport, state, add_vec2(edge.p3, to_delta));

    let edge_bounds = Rect::from_points(&[p0, c1, c2, p3]);
    if !edge_bounds.expand(24.0).intersects(viewport) {
        return;
    }

    let pts = sample_cubic_bezier(p0, c1, c2, p3, TREE_BEZIER_SEGMENTS);
    let is_highlighted = selected_node == Some(edge.from.as_str())
        || selected_node == Some(edge.to.as_str());

    if is_highlighted {
        let glow_w = (4.4 * state.zoom).clamp(2.2, 7.2);
        painter.add(Shape::line(
            pts.clone(),
            Stroke::new(glow_w, colors::with_alpha(branch_color, 0x2A)),
        ));
        let width = (1.9 * state.zoom).clamp(1.2, 3.6);
        painter.add(Shape::line(
            pts,
            Stroke::new(width, colors::with_alpha(branch_color, 0xE6)),
        ));
    } else {
        let base_w = (1.45 * state.zoom).clamp(0.9, 2.8);
        // 极克制分支色与深灰蓝骨架叠合，保持暗黑画布通透层次
        painter.add(Shape::line(pts.clone(), Stroke::new(base_w, colors::TREE_EDGE)));
        painter.add(Shape::line(
            pts,
            Stroke::new(base_w, colors::with_alpha(branch_color, 0x4C)),
        ));
    }

    // 起点 / 终点 3px 精致端口圆点
    let port_r = (3.0 * state.zoom).clamp(1.8, 4.4);
    let port_stroke_w = (1.0 * state.zoom).clamp(0.75, 1.5);
    let (port_fill, port_stroke) = if is_highlighted {
        (branch_color, colors::BG_CANVAS)
    } else {
        (colors::PORT_DOT_FILL, colors::with_alpha(branch_color, 0x88))
    };

    for pt in [p0, p3] {
        painter.circle_filled(pt, port_r, port_fill);
        painter.circle_stroke(pt, port_r, Stroke::new(port_stroke_w, port_stroke));
    }
}

/// 绘制跨枝语义连线（暖琥珀虚线 + 柔光 + 箭头）与中点可删除标签胶囊。
#[allow(clippy::too_many_arguments)]
fn paint_cross_edge_and_label(
    ui: &mut Ui,
    painter: &Painter,
    viewport: Rect,
    state: &CanvasState,
    layout: &GraphLayout,
    edge: &CrossEdgeCurve,
    active_drag_pos: Option<(&str, [f32; 2])>,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    let from_delta = drag_delta_for_node(&edge.from, layout, active_drag_pos);
    let to_delta = drag_delta_for_node(&edge.to, layout, active_drag_pos);
    let mid_delta = [
        (from_delta[0] + to_delta[0]) * 0.5,
        (from_delta[1] + to_delta[1]) * 0.5,
    ];

    let p0 = world_to_screen(viewport, state, add_vec2(edge.p0, from_delta));
    let c1 = world_to_screen(viewport, state, add_vec2(edge.c1, from_delta));
    let c2 = world_to_screen(viewport, state, add_vec2(edge.c2, to_delta));
    let p3 = world_to_screen(viewport, state, add_vec2(edge.p3, to_delta));
    let mid = world_to_screen(viewport, state, add_vec2(edge.mid, mid_delta));

    let edge_bounds = Rect::from_points(&[p0, c1, c2, p3, mid]);
    if !edge_bounds.expand(80.0).intersects(viewport) {
        return;
    }

    let pts = sample_cubic_bezier(p0, c1, c2, p3, CROSS_BEZIER_SEGMENTS);

    // 柔光底线
    let glow_w = (4.5 * state.zoom).clamp(2.2, 8.0);
    painter.add(Shape::line(
        pts.clone(),
        Stroke::new(glow_w, colors::with_alpha(colors::CROSS_LINK, 0x24)),
    ));

    // 暖琥珀虚线主曲线
    let stroke_w = (1.6 * state.zoom).clamp(1.0, 3.2);
    paint_dashed_polyline(
        painter,
        &pts,
        7.0 * state.zoom,
        4.5 * state.zoom,
        Stroke::new(stroke_w, colors::CROSS_LINK),
    );

    // 终点小箭头
    let tangent = if (p3 - c2).length_sq() > 1e-2 {
        p3 - c2
    } else {
        p3 - p0
    };
    paint_arrowhead(
        painter,
        p3,
        tangent,
        (9.0 * state.zoom).clamp(6.0, 14.0),
        colors::CROSS_LINK,
    );

    // 中点标签胶囊 + 右侧删除按钮
    let label_raw = if edge.label.trim().is_empty() {
        s.canvas_default_link_label.to_string()
    } else {
        truncate_chars(edge.label.trim(), 18)
    };
    let font_size = (11.0 * state.zoom).clamp(9.0, 15.0);
    let font_id = FontId::proportional(font_size);
    let galley = painter.layout_no_wrap(label_raw, font_id, colors::CROSS_LINK);

    let pad_x = (8.0 * state.zoom).clamp(5.0, 11.0);
    let pad_y = (3.5 * state.zoom).clamp(2.5, 5.5);
    let close_size = (12.0 * state.zoom).clamp(9.0, 15.0);
    let gap = (5.0 * state.zoom).clamp(3.0, 7.0);

    let pill_w = pad_x + galley.size().x + gap + close_size + pad_x * 0.8;
    let pill_h = (galley.size().y.max(close_size) + pad_y * 2.0).max(18.0);
    let pill_rect = Rect::from_center_size(mid, vec2(pill_w, pill_h));

    let pill_id = Id::new(("cross_link_pill", &edge.link_id));
    let pill_resp = ui.interact(pill_rect, pill_id, Sense::click());

    let close_rect = Rect::from_center_size(
        pos2(pill_rect.right() - pad_x * 0.8 - close_size * 0.5, mid.y),
        Vec2::splat(close_size + 4.0),
    );
    let close_id = Id::new(("cross_link_del", &edge.link_id));
    let close_resp = ui.interact(close_rect, close_id, Sense::click());

    let pill_rounding = Rounding::same(radii::PILL);
    painter.rect_filled(pill_rect, pill_rounding, colors::BG_ELEVATED);
    painter.rect_filled(pill_rect, pill_rounding, colors::CROSS_LINK_BG);
    let border_color = if close_resp.hovered() {
        colors::DANGER
    } else if pill_resp.hovered() {
        colors::CROSS_LINK
    } else {
        colors::with_alpha(colors::CROSS_LINK, 0x9E)
    };
    painter.rect_stroke(pill_rect, pill_rounding, Stroke::new(1.0, border_color));

    let text_pos = pos2(pill_rect.left() + pad_x, mid.y - galley.size().y * 0.5);
    painter.galley(text_pos, galley, colors::CROSS_LINK);

    let icon_rect = Rect::from_center_size(close_rect.center(), Vec2::splat(close_size * 0.85));
    let close_color = if close_resp.hovered() {
        colors::DANGER
    } else {
        colors::with_alpha(colors::CROSS_LINK, 0xCC)
    };
    paint_icon(painter, icon_rect, Icon::Close, close_color);

    if close_resp.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    let delete_clicked =
        close_resp.clicked_by(PointerButton::Primary) || pill_resp.clicked_by(PointerButton::Secondary);
    if delete_clicked {
        actions.push(AppAction::RemoveCrossLink(edge.link_id.clone()));
    }
    close_resp.on_hover_text(s.canvas_delete_link_tip);
    pill_resp.on_hover_text(s.canvas_delete_link_pill_tip);
}

/// 连线模式下的实时暖琥珀引导线。
fn paint_linking_guide(painter: &Painter, from: Pos2, to: Pos2, zoom: f32) {
    let delta = to - from;
    let dist = delta.length().max(1.0);
    let normal = vec2(-delta.y / dist, delta.x / dist);
    let arc = (dist * 0.14).clamp(18.0, 80.0);
    let c1 = from + delta * 0.30 + normal * arc;
    let c2 = from + delta * 0.70 + normal * arc;

    let pts = sample_cubic_bezier(from, c1, c2, to, 24);
    painter.add(Shape::line(
        pts.clone(),
        Stroke::new(
            (4.0 * zoom).clamp(2.0, 6.0),
            colors::with_alpha(colors::CROSS_LINK, 0x26),
        ),
    ));
    paint_dashed_polyline(
        painter,
        &pts,
        7.0,
        5.0,
        Stroke::new((1.8 * zoom).clamp(1.2, 3.0), colors::CROSS_LINK),
    );
    paint_arrowhead(painter, to, to - c2, (10.0 * zoom).clamp(7.0, 14.0), colors::CROSS_LINK);
}

/// 渲染单个节点卡片（Topic 圆角卡片 / Prompt 暗卡片）及全部节点内交互。
#[allow(clippy::too_many_arguments)]
fn render_node_card(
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
    let s = strings(locale);
    let world_pos = effective_node_pos(placement, active_drag_pos);
    let top_left = world_to_screen(viewport, state, world_pos);
    let size = vec2(placement.size[0] * state.zoom, placement.size[1] * state.zoom);
    let card_rect = Rect::from_min_size(top_left, size);

    if !card_rect.expand(48.0).intersects(viewport) {
        return;
    }

    let is_selected = selected_node == Some(node.id.as_str());
    let is_active_topic = node.kind == NodeKind::Topic && doc.active_topic_id == node.id;
    let is_link_source = link_source == Some(node.id.as_str());
    let is_pending_target = state.pending_link_target.as_deref() == Some(node.id.as_str());
    let has_children = !node.children.is_empty();

    // 预先计算内部子按钮矩形（避免主卡片吞掉点击与拖拽，且避开折叠角标）
    let collapse_btn_rect = if has_children {
        let badge_h = (18.0 * state.zoom).clamp(14.0, 26.0);
        let badge_w = if node.collapsed {
            let hidden = placement.hidden_descendants.max(node.children.len());
            let digits = hidden.to_string().len() as f32;
            ((16.0 + digits * 6.5) * state.zoom).clamp(22.0, 44.0)
        } else {
            badge_h
        };
        Some(Rect::from_center_size(
            pos2(card_rect.right(), card_rect.center().y),
            vec2(badge_w, badge_h),
        ))
    } else {
        None
    };

    let reply_btn_rect = if node.kind == NodeKind::Prompt {
        let max_btn = (card_rect.height() * 0.66).clamp(14.0, 28.0);
        let btn_side = (card_rect.height() * 0.60).clamp(14.0, max_btn);
        let pad_r = (8.0 * state.zoom).clamp(4.0, 12.0);
        let collapse_clearance = collapse_btn_rect.map_or(0.0, |r| r.width() * 0.5 + 4.0);
        Some(Rect::from_center_size(
            pos2(
                card_rect.right() - pad_r - collapse_clearance - btn_side * 0.5,
                card_rect.center().y,
            ),
            Vec2::splat(btn_side),
        ))
    } else {
        None
    };

    // 注册主卡片交互
    let card_id = Id::new(("graph_node_card", &node.id));
    let card_resp = ui.interact(card_rect, card_id, Sense::click_and_drag());

    // 注册子按钮交互（后注册优先捕获事件）
    let reply_resp = reply_btn_rect.map(|r| {
        ui.interact(r, Id::new(("node_reply_btn", &node.id)), Sense::click())
    });
    let collapse_resp = collapse_btn_rect.map(|r| {
        ui.interact(r, Id::new(("node_collapse_btn", &node.id)), Sense::click())
    });

    let sub_btn_clicked = reply_resp.as_ref().is_some_and(|r| r.clicked())
        || collapse_resp.as_ref().is_some_and(|r| r.clicked());
    let pointer_on_sub_btn = ui.input(|i| i.pointer.interact_pos()).is_some_and(|p| {
        reply_btn_rect.is_some_and(|r| r.contains(p))
            || collapse_btn_rect.is_some_and(|r| r.contains(p))
    });

    // 绘制节点主体外观
    let hovered = card_resp.hovered() && !pointer_on_sub_btn;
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
                is_link_source || is_pending_target,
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
                is_link_source || is_pending_target,
                hovered,
                reply_btn_rect,
                reply_resp.as_ref().is_some_and(|r| r.hovered()),
                s.canvas_empty_input,
            );
        }
    }

    // 绘制折叠/展开角标
    if let (Some(btn_rect), Some(btn_resp)) = (collapse_btn_rect, collapse_resp.as_ref()) {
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

    // 交互反馈：光标样式
    if hovered {
        if state.dragging_node.as_deref() == Some(node.id.as_str()) {
            ui.ctx().set_cursor_icon(CursorIcon::Grabbing);
        } else if link_source.is_some() {
            ui.ctx().set_cursor_icon(CursorIcon::Crosshair);
        } else {
            ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
        }
    }

    // 子按钮事件派发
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

    // 主卡片点击与拖拽逻辑
    if !sub_btn_clicked {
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
}

/// 绘制精致顶部 1px 玻璃微高光线（自动避让左右圆角）。
fn paint_top_highlight(painter: &Painter, rect: Rect, radius: f32) {
    let inset_x = (radius * 0.85).min(rect.width() * 0.35);
    let x0 = rect.left() + inset_x;
    let x1 = rect.right() - inset_x;
    if x1 > x0 + 2.0 {
        let y = rect.top() + 1.0;
        painter.line_segment([pos2(x0, y), pos2(x1, y)], Stroke::new(1.0, colors::TOP_HIGHLIGHT));
    }
}

/// 绘制 Topic 主题圆角卡片（柔和阴影 + 顶边微高光 + 左侧分支色条与微发光图标底板 + 外圈光晕）。
#[allow(clippy::too_many_arguments)]
fn paint_topic_card(
    painter: &Painter,
    rect: Rect,
    node: &GraphNode,
    branch_color: Color32,
    zoom: f32,
    is_selected: bool,
    is_active_topic: bool,
    is_link_highlight: bool,
    hovered: bool,
    has_children: bool,
    unnamed_fallback: &str,
) {
    let radius = (radii::LG * zoom).clamp(6.0, 18.0);
    let rounding = Rounding::same(radius);

    // 1. 柔和底阴影
    let shadow_offset = vec2(0.0, (3.0 * zoom).clamp(1.5, 6.0));
    painter.rect_filled(rect.translate(shadow_offset), rounding, colors::CARD_SHADOW);

    // 2. 选中 / 活跃 / 连线态柔和外圈扩散光晕（双层低透明描边）
    let glow_accent = if is_link_highlight {
        Some(colors::CROSS_LINK)
    } else if is_selected || is_active_topic {
        Some(branch_color)
    } else {
        None
    };
    if let Some(accent) = glow_accent {
        let outer_expand = (4.2 * zoom).clamp(2.2, 6.5);
        let inner_expand = (2.0 * zoom).clamp(1.1, 3.2);
        let (outer_alpha, inner_alpha) = if is_selected || is_link_highlight {
            (0x22, 0x48)
        } else {
            (0x18, 0x34)
        };
        painter.rect_stroke(
            rect.expand(outer_expand),
            Rounding::same(radius + outer_expand * 0.6),
            Stroke::new((1.6 * zoom).clamp(1.0, 2.4), colors::with_alpha(accent, outer_alpha)),
        );
        painter.rect_stroke(
            rect.expand(inner_expand),
            Rounding::same(radius + inner_expand * 0.5),
            Stroke::new((1.2 * zoom).clamp(0.9, 2.0), colors::with_alpha(accent, inner_alpha)),
        );
    }

    // 3. 卡片底板 + 活跃态极淡分支色染层 + 顶部 1px 微高光
    let bg = if hovered {
        colors::BG_HOVER
    } else {
        colors::NODE_TOPIC_BG
    };
    painter.rect_filled(rect, rounding, bg);

    if is_active_topic {
        painter.rect_filled(rect, rounding, colors::with_alpha(branch_color, 0x18));
    }

    paint_top_highlight(painter, rect, radius);

    // 4. 卡片精致边框
    let (stroke_w, stroke_color) = if is_link_highlight {
        (1.8, colors::CROSS_LINK)
    } else if is_selected {
        (1.6, colors::NODE_SELECTED_BORDER)
    } else if is_active_topic {
        (1.3, colors::with_alpha(branch_color, 0xCC))
    } else if hovered {
        (1.1, colors::with_alpha(branch_color, 0x88))
    } else {
        (1.0, colors::NODE_TOPIC_BORDER)
    };
    painter.rect_stroke(rect, rounding, Stroke::new(stroke_w, stroke_color));

    // 5. 左侧 3px 竖向分支色条
    let bar_x = rect.left() + (6.0 * zoom).clamp(3.5, 9.0);
    let bar_w = (3.0 * zoom).clamp(2.0, 4.0);
    let bar_max_h = (rect.height() - 6.0).max(6.0);
    let bar_h = (rect.height() * 0.54).clamp(6.0, bar_max_h);
    let bar_rect = Rect::from_center_size(pos2(bar_x + bar_w * 0.5, rect.center().y), vec2(bar_w, bar_h));
    let bar_alpha = if is_active_topic || is_selected || hovered {
        0xFF
    } else {
        0xCC
    };
    painter.rect_filled(
        bar_rect,
        Rounding::same(radii::PILL),
        colors::with_alpha(branch_color, bar_alpha),
    );

    // 6. 微发光分支色图标底板 + Branch 矢量图标
    let icon_gap = (7.0 * zoom).clamp(4.0, 10.0);
    let icon_box_max = (rect.height() * 0.72).max(10.0);
    let icon_box_size = (21.0 * zoom).clamp(10.0, icon_box_max);
    let icon_box_rect = Rect::from_center_size(
        pos2(bar_rect.right() + icon_gap + icon_box_size * 0.5, rect.center().y),
        Vec2::splat(icon_box_size),
    );
    let icon_box_rounding = Rounding::same((radii::SM * zoom).clamp(3.0, 8.0));
    painter.rect_filled(
        icon_box_rect,
        icon_box_rounding,
        colors::with_alpha(branch_color, 0x22),
    );
    painter.rect_stroke(
        icon_box_rect,
        icon_box_rounding,
        Stroke::new(0.8, colors::with_alpha(branch_color, 0x4C)),
    );
    let icon_inner = icon_box_rect.shrink((icon_box_size * 0.20).max(1.5));
    paint_icon(painter, icon_inner, Icon::Branch, branch_color);

    // 7. 右侧活跃主题双层呼吸圆点 / 非活跃微弱子节点数标注（避让右侧折叠角标）
    let collapse_clearance = if has_children {
        (13.0 * zoom).clamp(8.0, 18.0)
    } else {
        (8.0 * zoom).clamp(5.0, 12.0)
    };
    let mut text_right = rect.right() - collapse_clearance;

    if is_active_topic {
        let outer_r = (5.4 * zoom).clamp(2.8, 7.6);
        let inner_r = (2.6 * zoom).clamp(1.5, 4.0);
        let dot_center = pos2(text_right - outer_r, rect.center().y);
        painter.circle_filled(dot_center, outer_r, colors::with_alpha(branch_color, 0x36));
        painter.circle_filled(dot_center, inner_r, branch_color);
        text_right = dot_center.x - outer_r - (6.0 * zoom).clamp(3.0, 8.0);
    } else if has_children {
        let count_text = node.children.len().to_string();
        let count_font = FontId::monospace((10.0 * zoom).clamp(7.5, 13.5));
        let count_galley = painter.layout_no_wrap(count_text, count_font, colors::TEXT_MUTED);
        let pill_pad_x = (4.5 * zoom).clamp(2.5, 7.0);
        let pill_w = count_galley.size().x + pill_pad_x * 2.0;
        let pill_max_h = (rect.height() * 0.62).max(10.0);
        let pill_h = (count_galley.size().y + 3.0 * zoom).clamp(10.0, pill_max_h);
        let count_rect = Rect::from_center_size(
            pos2(text_right - pill_w * 0.5, rect.center().y),
            vec2(pill_w, pill_h),
        );
        painter.rect_filled(
            count_rect,
            Rounding::same(radii::PILL),
            colors::with_alpha(branch_color, 0x16),
        );
        painter.galley(
            pos2(
                count_rect.center().x - count_galley.size().x * 0.5,
                count_rect.center().y - count_galley.size().y * 0.5,
            ),
            count_galley,
            colors::TEXT_MUTED,
        );
        text_right = count_rect.left() - (6.0 * zoom).clamp(3.0, 8.0);
    }

    // 8. 主题标题单行文字（微偏移加粗质感）
    let text_left = icon_box_rect.right() + (8.0 * zoom).clamp(4.0, 12.0);
    let avail_w = (text_right - text_left).max(12.0);

    let font_size = (13.5 * zoom).clamp(9.0, 20.0);
    let font_id = FontId::proportional(font_size);
    let first_line = first_non_empty_line(&node.title, unnamed_fallback);
    let display = fit_text_to_width(painter, first_line, &font_id, avail_w);

    let galley = painter.layout_no_wrap(display, font_id, colors::TEXT_PRIMARY);
    let text_pos = pos2(text_left, rect.center().y - galley.size().y * 0.5);
    painter.galley(text_pos, galley.clone(), colors::TEXT_PRIMARY);
    painter.galley(pos2(text_pos.x + 0.35, text_pos.y), galley, colors::TEXT_PRIMARY);
}

/// 绘制 Prompt 紧凑单行暗卡片（柔和阴影 + 顶边微高光 + 分支色 p{N} 徽标 + 克制 Reply 角标）。
#[allow(clippy::too_many_arguments)]
fn paint_prompt_card(
    painter: &Painter,
    rect: Rect,
    node: &GraphNode,
    branch_color: Color32,
    zoom: f32,
    is_selected: bool,
    is_link_highlight: bool,
    hovered: bool,
    reply_btn_rect: Option<Rect>,
    reply_hovered: bool,
    empty_fallback: &str,
) {
    let radius = (radii::MD * zoom).clamp(4.0, 14.0);
    let rounding = Rounding::same(radius);

    // 1. 柔和底阴影
    let shadow_offset = vec2(0.0, (2.6 * zoom).clamp(1.2, 5.2));
    painter.rect_filled(rect.translate(shadow_offset), rounding, colors::CARD_SHADOW);

    // 2. 选中 / 连线态柔和外圈光晕
    if is_link_highlight || is_selected {
        let accent = if is_link_highlight {
            colors::CROSS_LINK
        } else {
            branch_color
        };
        let outer_expand = (3.4 * zoom).clamp(1.8, 5.4);
        let inner_expand = (1.6 * zoom).clamp(0.9, 2.6);
        painter.rect_stroke(
            rect.expand(outer_expand),
            Rounding::same(radius + outer_expand * 0.5),
            Stroke::new((1.4 * zoom).clamp(0.9, 2.2), colors::with_alpha(accent, 0x20)),
        );
        painter.rect_stroke(
            rect.expand(inner_expand),
            Rounding::same(radius + inner_expand * 0.4),
            Stroke::new((1.1 * zoom).clamp(0.8, 1.8), colors::with_alpha(accent, 0x42)),
        );
    }

    // 3. 卡片主体底色 + 1px 顶部微高光边 + 精致边框
    let bg = if hovered {
        colors::BG_HOVER
    } else {
        colors::NODE_PROMPT_BG
    };
    painter.rect_filled(rect, rounding, bg);
    paint_top_highlight(painter, rect, radius);

    let (stroke_w, stroke_color) = if is_link_highlight {
        (1.8, colors::CROSS_LINK)
    } else if is_selected {
        (1.6, colors::NODE_SELECTED_BORDER)
    } else if hovered {
        (1.1, colors::with_alpha(branch_color, 0x78))
    } else {
        (1.0, colors::NODE_PROMPT_BORDER)
    };
    painter.rect_stroke(rect, rounding, Stroke::new(stroke_w, stroke_color));

    let pad_x = (10.0 * zoom).clamp(5.0, 16.0);
    let gap = (8.0 * zoom).clamp(4.0, 12.0);

    // 4. 左侧等宽 p{N} 徽标（1px 微边框 + 轻微分支色点缀）
    let badge_label = match node.turn_index {
        Some(n) => format!("p{}", n + 1),
        None => "p?".to_string(),
    };
    let badge_text_color = colors::with_alpha(branch_color, 0xE6);
    let badge_font = FontId::monospace((11.0 * zoom).clamp(8.0, 17.0));
    let badge_galley = painter.layout_no_wrap(badge_label, badge_font, badge_text_color);
    let badge_pad_x = (6.0 * zoom).clamp(3.0, 9.0);
    let max_badge_h = (rect.height() * 0.78).max(10.0);
    let badge_h = (badge_galley.size().y + 4.5 * zoom).clamp(10.0, max_badge_h);
    let badge_w = badge_galley.size().x + badge_pad_x * 2.0;
    let badge_rect = Rect::from_min_size(
        pos2(rect.left() + pad_x, rect.center().y - badge_h * 0.5),
        vec2(badge_w, badge_h),
    );
    let badge_rounding = Rounding::same((radii::SM * zoom).clamp(3.0, 8.0));
    painter.rect_filled(badge_rect, badge_rounding, colors::BG_PILL);
    painter.rect_filled(
        badge_rect,
        badge_rounding,
        colors::with_alpha(branch_color, 0x1A),
    );
    painter.rect_stroke(
        badge_rect,
        badge_rounding,
        Stroke::new(1.0, colors::with_alpha(branch_color, 0x4E)),
    );
    painter.galley(
        pos2(
            badge_rect.center().x - badge_galley.size().x * 0.5,
            badge_rect.center().y - badge_galley.size().y * 0.5,
        ),
        badge_galley,
        badge_text_color,
    );

    // 5. 右侧紧凑 Reply 按钮（静息态克制低调，悬停态清晰亮起）
    let text_right = if let Some(btn_rect) = reply_btn_rect {
        let btn_rounding = Rounding::same((radii::SM * zoom).clamp(3.0, 8.0));
        if reply_hovered {
            painter.rect_filled(btn_rect, btn_rounding, colors::BG_ELEVATED);
            painter.rect_filled(
                btn_rect,
                btn_rounding,
                colors::with_alpha(branch_color, 0x26),
            );
            painter.rect_stroke(btn_rect, btn_rounding, Stroke::new(1.0, branch_color));
            paint_icon(
                painter,
                btn_rect.shrink(btn_rect.width() * 0.22),
                Icon::Reply,
                branch_color,
            );
        } else {
            let quiet_bg = if hovered {
                colors::with_alpha(colors::BG_PILL, 0x90)
            } else {
                colors::with_alpha(colors::BG_PILL, 0x48)
            };
            let quiet_stroke = if hovered {
                colors::with_alpha(colors::DIVIDER, 0xD0)
            } else {
                colors::with_alpha(colors::DIVIDER, 0x70)
            };
            let quiet_icon = if hovered {
                colors::TEXT_SECONDARY
            } else {
                colors::with_alpha(colors::TEXT_MUTED, 0xA8)
            };
            painter.rect_filled(btn_rect, btn_rounding, quiet_bg);
            painter.rect_stroke(btn_rect, btn_rounding, Stroke::new(1.0, quiet_stroke));
            paint_icon(
                painter,
                btn_rect.shrink(btn_rect.width() * 0.22),
                Icon::Reply,
                quiet_icon,
            );
        }
        btn_rect.left() - gap
    } else {
        rect.right() - pad_x
    };

    // 6. 中间单行人类输入首行文字（安全字符截断，绝不显示 Agent 长回复）
    let text_left = badge_rect.right() + gap;
    let avail_w = (text_right - text_left).max(10.0);
    let text_font = FontId::proportional((12.5 * zoom).clamp(8.5, 19.0));
    let first_line = first_non_empty_line(&node.title, empty_fallback);
    let display = fit_text_to_width(painter, first_line, &text_font, avail_w);
    let galley = painter.layout_no_wrap(display, text_font, colors::TEXT_PRIMARY);
    painter.galley(
        pos2(text_left, rect.center().y - galley.size().y * 0.5),
        galley,
        colors::TEXT_PRIMARY,
    );
}

/// 绘制节点边缘折叠/展开角标（展开态实心 `▾`，折叠态 `+N` 隐藏后代数）。
fn paint_collapse_badge(
    painter: &Painter,
    rect: Rect,
    collapsed: bool,
    hidden_count: usize,
    branch_color: Color32,
    zoom: f32,
    hovered: bool,
) {
    let rounding = Rounding::same(radii::PILL);
    painter.rect_filled(rect, rounding, colors::BG_ELEVATED);
    if collapsed {
        painter.rect_filled(rect, rounding, colors::with_alpha(branch_color, 0x26));
    }

    let border = if hovered {
        colors::NODE_SELECTED_BORDER
    } else if collapsed {
        branch_color
    } else {
        colors::NODE_TOPIC_BORDER
    };
    painter.rect_stroke(rect, rounding, Stroke::new(1.0, border));

    if collapsed {
        let label = format!("+{hidden_count}");
        let font = FontId::monospace((10.5 * zoom).clamp(8.5, 15.0));
        painter.text(
            rect.center(),
            Align2::CENTER_CENTER,
            label,
            font,
            colors::TEXT_PRIMARY,
        );
    } else {
        // 矢量绘制实心 `▾` 下三角，规避跨字体缺字
        let c = rect.center();
        let half_w = (3.4 * zoom).clamp(2.5, 5.5);
        let half_h = (2.4 * zoom).clamp(1.8, 4.0);
        let tri = vec![
            pos2(c.x - half_w, c.y - half_h * 0.7),
            pos2(c.x + half_w, c.y - half_h * 0.7),
            pos2(c.x, c.y + half_h),
        ];
        let color = if hovered {
            colors::TEXT_PRIMARY
        } else {
            colors::TEXT_SECONDARY
        };
        painter.add(Shape::convex_polygon(tri, color, Stroke::NONE));
    }
}

/// 连线模式顶部状态提示胶囊。
fn render_link_mode_banner(
    ui: &mut Ui,
    viewport: Rect,
    doc: &GraphDoc,
    src_id: &str,
    state: &mut CanvasState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    let src_title = doc
        .nodes
        .get(src_id)
        .map(|n| truncate_chars(first_non_empty_line(&n.title, src_id), 16))
        .unwrap_or_else(|| src_id.to_string());

    let anchor = pos2(viewport.center().x, viewport.top() + spacing::MD);
    Area::new(Id::new("canvas_link_mode_banner"))
        .order(Order::Foreground)
        .pivot(Align2::CENTER_TOP)
        .fixed_pos(anchor)
        .show(ui.ctx(), |ui| {
            Frame::none()
                .fill(colors::BG_ELEVATED)
                .stroke(Stroke::new(1.0, colors::CROSS_LINK))
                .rounding(Rounding::same(radii::PILL))
                .inner_margin(Margin::symmetric(14.0, 6.0))
                .show(ui, |ui| {
                    ui.horizontal(|ui| {
                        ui.spacing_mut().item_spacing.x = spacing::SM;
                        let (icon_rect, _) =
                            ui.allocate_exact_size(Vec2::splat(14.0), Sense::hover());
                        paint_icon(ui.painter(), icon_rect, Icon::Link, colors::CROSS_LINK);
                        ui.colored_label(
                            colors::TEXT_PRIMARY,
                            fmt_canvas_link_banner(locale, &src_title),
                        );
                        if ui.small_button(s.canvas_cancel).clicked() {
                            state.pending_link_target = None;
                            state.link_label_draft.clear();
                            actions.push(AppAction::CancelLinkMode);
                        }
                    });
                });
        });
}

/// 连线模式下点击目标节点后弹出的紧凑内联短标签确认浮条。
#[allow(clippy::too_many_arguments)]
fn render_link_confirm_popover(
    ui: &mut Ui,
    viewport: Rect,
    doc: &GraphDoc,
    layout: &GraphLayout,
    src_id: &str,
    target_id: &str,
    state: &mut CanvasState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    let anchor = match (layout.placements.get(src_id), layout.placements.get(target_id)) {
        (Some(s), Some(t)) => {
            let mid_world = [
                (s.pos[0] + s.size[0] * 0.5 + t.pos[0] + t.size[0] * 0.5) * 0.5,
                (s.pos[1] + s.size[1] * 0.5 + t.pos[1] + t.size[1] * 0.5) * 0.5,
            ];
            let p = world_to_screen(viewport, state, mid_world);
            pos2(
                p.x.clamp(viewport.left() + 180.0, (viewport.right() - 180.0).max(viewport.left() + 180.0)),
                (p.y - 32.0).clamp(viewport.top() + 58.0, (viewport.bottom() - 56.0).max(viewport.top() + 58.0)),
            )
        }
        _ => viewport.center(),
    };

    let target_title = doc
        .nodes
        .get(target_id)
        .map(|n| truncate_chars(first_non_empty_line(&n.title, target_id), 14))
        .unwrap_or_else(|| target_id.to_string());

    Area::new(Id::new("canvas_link_confirm_popover"))
        .order(Order::Foreground)
        .pivot(Align2::CENTER_CENTER)
        .fixed_pos(anchor)
        .show(ui.ctx(), |ui| {
            Frame::none()
                .fill(colors::BG_ELEVATED)
                .stroke(Stroke::new(1.2, colors::CROSS_LINK))
                .rounding(Rounding::same(radii::MD))
                .inner_margin(Margin::symmetric(10.0, 8.0))
                .show(ui, |ui| {
                    ui.horizontal(|ui| {
                        ui.spacing_mut().item_spacing.x = spacing::XS;
                        ui.colored_label(colors::CROSS_LINK, format!("→ {target_title}"));

                        let edit_resp = ui.add(
                            TextEdit::singleline(&mut state.link_label_draft)
                                .desired_width(156.0)
                                .hint_text(s.canvas_link_label_hint),
                        );
                        if !edit_resp.has_focus() && !ui.input(|i| i.pointer.any_down()) {
                            edit_resp.request_focus();
                        }

                        let enter_commit =
                            edit_resp.lost_focus() && ui.input(|i| i.key_pressed(Key::Enter));

                        let confirm_btn = egui::Button::new(
                            egui::RichText::new(s.canvas_confirm).color(colors::PILL_ACTIVE_FG),
                        )
                        .fill(colors::PILL_ACTIVE_BG)
                        .rounding(Rounding::same(radii::SM));

                        if enter_commit || ui.add(confirm_btn).clicked() {
                            let label = state.link_label_draft.trim().to_string();
                            actions.push(AppAction::CompleteLink {
                                from: src_id.to_string(),
                                to: target_id.to_string(),
                                label,
                            });
                            state.pending_link_target = None;
                            state.link_label_draft.clear();
                        }

                        if ui.small_button("×").clicked() {
                            state.pending_link_target = None;
                            state.link_label_draft.clear();
                            actions.push(AppAction::CancelLinkMode);
                        }
                    });
                });
        });
}

/// 画布右下角悬浮控制条（Floating Canvas HUD）：缩放 `- / N% / +`、适应画布、重置位置。
fn render_canvas_hud(
    ui: &mut Ui,
    viewport: Rect,
    state: &mut CanvasState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    if viewport.width() < 120.0 || viewport.height() < 60.0 {
        return;
    }

    let anchor = pos2(viewport.right() - 14.0, viewport.bottom() - 14.0);
    let shadow = egui::epaint::Shadow {
        offset: vec2(0.0, 4.0),
        blur: 14.0,
        spread: 0.0,
        color: colors::CARD_SHADOW,
    };

    Area::new(Id::new("canvas_floating_hud"))
        .order(Order::Foreground)
        .pivot(Align2::RIGHT_BOTTOM)
        .fixed_pos(anchor)
        .interactable(true)
        .show(ui.ctx(), |ui| {
            Frame::none()
                .fill(colors::with_alpha(colors::TOOLBAR_GROUP_BG, 0xEC))
                .stroke(Stroke::new(1.0, colors::DIVIDER))
                .rounding(Rounding::same(radii::PILL))
                .shadow(shadow)
                .inner_margin(Margin::symmetric(7.0, 4.0))
                .show(ui, |ui| {
                    ui.horizontal(|ui| {
                        ui.spacing_mut().item_spacing.x = 2.0;

                        // 缩小 `-`
                        let zoom_out_resp = hud_minus_button(ui, s.canvas_hud_zoom_out_tip);
                        if zoom_out_resp.clicked() {
                            zoom_around_screen_point(
                                viewport,
                                state,
                                viewport.center(),
                                state.zoom / 1.18,
                            );
                        }

                        // 当前缩放百分比（点击复原 100%）
                        let pct_label = format!("{}%", (state.zoom * 100.0).round() as i32);
                        let (pct_rect, pct_resp) =
                            ui.allocate_exact_size(vec2(44.0, 24.0), Sense::click());
                        if pct_resp.hovered() {
                            ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
                            let fill = if pct_resp.is_pointer_button_down_on() {
                                colors::BG_PRESS
                            } else {
                                colors::BG_HOVER
                            };
                            ui.painter()
                                .rect_filled(pct_rect, Rounding::same(radii::SM), fill);
                        }
                        let pct_color = if (state.zoom - 1.0).abs() < 0.015 {
                            colors::TEXT_SECONDARY
                        } else {
                            colors::TEXT_PRIMARY
                        };
                        ui.painter().text(
                            pct_rect.center(),
                            Align2::CENTER_CENTER,
                            pct_label,
                            FontId::monospace(11.5),
                            pct_color,
                        );
                        if pct_resp.clicked() {
                            zoom_around_screen_point(viewport, state, viewport.center(), 1.0);
                        }
                        pct_resp.on_hover_text(s.canvas_hud_zoom_reset_tip);

                        // 放大 `+`
                        if hud_icon_button(ui, Icon::Plus, s.canvas_hud_zoom_in_tip).clicked() {
                            zoom_around_screen_point(
                                viewport,
                                state,
                                viewport.center(),
                                state.zoom * 1.18,
                            );
                        }

                        // 精致竖向分割线
                        let (sep_rect, _) = ui.allocate_exact_size(vec2(8.0, 24.0), Sense::hover());
                        ui.painter().line_segment(
                            [
                                pos2(sep_rect.center().x, sep_rect.top() + 5.0),
                                pos2(sep_rect.center().x, sep_rect.bottom() - 5.0),
                            ],
                            Stroke::new(1.0, colors::DIVIDER),
                        );

                        // 适应画布
                        if hud_icon_button(ui, Icon::Center, s.canvas_hud_fit_tip).clicked() {
                            actions.push(AppAction::FitCanvas);
                        }

                        // 重置手动位置
                        if hud_icon_button(ui, Icon::Refresh, s.canvas_hud_reset_pos_tip).clicked() {
                            actions.push(AppAction::ResetPositions);
                        }
                    });
                });
        });
}

fn hud_icon_button(ui: &mut Ui, icon: Icon, tooltip: &str) -> egui::Response {
    let (rect, resp) = ui.allocate_exact_size(Vec2::splat(24.0), Sense::click());
    let hovered = resp.hovered();
    if hovered {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
        let fill = if resp.is_pointer_button_down_on() {
            colors::BG_PRESS
        } else {
            colors::BG_HOVER
        };
        ui.painter()
            .rect_filled(rect, Rounding::same(radii::PILL), fill);
    }
    let color = if hovered {
        colors::TEXT_PRIMARY
    } else {
        colors::TEXT_SECONDARY
    };
    paint_icon(ui.painter(), rect.shrink(5.0), icon, color);
    resp.on_hover_text(tooltip)
}

fn hud_minus_button(ui: &mut Ui, tooltip: &str) -> egui::Response {
    let (rect, resp) = ui.allocate_exact_size(Vec2::splat(24.0), Sense::click());
    let hovered = resp.hovered();
    if hovered {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
        let fill = if resp.is_pointer_button_down_on() {
            colors::BG_PRESS
        } else {
            colors::BG_HOVER
        };
        ui.painter()
            .rect_filled(rect, Rounding::same(radii::PILL), fill);
    }
    let color = if hovered {
        colors::TEXT_PRIMARY
    } else {
        colors::TEXT_SECONDARY
    };
    let c = rect.center();
    let half = 4.5;
    ui.painter().line_segment(
        [pos2(c.x - half, c.y), pos2(c.x + half, c.y)],
        Stroke::new(1.5, color),
    );
    resp.on_hover_text(tooltip)
}

/// 若指定节点正在拖拽，返回其相对原布局位置的偏移量。
#[inline]
fn drag_delta_for_node(
    node_id: &str,
    layout: &GraphLayout,
    active_drag_pos: Option<(&str, [f32; 2])>,
) -> [f32; 2] {
    if let Some((drag_id, live_pos)) = active_drag_pos {
        if drag_id == node_id {
            if let Some(p) = layout.placements.get(node_id) {
                return [live_pos[0] - p.pos[0], live_pos[1] - p.pos[1]];
            }
        }
    }
    [0.0, 0.0]
}

#[inline]
fn add_vec2(a: [f32; 2], b: [f32; 2]) -> [f32; 2] {
    [a[0] + b[0], a[1] + b[1]]
}

/// 提取节点标题的首个非空行，确保卡片严格单行展示。
fn first_non_empty_line<'a>(text: &'a str, fallback: &'a str) -> &'a str {
    text.lines()
        .map(str::trim)
        .find(|line| !line.is_empty())
        .unwrap_or(fallback)
}

/// 按 Unicode 字符数安全截断，永不触发 UTF-8 字节边界 panic。
fn truncate_chars(text: &str, max_chars: usize) -> String {
    let mut chars = text.chars();
    let collected: String = chars.by_ref().take(max_chars).collect();
    if chars.next().is_some() {
        format!("{collected}…")
    } else {
        collected
    }
}

/// 按像素宽度安全截断单行文本并补齐省略号。
fn fit_text_to_width(painter: &Painter, text: &str, font_id: &FontId, max_width: f32) -> String {
    if max_width <= 8.0 {
        return String::new();
    }
    let full = painter.layout_no_wrap(text.to_string(), font_id.clone(), colors::TEXT_PRIMARY);
    if full.size().x <= max_width {
        return text.to_string();
    }

    let chars: Vec<char> = text.chars().collect();
    let mut lo = 0usize;
    let mut hi = chars.len();
    while lo < hi {
        let mid = (lo + hi).div_ceil(2);
        let candidate: String = chars[..mid].iter().collect::<String>() + "…";
        let w = painter
            .layout_no_wrap(candidate, font_id.clone(), colors::TEXT_PRIMARY)
            .size()
            .x;
        if w <= max_width {
            lo = mid;
        } else {
            hi = mid - 1;
        }
    }
    if lo == 0 {
        "…".to_string()
    } else {
        chars[..lo].iter().collect::<String>() + "…"
    }
}
