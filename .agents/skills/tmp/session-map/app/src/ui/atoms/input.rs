use egui::{
    CursorIcon, Frame, Margin, Rect, Response, RichText, Rounding, Sense, Stroke, TextEdit, Ui,
    Vec2,
};

use crate::ui::icons::{paint_icon, Icon};
use crate::ui::tokens::{colors, radii};

/// 绘制聚焦态外圈柔和光环（accent halo）。
#[inline]
fn paint_focus_ring(ui: &Ui, rect: Rect, rounding: Rounding) {
    if ui.is_rect_visible(rect) {
        ui.painter().rect_stroke(
            rect.expand(1.5),
            rounding,
            Stroke::new(2.0, colors::with_alpha(colors::NODE_ACTIVE_TOPIC, 48)),
        );
    }
}

/// 统一样式的单行深色输入框（X Dark 表面层级 + 聚焦柔和光环）。
pub fn styled_input(ui: &mut Ui, value: &mut String, hint: &str, width: f32) -> Response {
    let id = ui.next_auto_id().with(("styled_input", hint));
    let is_focused = ui.memory(|m| m.has_focus(id));
    let border_color = if is_focused {
        colors::NODE_ACTIVE_TOPIC
    } else {
        colors::DIVIDER
    };
    let rounding = Rounding::same(radii::MD);

    let inner = Frame::none()
        .fill(colors::BG_ELEVATED)
        .stroke(Stroke::new(1.0, border_color))
        .rounding(rounding)
        .inner_margin(Margin::symmetric(10.0, 6.0))
        .show(ui, |ui| {
            ui.add(
                TextEdit::singleline(value)
                    .id(id)
                    .frame(false)
                    .desired_width((width - 20.0).max(40.0))
                    .text_color(colors::TEXT_PRIMARY)
                    .hint_text(RichText::new(hint).color(colors::TEXT_MUTED)),
            )
        });

    if is_focused {
        paint_focus_ring(ui, inner.response.rect, rounding);
    }

    inner.inner
}

/// 带左侧放大镜图标与一键清空按钮的搜索输入框，聚焦时呈现柔和 accent 光环。
pub fn search_input(ui: &mut Ui, value: &mut String, hint: &str, width: f32) -> Response {
    let id = ui.next_auto_id().with(("search_input", hint));
    let is_focused = ui.memory(|m| m.has_focus(id));
    let border_color = if is_focused {
        colors::NODE_ACTIVE_TOPIC
    } else {
        colors::DIVIDER
    };
    let icon_color = if is_focused {
        colors::TEXT_PRIMARY
    } else {
        colors::TEXT_MUTED
    };
    let rounding = Rounding::same(radii::MD);
    let has_text = !value.is_empty();
    let clear_reserve = if has_text { 22.0 } else { 0.0 };

    let inner = Frame::none()
        .fill(colors::BG_ELEVATED)
        .stroke(Stroke::new(1.0, border_color))
        .rounding(rounding)
        .inner_margin(Margin::symmetric(9.0, 5.5))
        .show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = 6.0;
                let (icon_rect, _) = ui.allocate_exact_size(Vec2::splat(14.0), Sense::hover());
                if ui.is_rect_visible(icon_rect) {
                    paint_icon(ui.painter(), icon_rect, Icon::Search, icon_color);
                }

                let mut resp = ui.add(
                    TextEdit::singleline(value)
                        .id(id)
                        .frame(false)
                        .desired_width((width - 40.0 - clear_reserve).max(40.0))
                        .text_color(colors::TEXT_PRIMARY)
                        .hint_text(RichText::new(hint).color(colors::TEXT_MUTED)),
                );

                if has_text {
                    let (clear_rect, clear_resp) =
                        ui.allocate_exact_size(Vec2::splat(16.0), Sense::click());
                    if clear_resp.hovered() {
                        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
                    }
                    if ui.is_rect_visible(clear_rect) {
                        let c = if clear_resp.hovered() {
                            colors::TEXT_PRIMARY
                        } else {
                            colors::TEXT_MUTED
                        };
                        let glyph_rect =
                            Rect::from_center_size(clear_rect.center(), Vec2::splat(11.0));
                        paint_icon(ui.painter(), glyph_rect, Icon::Close, c);
                    }
                    if clear_resp.clicked() {
                        value.clear();
                        resp.mark_changed();
                    }
                }

                resp
            })
            .inner
        });

    if is_focused {
        paint_focus_ring(ui, inner.response.rect, rounding);
    }

    inner.inner
}

/// 紧凑行内文本编辑框（重命名/快速创建主题），聚焦时呈现柔和 accent 光环。
pub fn inline_text_input(ui: &mut Ui, value: &mut String, hint: &str, width: f32) -> Response {
    let id = ui.next_auto_id().with(("inline_text_input", hint));
    let is_focused = ui.memory(|m| m.has_focus(id));
    let border_color = if is_focused {
        colors::NODE_ACTIVE_TOPIC
    } else {
        colors::NODE_TOPIC_BORDER
    };
    let rounding = Rounding::same(radii::SM);

    let inner = Frame::none()
        .fill(colors::BG_ELEVATED)
        .stroke(Stroke::new(1.0, border_color))
        .rounding(rounding)
        .inner_margin(Margin::symmetric(8.0, 4.0))
        .show(ui, |ui| {
            ui.add(
                TextEdit::singleline(value)
                    .id(id)
                    .frame(false)
                    .desired_width((width - 16.0).max(40.0))
                    .text_color(colors::TEXT_PRIMARY)
                    .hint_text(RichText::new(hint).color(colors::TEXT_MUTED)),
            )
        });

    if is_focused {
        paint_focus_ring(ui, inner.response.rect, rounding);
    }

    inner.inner
}
