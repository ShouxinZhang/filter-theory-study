use egui::{
    pos2, Align2, Color32, CursorIcon, FontId, Id, PointerButton, PopupCloseBehavior, Rect,
    Response, Rounding, Sense, Stroke, Ui, Vec2, ViewportCommand,
};

use crate::ui::i18n::{strings, Locale};
use crate::ui::icons::{paint_icon, Icon};
use crate::ui::tokens::{colors, radii};
use crate::ui::views::AppAction;
use crate::ui::window_resize::RESIZE_BORDER;

/// 在顶栏背景捕获空白区域交互：左键拖拽移动窗口，左键双击切换最大化/还原。
/// 须在子控件渲染前调用，确保交互优先级低于子控件按钮。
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

    let response = ui.interact(drag_rect, Id::new("pg_title_bar_drag"), Sense::click_and_drag());
    if response.double_clicked_by(PointerButton::Primary) {
        ui.ctx()
            .send_viewport_cmd(ViewportCommand::Maximized(!is_maximized));
    } else if response.drag_started_by(PointerButton::Primary) {
        ui.ctx().send_viewport_cmd(ViewportCommand::StartDrag);
    }
}

/// 顶栏最左侧 VS Code 风格 `File / 文件` 下拉菜单。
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
            if menu_item_button(ui, s.menu_file_settings).clicked() {
                actions.push(AppAction::ToggleSettings);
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

fn file_menu_trigger(ui: &mut Ui, label: &str, open: bool) -> Response {
    let font = FontId::proportional(13.0);
    let galley = ui
        .painter()
        .layout_no_wrap(label.to_owned(), font.clone(), colors::TEXT_PRIMARY);
    let desired = Vec2::new((galley.size().x + 20.0).max(46.0), 28.0);
    let (rect, response) = ui.allocate_exact_size(desired, Sense::click());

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
        painter.text(rect.center(), Align2::CENTER_CENTER, label, font, fg);
    }

    response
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
