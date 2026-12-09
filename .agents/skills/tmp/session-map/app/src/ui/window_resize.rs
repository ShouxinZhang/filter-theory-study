use egui::{Context, CursorIcon, Pos2, Rect, ResizeDirection, ViewportCommand};

/// 无边框窗口边缘缩放检测热区厚度（逻辑像素）。
pub const RESIZE_BORDER: f32 = 5.0;

/// 检测鼠标是否位于无边框窗口的 5px 边缘或四角，显示对应缩放光标并在左键按下时触发系统缩放。
pub fn handle_window_resize(ctx: &Context) {
    if ctx.dragged_id().is_some() {
        return;
    }
    let maximized = ctx.input(|i| i.viewport().maximized.unwrap_or(false));
    if maximized {
        return;
    }

    let screen_rect = ctx.screen_rect();
    let (hover_pos, primary_pressed) =
        ctx.input(|i| (i.pointer.hover_pos(), i.pointer.primary_pressed()));
    let Some(pos) = hover_pos else {
        return;
    };

    let Some(dir) = detect_resize_direction(pos, screen_rect, RESIZE_BORDER) else {
        return;
    };

    ctx.set_cursor_icon(resize_cursor(dir));
    if primary_pressed {
        ctx.send_viewport_cmd(ViewportCommand::BeginResize(dir));
    }
}

/// 根据指针坐标与窗口矩形计算边缘/四角缩放方向；位于内部安全区时返回 `None`。
pub fn detect_resize_direction(pos: Pos2, rect: Rect, border: f32) -> Option<ResizeDirection> {
    if !rect.contains(pos) || border <= 0.0 {
        return None;
    }
    let left = pos.x <= rect.left() + border;
    let right = pos.x >= rect.right() - border;
    let top = pos.y <= rect.top() + border;
    let bottom = pos.y >= rect.bottom() - border;

    match (left, right, top, bottom) {
        (true, _, true, _) => Some(ResizeDirection::NorthWest),
        (_, true, true, _) => Some(ResizeDirection::NorthEast),
        (true, _, _, true) => Some(ResizeDirection::SouthWest),
        (_, true, _, true) => Some(ResizeDirection::SouthEast),
        (true, false, false, false) => Some(ResizeDirection::West),
        (false, true, false, false) => Some(ResizeDirection::East),
        (false, false, true, false) => Some(ResizeDirection::North),
        (false, false, false, true) => Some(ResizeDirection::South),
        _ => None,
    }
}

fn resize_cursor(dir: ResizeDirection) -> CursorIcon {
    match dir {
        ResizeDirection::North => CursorIcon::ResizeNorth,
        ResizeDirection::South => CursorIcon::ResizeSouth,
        ResizeDirection::East => CursorIcon::ResizeEast,
        ResizeDirection::West => CursorIcon::ResizeWest,
        ResizeDirection::NorthEast => CursorIcon::ResizeNorthEast,
        ResizeDirection::SouthEast => CursorIcon::ResizeSouthEast,
        ResizeDirection::SouthWest => CursorIcon::ResizeSouthWest,
        ResizeDirection::NorthWest => CursorIcon::ResizeNorthWest,
    }
}

#[cfg(test)]
mod tests {
    use egui::pos2;

    use super::*;

    #[test]
    fn test_detect_resize_direction_all_edges_and_corners() {
        let rect = Rect::from_min_max(pos2(0.0, 0.0), pos2(1000.0, 800.0));
        let b = RESIZE_BORDER;

        assert_eq!(detect_resize_direction(pos2(2.0, 2.0), rect, b), Some(ResizeDirection::NorthWest));
        assert_eq!(detect_resize_direction(pos2(998.0, 2.0), rect, b), Some(ResizeDirection::NorthEast));
        assert_eq!(detect_resize_direction(pos2(2.0, 798.0), rect, b), Some(ResizeDirection::SouthWest));
        assert_eq!(detect_resize_direction(pos2(998.0, 798.0), rect, b), Some(ResizeDirection::SouthEast));
        assert_eq!(detect_resize_direction(pos2(2.0, 400.0), rect, b), Some(ResizeDirection::West));
        assert_eq!(detect_resize_direction(pos2(998.0, 400.0), rect, b), Some(ResizeDirection::East));
        assert_eq!(detect_resize_direction(pos2(500.0, 2.0), rect, b), Some(ResizeDirection::North));
        assert_eq!(detect_resize_direction(pos2(500.0, 798.0), rect, b), Some(ResizeDirection::South));
        assert_eq!(detect_resize_direction(pos2(500.0, 400.0), rect, b), None);
    }
}
