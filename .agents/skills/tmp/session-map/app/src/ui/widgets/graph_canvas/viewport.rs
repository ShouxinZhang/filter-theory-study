use egui::{pos2, CursorIcon, FontId, Painter, PointerButton, Pos2, Rect, Ui, Vec2};

use crate::layout::{GraphLayout, NodePlacement};
use crate::ui::tokens::colors;

use super::CanvasState;

pub(super) const ZOOM_MIN: f32 = 0.35;
pub(super) const ZOOM_MAX: f32 = 2.20;
pub(super) const FIT_ZOOM_MAX: f32 = 1.35;
const BASE_GRID_STEP: f32 = 28.0;

/// 围绕屏幕锚点平滑更新缩放比例，保持锚点对应的世界坐标不动。
pub(super) fn zoom_around_screen_point(
    viewport: Rect,
    state: &mut CanvasState,
    anchor: Pos2,
    target_zoom: f32,
) {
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
pub(super) fn world_to_screen(viewport: Rect, state: &CanvasState, world: [f32; 2]) -> Pos2 {
    pos2(
        viewport.min.x + state.pan[0] + world[0] * state.zoom,
        viewport.min.y + state.pan[1] + world[1] * state.zoom,
    )
}

/// 将画布屏幕坐标转换为世界坐标。
#[inline]
pub(super) fn screen_to_world(viewport: Rect, state: &CanvasState, screen: Pos2) -> [f32; 2] {
    let inv_zoom = 1.0 / state.zoom.max(1e-4);
    [
        (screen.x - viewport.min.x - state.pan[0]) * inv_zoom,
        (screen.y - viewport.min.y - state.pan[1]) * inv_zoom,
    ]
}

/// 获取节点当前帧的有效世界坐标（若正在拖拽该节点则使用实时拖拽坐标）。
#[inline]
pub(super) fn effective_node_pos(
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

/// 若指定节点正在拖拽，返回其相对原布局位置的偏移量。
#[inline]
pub(super) fn drag_delta_for_node(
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
pub(super) fn add_vec2(a: [f32; 2], b: [f32; 2]) -> [f32; 2] {
    [a[0] + b[0], a[1] + b[1]]
}

/// 绘制随 `pan/zoom` 连续平移缩放的克制点阵背景。
pub(super) fn paint_dot_grid(painter: &Painter, viewport: Rect, state: &CanvasState) {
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
pub(super) fn handle_zoom_and_pan(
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
    let primary_bg_pan = !pointer_on_overlay
        && state.dragging_node.is_none()
        && bg_resp.dragged_by(PointerButton::Primary);

    if mid_or_right_pan || primary_bg_pan {
        let delta = ui.input(|i| i.pointer.delta());
        if delta != Vec2::ZERO {
            state.pan[0] += delta.x;
            state.pan[1] += delta.y;
            ui.ctx().set_cursor_icon(CursorIcon::Grabbing);
        }
    }
}

/// 提取节点标题的首个非空行，确保卡片严格单行展示。
pub(super) fn first_non_empty_line<'a>(text: &'a str, fallback: &'a str) -> &'a str {
    text.lines()
        .map(str::trim)
        .find(|line| !line.is_empty())
        .unwrap_or(fallback)
}

/// 按 Unicode 字符数安全截断，永不触发 UTF-8 字节边界 panic。
pub(super) fn truncate_chars(text: &str, max_chars: usize) -> String {
    let mut chars = text.chars();
    let collected: String = chars.by_ref().take(max_chars).collect();
    if chars.next().is_some() {
        format!("{collected}…")
    } else {
        collected
    }
}

/// 按像素宽度安全截断单行文本并补齐省略号。
pub(super) fn fit_text_to_width(
    painter: &Painter,
    text: &str,
    font_id: &FontId,
    max_width: f32,
) -> String {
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
