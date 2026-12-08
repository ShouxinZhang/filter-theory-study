use egui::{
    pos2, vec2, Color32, CursorIcon, FontId, Id, Painter, PointerButton, Pos2, Rect, Rounding,
    Sense, Shape, Stroke, Ui, Vec2,
};

use crate::layout::{CrossEdgeCurve, GraphLayout, TreeEdge};
use crate::ui::i18n::{strings, Locale};
use crate::ui::icons::{paint_icon, Icon};
use crate::ui::tokens::{colors, radii};
use crate::ui::views::AppAction;

use super::viewport::{add_vec2, drag_delta_for_node, truncate_chars, world_to_screen};
use super::CanvasState;

const TREE_BEZIER_SEGMENTS: usize = 24;
const CROSS_BEZIER_SEGMENTS: usize = 32;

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
    color: Color32,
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
pub(super) fn paint_tree_edge(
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
pub(super) fn paint_cross_edge_and_label(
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

    paint_cross_edge_pill(ui, painter, mid, state.zoom, edge, locale, actions);
}

/// 绘制跨枝连线中点标签胶囊与右侧删除按钮。
fn paint_cross_edge_pill(
    ui: &mut Ui,
    painter: &Painter,
    mid: Pos2,
    zoom: f32,
    edge: &CrossEdgeCurve,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    let label_raw = if edge.label.trim().is_empty() {
        s.canvas_default_link_label.to_string()
    } else {
        truncate_chars(edge.label.trim(), 18)
    };
    let font_size = (11.0 * zoom).clamp(9.0, 15.0);
    let galley = painter.layout_no_wrap(label_raw, FontId::proportional(font_size), colors::CROSS_LINK);

    let pad_x = (8.0 * zoom).clamp(5.0, 11.0);
    let pad_y = (3.5 * zoom).clamp(2.5, 5.5);
    let close_size = (12.0 * zoom).clamp(9.0, 15.0);
    let gap = (5.0 * zoom).clamp(3.0, 7.0);
    let dot_r = (3.0 * zoom).clamp(2.2, 4.2);
    let dot_slot = if edge.has_note { dot_r * 2.0 + gap } else { 0.0 };

    let pill_w = pad_x + dot_slot + galley.size().x + gap + close_size + pad_x * 0.8;
    let pill_h = (galley.size().y.max(close_size) + pad_y * 2.0).max(18.0);
    let pill_rect = Rect::from_center_size(mid, vec2(pill_w, pill_h));

    let pill_resp = ui.interact(pill_rect, Id::new(("cross_link_pill", &edge.link_id)), Sense::click());
    let close_rect = Rect::from_center_size(
        pos2(pill_rect.right() - pad_x * 0.8 - close_size * 0.5, mid.y),
        Vec2::splat(close_size + 4.0),
    );
    let close_resp = ui.interact(close_rect, Id::new(("cross_link_del", &edge.link_id)), Sense::click());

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

    if edge.has_note {
        let dot_center = pos2(pill_rect.left() + pad_x + dot_r, mid.y);
        painter.circle_filled(dot_center, dot_r, colors::CROSS_LINK);
    }

    let text_pos = pos2(pill_rect.left() + pad_x + dot_slot, mid.y - galley.size().y * 0.5);
    painter.galley(text_pos, galley, colors::CROSS_LINK);

    let icon_rect = Rect::from_center_size(close_rect.center(), Vec2::splat(close_size * 0.85));
    let close_color = if close_resp.hovered() {
        colors::DANGER
    } else {
        colors::with_alpha(colors::CROSS_LINK, 0xCC)
    };
    paint_icon(painter, icon_rect, Icon::Close, close_color);

    if close_resp.hovered() || pill_resp.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    let delete_clicked = close_resp.clicked_by(PointerButton::Primary)
        || pill_resp.clicked_by(PointerButton::Secondary);
    if delete_clicked {
        actions.push(AppAction::RemoveCrossLink(edge.link_id.clone()));
    } else if pill_resp.clicked_by(PointerButton::Primary) && !close_resp.hovered() {
        actions.push(AppAction::OpenLinkNote(edge.link_id.clone()));
    }
    close_resp.on_hover_text(s.canvas_delete_link_tip);
    pill_resp.on_hover_text(s.canvas_delete_link_pill_tip);
}

/// 连线模式下的实时暖琥珀引导线。
pub(super) fn paint_linking_guide(painter: &Painter, from: Pos2, to: Pos2, zoom: f32) {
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
    paint_arrowhead(
        painter,
        to,
        to - c2,
        (10.0 * zoom).clamp(7.0, 14.0),
        colors::CROSS_LINK,
    );
}
