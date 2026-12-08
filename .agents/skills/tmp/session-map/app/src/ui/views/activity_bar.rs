use egui::{
    pos2, Align, Align2, Color32, CursorIcon, FontId, Layout, Painter, Rect, Response, Rounding,
    Sense, Stroke, Ui, Vec2,
};

use crate::ui::i18n::{strings, Locale};
use crate::ui::icons::{paint_icon, Icon};
use crate::ui::tokens::{self, colors, radii, spacing};
use crate::ui::views::AppAction;

/// 最左侧活动栏渲染所需的只读状态快照。
pub struct ActivityBarProps {
    pub show_outline: bool,
    pub show_proposals: bool,
    pub proposal_count: usize,
    pub show_graph: bool,
    pub settings_open: bool,
    pub locale: Locale,
}

/// VS Code 风格最左侧 44px 极窄活动栏：顶部为大纲 / AI 提案 / 画布视图开关，底部固定设置按钮。
pub fn render_activity_bar(
    ui: &mut Ui,
    props: &ActivityBarProps,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(props.locale);
    ui.spacing_mut().item_spacing.y = spacing::XS;

    ui.with_layout(Layout::top_down(Align::Center), |ui| {
        let outline_active = props.show_outline && !props.show_proposals;
        if activity_bar_button(ui, Icon::Tree, s.top_bar_toggle_outline_tip, outline_active, 0)
            .clicked()
        {
            actions.push(AppAction::ToggleOutline);
        }

        if activity_bar_button(
            ui,
            Icon::Sparkles,
            s.top_bar_proposals_tip,
            props.show_proposals,
            props.proposal_count,
        )
        .clicked()
        {
            actions.push(AppAction::ToggleProposalDrawer);
        }

        if activity_bar_button(ui, Icon::Logo, s.top_bar_toggle_graph_tip, props.show_graph, 0)
            .clicked()
        {
            actions.push(AppAction::ToggleGraph);
        }

        ui.with_layout(Layout::bottom_up(Align::Center), |ui| {
            if activity_bar_button(
                ui,
                Icon::Settings,
                s.top_bar_settings_tip,
                props.settings_open,
                0,
            )
            .clicked()
            {
                actions.push(AppAction::ToggleSettings);
            }
        });
    });
}

fn activity_bar_button(
    ui: &mut Ui,
    icon: Icon,
    tooltip: &str,
    active: bool,
    badge_count: usize,
) -> Response {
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
            let indicator_color = if icon == Icon::Sparkles {
                colors::PROPOSAL_ACCENT
            } else {
                tokens::accent_color()
            };
            let indicator = Rect::from_min_max(
                pos2(rect.left(), rect.top() + 8.0),
                pos2(rect.left() + 2.5, rect.bottom() - 8.0),
            );
            painter.rect_filled(indicator, Rounding::same(1.5), indicator_color);
        }
        let icon_rect = Rect::from_center_size(rect.center(), Vec2::splat(19.0));
        paint_icon(painter, icon_rect, icon, fg);

        if badge_count > 0 {
            paint_badge(painter, rect, badge_count);
        }
    }

    response.on_hover_text(tooltip)
}

fn paint_badge(painter: &Painter, button_rect: Rect, count: usize) {
    let text = if count > 99 {
        "99+".to_string()
    } else {
        count.to_string()
    };
    let font = FontId::proportional(9.5);
    let galley = painter.layout_no_wrap(text.clone(), font.clone(), colors::PILL_ACTIVE_FG);
    let badge_h = 14.0;
    let badge_w = (galley.size().x + 7.0).max(badge_h);
    let max_cx = button_rect.right() - badge_w * 0.5 - 3.0;
    let center = pos2(
        (button_rect.center().x + 9.0).min(max_cx),
        (button_rect.center().y - 9.0).max(button_rect.top() + badge_h * 0.5 + 2.0),
    );
    let badge_rect = Rect::from_center_size(center, Vec2::new(badge_w, badge_h));
    painter.rect_filled(badge_rect, Rounding::same(radii::PILL), colors::PROPOSAL_ACCENT);
    painter.rect_stroke(
        badge_rect,
        Rounding::same(radii::PILL),
        Stroke::new(1.0, tokens::activity_bar_bg()),
    );
    painter.text(badge_rect.center(), Align2::CENTER_CENTER, text, font, colors::PILL_ACTIVE_FG);
}
