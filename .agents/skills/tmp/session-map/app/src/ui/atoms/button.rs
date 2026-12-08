use egui::{
    pos2, Align2, Color32, CursorIcon, FontId, Frame, Margin, Painter, Rect, Response, Sense,
    Stroke, Ui, Vec2,
};

use crate::ui::icons::{paint_icon, Icon};
use crate::ui::tokens::{self, colors};

/// 在深色控件顶部内缘绘制 1px 极淡纯白微高光，营造 Linear / Raycast 质感。
#[inline]
fn paint_top_highlight(painter: &Painter, rect: Rect, inset_x: f32) {
    let x0 = rect.left() + inset_x;
    let x1 = rect.right() - inset_x;
    if x1 > x0 {
        let y = rect.top() + 1.0;
        painter.line_segment(
            [pos2(x0, y), pos2(x1, y)],
            Stroke::new(1.0, colors::TOP_HIGHLIGHT),
        );
    }
}

struct ButtonVisual {
    bg: Color32,
    fg: Color32,
    stroke: Stroke,
    draw_highlight: bool,
}

fn active_pill_bg(hovered: bool, pressed: bool) -> Color32 {
    if pressed {
        colors::PILL_ACTIVE_PRESS
    } else if hovered {
        colors::PILL_ACTIVE_HOVER
    } else {
        colors::PILL_ACTIVE_BG
    }
}

fn resolve_ghost_pill_visual(enabled: bool, active: bool, hovered: bool, pressed: bool) -> ButtonVisual {
    if !enabled {
        let (bg, stroke) = if active {
            (colors::BG_PILL, Stroke::new(1.0, colors::DIVIDER))
        } else {
            (Color32::TRANSPARENT, Stroke::NONE)
        };
        return ButtonVisual { bg, fg: colors::TEXT_MUTED, stroke, draw_highlight: false };
    }
    if active {
        return ButtonVisual {
            bg: active_pill_bg(hovered, pressed),
            fg: colors::PILL_ACTIVE_FG,
            stroke: Stroke::NONE,
            draw_highlight: false,
        };
    }
    if pressed {
        return ButtonVisual {
            bg: colors::BG_PRESS,
            fg: colors::TEXT_PRIMARY,
            stroke: Stroke::new(1.0, colors::DIVIDER),
            draw_highlight: false,
        };
    }
    if hovered {
        return ButtonVisual {
            bg: colors::BG_HOVER,
            fg: colors::TEXT_PRIMARY,
            stroke: Stroke::new(1.0, colors::NODE_TOPIC_BORDER),
            draw_highlight: true,
        };
    }
    ButtonVisual {
        bg: Color32::TRANSPARENT,
        fg: colors::PILL_INACTIVE_FG,
        stroke: Stroke::NONE,
        draw_highlight: false,
    }
}

/// 幽灵胶囊按钮：非激活态透明（hover 浮现深灰底），激活态为 X Dark 纯白反色焦点。
pub fn ghost_pill_button(ui: &mut Ui, label: &str, active: bool) -> Response {
    let enabled = ui.is_enabled();
    let font = FontId::proportional(12.5);
    let galley = ui
        .painter()
        .layout_no_wrap(label.to_owned(), font, colors::TEXT_PRIMARY);
    let desired = Vec2::new((galley.size().x + 22.0).max(52.0), 28.0);
    let sense = if enabled { Sense::click() } else { Sense::hover() };
    let (rect, response) = ui.allocate_exact_size(desired, sense);

    if enabled && response.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    if ui.is_rect_visible(rect) {
        let hovered = enabled && response.hovered();
        let pressed = enabled && response.is_pointer_button_down_on();
        let v = resolve_ghost_pill_visual(enabled, active, hovered, pressed);

        let rounding = tokens::button_rounding(rect.height());
        let painter = ui.painter();
        if v.bg != Color32::TRANSPARENT {
            painter.rect_filled(rect, rounding, v.bg);
        }
        if v.draw_highlight {
            paint_top_highlight(painter, rect, rounding.nw.min(rect.height() * 0.45));
        }
        if v.stroke != Stroke::NONE {
            painter.rect_stroke(rect, rounding, v.stroke);
        }
        painter.text(rect.center(), Align2::CENTER_CENTER, label, FontId::proportional(12.5), v.fg);
    }

    response
}

