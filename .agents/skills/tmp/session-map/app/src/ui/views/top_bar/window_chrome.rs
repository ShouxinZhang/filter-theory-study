use egui::{
    pos2, Align2, Color32, CursorIcon, FontId, Id, PointerButton, PopupCloseBehavior, Pos2, Rect,
    Response, Rounding, Sense, Stroke, Ui, Vec2, ViewportCommand,
};

use crate::ui::i18n::{strings, Locale};
use crate::ui::icons::{paint_icon, Icon};
use crate::ui::tokens::{colors, radii};
use crate::ui::views::AppAction;
use crate::ui::window_resize::{detect_resize_direction, RESIZE_BORDER};

const DOUBLE_CLICK_MAX_SECS: f64 = 0.35;
const DOUBLE_CLICK_MAX_DIST: f32 = 6.0;

#[derive(Clone, Copy)]
struct TitleBarPressState {
    time: f64,
    pos: Pos2,
}

/// 在顶栏背景捕获空白区域交互：左键双击切换最大化/还原；左键按下即刻触发系统窗口拖拽。
/// 使用无状态 `button_pressed` 替代 `drag_started_by`，彻底规避 OS 吞掉 `PointerUp` 导致的连续拖拽卡滞。
pub fn handle_title_bar_drag(ui: &mut Ui) {
    let is_maximized = ui.input(|i| i.viewport().maximized.unwrap_or(false));
    let mut drag_rect = ui.max_rect();
    if !is_maximized {
        drag_rect.min.x += RESIZE_BORDER;
        drag_rect.max.x -= RESIZE_BORDER;
        drag_rect.min.y += RESIZE_BORDER;
    }
    if !drag_rect.is_positive() {
        return;
    }

    let press_id = Id::new("pg_title_bar_last_press");
    let response = ui.interact(drag_rect, Id::new("pg_title_bar_drag"), Sense::click());
    if response.double_clicked_by(PointerButton::Primary) {
        ui.memory_mut(|m| m.data.remove::<TitleBarPressState>(press_id));
        ui.ctx()
            .send_viewport_cmd(ViewportCommand::Maximized(!is_maximized));
        return;
    }

    let (primary_pressed, now, hover_pos, screen_rect) = ui.input(|i| {
        (
            i.pointer.button_pressed(PointerButton::Primary),
            i.time,
            i.pointer.hover_pos(),
            i.screen_rect(),
        )
    });
    if !response.hovered() || !primary_pressed {
        return;
    }
    let Some(pos) = hover_pos else {
        return;
    };
    if !is_maximized && detect_resize_direction(pos, screen_rect, RESIZE_BORDER).is_some() {
        return;
    }

    let is_second_click = ui.memory(|m| {
        m.data.get_temp::<TitleBarPressState>(press_id).is_some_and(|prev| {
            (now - prev.time) <= DOUBLE_CLICK_MAX_SECS
                && pos.distance(prev.pos) <= DOUBLE_CLICK_MAX_DIST
        })
    });
    if is_second_click {
        return;
    }

    ui.memory_mut(|m| {
        m.data
            .insert_temp(press_id, TitleBarPressState { time: now, pos });
    });
    ui.ctx().send_viewport_cmd(ViewportCommand::StartDrag);
}

/// 顶栏最左侧 Claude 风格极简菜单图标按钮及下拉菜单。
pub fn render_file_menu(ui: &mut Ui, locale: Locale, actions: &mut Vec<AppAction>) {
    let s = strings(locale);
    let popup_id = Id::new("pg_file_menu_popup");
    let is_open = ui.memory(|m| m.is_popup_open(popup_id));
    let trigger = file_menu_trigger(ui, s.menu_file, is_open);

    if trigger.clicked() {
        ui.memory_mut(|m| m.toggle_popup(popup_id));
    }

    egui::popup_below_widget(
        ui,
        popup_id,
        &trigger,
        PopupCloseBehavior::CloseOnClickOutside,
        |ui| {
            ui.set_min_width(184.0);
            ui.spacing_mut().item_spacing.y = 2.0;

            if menu_item_button(ui, s.menu_file_open_jsonl).clicked() {
                actions.push(AppAction::OpenExternalTranscript);
                ui.memory_mut(|m| m.close_popup());
            }
            if menu_item_button(ui, s.menu_file_refresh_sessions).clicked() {
                actions.push(AppAction::RefreshSessions);
                ui.memory_mut(|m| m.close_popup());
            }
            menu_separator(ui);
            if menu_item_button(ui, s.menu_file_exit).clicked() {
                ui.ctx().send_viewport_cmd(ViewportCommand::Close);
                ui.memory_mut(|m| m.close_popup());
            }
        },
    );
}

