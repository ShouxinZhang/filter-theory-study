use egui::{
    pos2, Align, Color32, CursorIcon, Layout, Rect, Response, Rounding, Sense, Ui, Vec2,
};

use crate::ui::i18n::{strings, Locale};
use crate::ui::icons::{paint_icon, Icon};
use crate::ui::tokens::{colors, radii, spacing};
use crate::ui::views::AppAction;

/// VS Code 风格最左侧 44px 极窄活动栏：顶部为大纲/画布视图开关，底部固定放置设置按钮。
pub fn render_activity_bar(
    ui: &mut Ui,
    show_outline: bool,
    show_graph: bool,
    settings_open: bool,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    ui.spacing_mut().item_spacing.y = spacing::XS;

    ui.with_layout(Layout::top_down(Align::Center), |ui| {
        if activity_bar_button(ui, Icon::Tree, s.top_bar_toggle_outline_tip, show_outline)
            .clicked()
        {
            actions.push(AppAction::ToggleOutline);
        }
        if activity_bar_button(ui, Icon::Logo, s.top_bar_toggle_graph_tip, show_graph).clicked() {
            actions.push(AppAction::ToggleGraph);
        }

        ui.with_layout(Layout::bottom_up(Align::Center), |ui| {
            if activity_bar_button(ui, Icon::Settings, s.top_bar_settings_tip, settings_open)
                .clicked()
            {
                actions.push(AppAction::ToggleSettings);
            }
        });
    });
}

fn activity_bar_button(ui: &mut Ui, icon: Icon, tooltip: &str, active: bool) -> Response {
    let width = ui.available_width().max(spacing::ACTIVITY_BAR_WIDTH);
    let (rect, response) = ui.allocate_exact_size(Vec2::new(width, 40.0), Sense::click());

    if response.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    if ui.is_rect_visible(rect) {
        let hovered = response.hovered();
        let pressed = response.is_pointer_button_down_on();
        let bg = if pressed {
            colors::BG_PRESS
        } else if hovered {
            colors::BG_HOVER
        } else {
            Color32::TRANSPARENT
        };
        let fg = if active || hovered || pressed {
            colors::TEXT_PRIMARY
        } else {
            colors::TEXT_MUTED
        };

        let painter = ui.painter();
        if bg != Color32::TRANSPARENT {
            let hover_rect = rect.shrink2(Vec2::new(6.0, 3.0));
            painter.rect_filled(hover_rect, Rounding::same(radii::MD), bg);
        }
        if active {
            let indicator = Rect::from_min_max(
                pos2(rect.left(), rect.top() + 8.0),
                pos2(rect.left() + 2.5, rect.bottom() - 8.0),
            );
            painter.rect_filled(indicator, Rounding::same(1.5), colors::NODE_ACTIVE_TOPIC);
        }
        let icon_rect = Rect::from_center_size(rect.center(), Vec2::splat(19.0));
        paint_icon(painter, icon_rect, icon, fg);
    }

    response.on_hover_text(tooltip)
}