/// 主操作纯白反色胶囊按钮，支持禁用态。
pub fn primary_pill_button(ui: &mut Ui, label: &str, enabled: bool) -> Response {
    let is_enabled = enabled && ui.is_enabled();
    let font = FontId::proportional(12.5);
    let galley = ui
        .painter()
        .layout_no_wrap(label.to_owned(), font, colors::PILL_ACTIVE_FG);
    let desired = Vec2::new((galley.size().x + 26.0).max(64.0), 30.0);
    let sense = if is_enabled {
        Sense::click()
    } else {
        Sense::hover()
    };
    let (rect, response) = ui.allocate_exact_size(desired, sense);

    if is_enabled && response.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    if ui.is_rect_visible(rect) {
        let hovered = is_enabled && response.hovered();
        let pressed = is_enabled && response.is_pointer_button_down_on();
        let (bg, fg, stroke) = if !is_enabled {
            (
                colors::BG_PILL,
                colors::TEXT_MUTED,
                Stroke::new(1.0, colors::DIVIDER),
            )
        } else if pressed {
            (colors::PILL_ACTIVE_PRESS, colors::PILL_ACTIVE_FG, Stroke::NONE)
        } else if hovered {
            (colors::PILL_ACTIVE_HOVER, colors::PILL_ACTIVE_FG, Stroke::NONE)
        } else {
            (colors::PILL_ACTIVE_BG, colors::PILL_ACTIVE_FG, Stroke::NONE)
        };

        let rounding = tokens::button_rounding(rect.height());
        let painter = ui.painter();
        painter.rect_filled(rect, rounding, bg);
        if stroke != Stroke::NONE {
            painter.rect_stroke(rect, rounding, stroke);
        }
        painter.text(
            rect.center(),
            Align2::CENTER_CENTER,
            label,
            FontId::proportional(12.5),
            fg,
        );
    }

    response
}

/// 紧凑图标按钮（28x28），激活态纯白反色，附带悬停提示。
pub fn icon_button(ui: &mut Ui, icon: Icon, tooltip: &str, active: bool) -> Response {
    let enabled = ui.is_enabled();
    let desired = Vec2::splat(28.0);
    let sense = if enabled {
        Sense::click()
    } else {
        Sense::hover()
    };
    let (rect, response) = ui.allocate_exact_size(desired, sense);

    if enabled && response.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    if ui.is_rect_visible(rect) {
        let hovered = enabled && response.hovered();
        let pressed = enabled && response.is_pointer_button_down_on();
        let (bg, fg, stroke, draw_highlight) = if !enabled {
            (
                if active {
                    colors::BG_PILL
                } else {
                    Color32::TRANSPARENT
                },
                colors::TEXT_MUTED,
                Stroke::NONE,
                false,
            )
        } else if active {
            let bg = if pressed {
                colors::PILL_ACTIVE_PRESS
            } else if hovered {
                colors::PILL_ACTIVE_HOVER
            } else {
                colors::PILL_ACTIVE_BG
            };
            (bg, colors::PILL_ACTIVE_FG, Stroke::NONE, false)
        } else if pressed {
            (
                colors::BG_PRESS,
                colors::TEXT_PRIMARY,
                Stroke::new(1.0, colors::DIVIDER),
                false,
            )
        } else if hovered {
            (
                colors::BG_HOVER,
                colors::TEXT_PRIMARY,
                Stroke::new(1.0, colors::NODE_TOPIC_BORDER),
                true,
            )
        } else {
            (
                Color32::TRANSPARENT,
                colors::TEXT_SECONDARY,
                Stroke::NONE,
                false,
            )
        };

        let rounding = tokens::button_rounding(rect.height());
        let painter = ui.painter();
        if bg != Color32::TRANSPARENT { painter.rect_filled(rect, rounding, bg); }
        if draw_highlight { paint_top_highlight(painter, rect, rounding.nw.min(rect.height() * 0.45)); }
        if stroke != Stroke::NONE { painter.rect_stroke(rect, rounding, stroke); }
        let icon_rect = Rect::from_center_size(rect.center(), Vec2::splat(15.0));
        paint_icon(painter, icon_rect, icon, fg);
    }

    if tooltip.is_empty() {
        response
    } else {
        response.on_hover_text(tooltip)
    }
}