/// 顶栏最右侧窗口控制按钮（最小化 / 最大化还原 / 关闭）。
/// 调用方位于 `Layout::right_to_left`，因此按「关闭 → 最大化/还原 → 最小化」顺序渲染。
pub fn render_window_controls(ui: &mut Ui, locale: Locale) {
    let s = strings(locale);
    let is_maximized = ui.input(|i| i.viewport().maximized.unwrap_or(false));

    if window_control_button(ui, Icon::Close, s.window_close_tip, true).clicked() {
        ui.ctx().send_viewport_cmd(ViewportCommand::Close);
    }

    let (max_icon, max_tip) = if is_maximized {
        (Icon::Restore, s.window_restore_tip)
    } else {
        (Icon::Maximize, s.window_maximize_tip)
    };
    if window_control_button(ui, max_icon, max_tip, false).clicked() {
        ui.ctx()
            .send_viewport_cmd(ViewportCommand::Maximized(!is_maximized));
    }

    if window_control_button(ui, Icon::Minimize, s.window_minimize_tip, false).clicked() {
        ui.ctx().send_viewport_cmd(ViewportCommand::Minimized(true));
    }
}

fn file_menu_trigger(ui: &mut Ui, tooltip: &str, open: bool) -> Response {
    let (rect, response) = ui.allocate_exact_size(Vec2::splat(28.0), Sense::click());

    if response.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    if ui.is_rect_visible(rect) {
        let hovered = response.hovered();
        let pressed = response.is_pointer_button_down_on();
        let (bg, fg, stroke) = if pressed {
            (colors::BG_PRESS, colors::TEXT_PRIMARY, Stroke::new(1.0, colors::DIVIDER))
        } else if open || hovered {
            (colors::BG_HOVER, colors::TEXT_PRIMARY, Stroke::new(1.0, colors::NODE_TOPIC_BORDER))
        } else {
            (Color32::TRANSPARENT, colors::PILL_INACTIVE_FG, Stroke::NONE)
        };

        let painter = ui.painter();
        if bg != Color32::TRANSPARENT {
            painter.rect_filled(rect, Rounding::same(radii::MD), bg);
        }
        if stroke != Stroke::NONE {
            painter.rect_stroke(rect, Rounding::same(radii::MD), stroke);
        }
        let icon_rect = Rect::from_center_size(rect.center(), Vec2::splat(16.0));
        paint_icon(painter, icon_rect, Icon::Menu, fg);
    }

    response.on_hover_text(tooltip)
}

fn menu_item_button(ui: &mut Ui, label: &str) -> Response {
    let width = ui.available_width().max(160.0);
    let (rect, response) = ui.allocate_exact_size(Vec2::new(width, 28.0), Sense::click());

    if response.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    if ui.is_rect_visible(rect) {
        let hovered = response.hovered();
        let pressed = response.is_pointer_button_down_on();
        let (bg, fg) = if pressed {
            (colors::BG_PRESS, colors::TEXT_PRIMARY)
        } else if hovered {
            (colors::BG_HOVER, colors::TEXT_PRIMARY)
        } else {
            (Color32::TRANSPARENT, colors::PILL_INACTIVE_FG)
        };

        let painter = ui.painter();
        if bg != Color32::TRANSPARENT {
            painter.rect_filled(rect, Rounding::same(radii::SM), bg);
        }
        painter.text(
            pos2(rect.left() + 10.0, rect.center().y),
            Align2::LEFT_CENTER,
            label,
            FontId::proportional(13.0),
            fg,
        );
    }

    response
}

fn menu_separator(ui: &mut Ui) {
    let width = ui.available_width().max(160.0);
    let (rect, _) = ui.allocate_exact_size(Vec2::new(width, 7.0), Sense::hover());
    if ui.is_rect_visible(rect) {
        let y = rect.center().y;
        ui.painter().line_segment(
            [pos2(rect.left() + 6.0, y), pos2(rect.right() - 6.0, y)],
            Stroke::new(1.0, colors::DIVIDER),
        );
    }
}

fn window_control_button(ui: &mut Ui, icon: Icon, tooltip: &str, is_close: bool) -> Response {
    let (rect, response) = ui.allocate_exact_size(Vec2::new(34.0, 28.0), Sense::click());

    if response.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    if ui.is_rect_visible(rect) {
        let hovered = response.hovered();
        let pressed = response.is_pointer_button_down_on();
        let (bg, fg) = if is_close {
            if pressed {
                (colors::with_alpha(colors::DANGER, 200), colors::TEXT_PRIMARY)
            } else if hovered {
                (colors::DANGER, colors::TEXT_PRIMARY)
            } else {
                (Color32::TRANSPARENT, colors::TEXT_SECONDARY)
            }
        } else if pressed {
            (colors::BG_PRESS, colors::TEXT_PRIMARY)
        } else if hovered {
            (colors::BG_HOVER, colors::TEXT_PRIMARY)
        } else {
            (Color32::TRANSPARENT, colors::TEXT_SECONDARY)
        };

        let painter = ui.painter();
        if bg != Color32::TRANSPARENT {
            painter.rect_filled(rect, Rounding::same(radii::MD), bg);
        }
        let icon_rect = Rect::from_center_size(rect.center(), Vec2::splat(13.5));
        paint_icon(painter, icon_rect, icon, fg);
    }

    response.on_hover_text(tooltip)
}
