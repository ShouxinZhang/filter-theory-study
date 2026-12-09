use egui::{Color32, CursorIcon, Frame, Margin, RichText, Rounding, Sense, Stroke, Ui, Vec2};

use crate::ui::tokens::{colors, radii, spacing};

/// 内容缩放比例重置胶囊按钮：仅在 `font_scale != 1.0` 时渲染，点击返回 `true`。
pub fn zoom_reset_pill(ui: &mut Ui, font_scale: f32) -> bool {
    if (font_scale - 1.0).abs() <= 0.005 {
        return false;
    }
    let label = format!("{}%", (font_scale * 100.0).round() as i32);
    let resp = Frame::none()
        .fill(colors::BG_PILL)
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(Rounding::same(radii::PILL))
        .inner_margin(Margin::symmetric(7.0, 2.5))
        .show(ui, |ui| {
            ui.label(RichText::new(label).size(11.0).color(colors::TEXT_SECONDARY));
        })
        .response
        .interact(Sense::click());
    if resp.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }
    resp.on_hover_text("Ctrl+0").clicked()
}

/// 紧凑语义胶囊标签（附带 1px 柔和语义描边）。
pub fn pill_badge(ui: &mut Ui, text: &str, fg: Color32, bg: Color32) {
    Frame::none()
        .fill(bg)
        .stroke(Stroke::new(1.0, colors::with_alpha(fg, 52)))
        .rounding(Rounding::same(radii::PILL))
        .inner_margin(Margin::symmetric(8.0, 2.5))
        .show(ui, |ui| {
            ui.label(RichText::new(text).size(11.0).color(fg));
        });
}

/// 实时监听状态圆点胶囊（LIVE 双层同心呼吸光晕绿点 / 离线灰点）。
pub fn live_dot_badge(ui: &mut Ui, text: &str, is_live: bool) {
    let dot_color = if is_live {
        colors::LIVE_GREEN
    } else {
        colors::TEXT_MUTED
    };
    let text_color = if is_live {
        colors::TEXT_PRIMARY
    } else {
        colors::TEXT_MUTED
    };
    let border_color = if is_live {
        colors::with_alpha(colors::LIVE_GREEN, 56)
    } else {
        colors::DIVIDER
    };

    Frame::none()
        .fill(colors::BG_PILL)
        .stroke(Stroke::new(1.0, border_color))
        .rounding(Rounding::same(radii::PILL))
        .inner_margin(Margin::symmetric(9.0, 3.0))
        .show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = 6.0;
                let (dot_rect, _) = ui.allocate_exact_size(Vec2::splat(10.0), Sense::hover());
                let center = dot_rect.center();
                if is_live {
                    // 双层同心外圈光晕
                    ui.painter()
                        .circle_filled(center, 5.2, colors::with_alpha(dot_color, 28));
                    ui.painter()
                        .circle_filled(center, 3.8, colors::with_alpha(dot_color, 72));
                }
                ui.painter().circle_filled(center, 2.6, dot_color);
                ui.label(RichText::new(text).size(11.5).color(text_color));
            });
        });
}

/// 侧栏与抽屉分区小标题。
pub fn section_header(ui: &mut Ui, title: &str) {
    ui.add_space(spacing::XS);
    ui.horizontal(|ui| {
        ui.label(
            RichText::new(title)
                .size(11.5)
                .strong()
                .color(colors::TEXT_MUTED),
        );
    });
    ui.add_space(2.0);
}