fn resolve_icon_label_visual(enabled: bool, active: bool, hovered: bool, pressed: bool) -> ButtonVisual {
    if !enabled {
        return ButtonVisual {
            bg: colors::BG_PILL,
            fg: colors::TEXT_MUTED,
            stroke: Stroke::new(1.0, colors::DIVIDER),
            draw_highlight: false,
        };
    }
    if active {
        return ButtonVisual {
            bg: active_pill_bg(hovered, pressed),
            fg: colors::PILL_ACTIVE_FG,
            stroke: Stroke::NONE,
            draw_highlight: false,
        };
    }
    if pressed {
        return ButtonVisual {
            bg: colors::BG_PRESS,
            fg: colors::TEXT_PRIMARY,
            stroke: Stroke::new(1.0, colors::DIVIDER),
            draw_highlight: false,
        };
    }
    if hovered {
        return ButtonVisual {
            bg: colors::BG_HOVER,
            fg: colors::TEXT_PRIMARY,
            stroke: Stroke::new(1.0, colors::NODE_TOPIC_BORDER),
            draw_highlight: true,
        };
    }
    ButtonVisual {
        bg: colors::BG_PILL,
        fg: colors::PILL_INACTIVE_FG,
        stroke: Stroke::new(1.0, colors::DIVIDER),
        draw_highlight: true,
    }
}

/// 带矢量图标和文字标签的胶囊按钮，用于工具栏模式切换与快捷动作。
pub fn icon_label_button(
    ui: &mut Ui,
    icon: Icon,
    label: &str,
    tooltip: &str,
    active: bool,
) -> Response {
    let enabled = ui.is_enabled();
    let font = FontId::proportional(12.5);
    let galley = ui
        .painter()
        .layout_no_wrap(label.to_owned(), font, colors::TEXT_PRIMARY);
    let (icon_size, gap, pad_x) = (14.0, 6.0, 11.0);
    let desired = Vec2::new(pad_x * 2.0 + icon_size + gap + galley.size().x, 28.0);
    let sense = if enabled { Sense::click() } else { Sense::hover() };
    let (rect, response) = ui.allocate_exact_size(desired, sense);

    if enabled && response.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    if ui.is_rect_visible(rect) {
        let hovered = enabled && response.hovered();
        let pressed = enabled && response.is_pointer_button_down_on();
        let v = resolve_icon_label_visual(enabled, active, hovered, pressed);

        let rounding = tokens::button_rounding(rect.height());
        let painter = ui.painter();
        painter.rect_filled(rect, rounding, v.bg);
        if v.draw_highlight {
            paint_top_highlight(painter, rect, rounding.nw.min(rect.height() * 0.45));
        }
        if v.stroke != Stroke::NONE {
            painter.rect_stroke(rect, rounding, v.stroke);
        }

        let icon_center = pos2(rect.left() + pad_x + icon_size * 0.5, rect.center().y);
        paint_icon(painter, Rect::from_center_size(icon_center, Vec2::splat(icon_size)), icon, v.fg);

        let text_pos = pos2(rect.left() + pad_x + icon_size + gap, rect.center().y);
        painter.text(text_pos, Align2::LEFT_CENTER, label, FontId::proportional(12.5), v.fg);
    }

    if tooltip.is_empty() { response } else { response.on_hover_text(tooltip) }
}

/// 顶栏 1px 细竖分隔线（高 16px）。
pub fn toolbar_divider(ui: &mut Ui) {
    let (rect, _) = ui.allocate_exact_size(Vec2::new(9.0, 20.0), Sense::hover());
    if ui.is_rect_visible(rect) {
        let x = rect.center().x;
        let cy = rect.center().y;
        ui.painter().line_segment(
            [pos2(x, cy - 8.0), pos2(x, cy + 8.0)],
            Stroke::new(1.0, colors::DIVIDER),
        );
    }
}

/// 顶栏精致分组胶囊底板，继承父级水平流向（兼容 left_to_right 与 right_to_left，无重叠）。
pub fn toolbar_group(ui: &mut Ui, add_contents: impl FnOnce(&mut Ui)) {
    let rounding = tokens::button_rounding(32.0);
    let inner = Frame::none()
        .fill(colors::TOOLBAR_GROUP_BG)
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(rounding)
        .inner_margin(Margin::symmetric(4.0, 2.0))
        .show(ui, |ui| {
            ui.spacing_mut().item_spacing.x = 3.0;
            add_contents(ui);
        });

    let rect = inner.response.rect;
    if ui.is_rect_visible(rect) {
        paint_top_highlight(ui.painter(), rect, rounding.nw.min(rect.height() * 0.45));
    }
}
