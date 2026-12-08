use egui::{Align, DragValue, Frame, Layout, Margin, RichText, Rounding, Stroke, Ui};

use crate::store::{ButtonShape, ThemeConfig};
use crate::ui::atoms::{
    ghost_pill_button, icon_button, icon_label_button, primary_pill_button, toolbar_group,
};
use crate::ui::i18n::Strings;
use crate::ui::icons::Icon;
use crate::ui::tokens::{self, colors, radii, spacing};
use crate::ui::views::AppAction;

use super::{modal_segment_button, paint_top_highlight};

/// 「UI 风格 / Appearance」页主体：按钮形状、5 区域实时配色与精选暗黑预设。
pub(super) fn render_appearance_pane(
    ui: &mut Ui,
    theme: &ThemeConfig,
    s: &Strings,
    actions: &mut Vec<AppAction>,
) {
    ui.label(
        RichText::new(s.settings_section_appearance)
            .size(12.0)
            .strong()
            .color(colors::TEXT_MUTED),
    );
    ui.add_space(spacing::SM + 2.0);

    render_button_shape_card(ui, theme, s, actions);
    ui.add_space(spacing::SM + 2.0);
    render_colors_card(ui, theme, s, actions);
    ui.add_space(spacing::SM + 2.0);
    render_presets_card(ui, theme, s, actions);
}

fn render_card_shell(ui: &mut Ui, add_contents: impl FnOnce(&mut Ui)) {
    let resp = Frame::none()
        .fill(tokens::surface_bg())
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(Rounding::same(radii::MD))
        .inner_margin(Margin::same(spacing::MD))
        .show(ui, |ui| {
            ui.vertical(|ui| {
                ui.set_width(ui.available_width());
                add_contents(ui);
            });
        });

    if ui.is_rect_visible(resp.response.rect) {
        paint_top_highlight(ui.painter(), resp.response.rect, radii::MD);
    }
}

fn render_button_shape_card(
    ui: &mut Ui,
    theme: &ThemeConfig,
    s: &Strings,
    actions: &mut Vec<AppAction>,
) {
    render_card_shell(ui, |ui| {
        ui.horizontal(|ui| {
            ui.label(
                RichText::new(s.settings_shape_label)
                    .size(13.5)
                    .strong()
                    .color(colors::TEXT_PRIMARY),
            );
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                render_shape_selector(ui, theme, s, actions);
            });
        });
        ui.add_space(spacing::XS + 2.0);
        ui.add(
            egui::Label::new(
                RichText::new(s.settings_shape_desc)
                    .size(12.0)
                    .color(colors::TEXT_MUTED),
            )
            .wrap(),
        );
        ui.add_space(spacing::SM);
        render_shape_preview_strip(ui, s);
    });
}

fn render_shape_selector(
    ui: &mut Ui,
    theme: &ThemeConfig,
    s: &Strings,
    actions: &mut Vec<AppAction>,
) {
    // right_to_left 逆序排布，视觉从左到右为 [ 胶囊 | 圆角 | 硬朗 ]
    let choices = [
        (ButtonShape::Sharp, s.settings_shape_sharp),
        (ButtonShape::Rounded, s.settings_shape_rounded),
        (ButtonShape::Pill, s.settings_shape_pill),
    ];
    toolbar_group(ui, |ui| {
        for (shape, label) in choices {
            let active = theme.button_shape == shape;
            if modal_segment_button(ui, label, active).clicked() && !active {
                let mut next = theme.clone();
                next.button_shape = shape;
                actions.push(AppAction::UpdateTheme(next));
            }
        }
    });
}

fn render_shape_preview_strip(ui: &mut Ui, s: &Strings) {
    Frame::none()
        .fill(colors::BG_ELEVATED)
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(Rounding::same(radii::SM))
        .inner_margin(Margin::symmetric(spacing::SM + 2.0, spacing::XS + 2.0))
        .show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = spacing::SM;
                ui.label(
                    RichText::new(s.settings_shape_preview_label)
                        .size(11.5)
                        .color(colors::TEXT_MUTED),
                );
                let _ = primary_pill_button(ui, s.settings_shape_preview_primary, true);
                let _ = icon_label_button(
                    ui,
                    Icon::Sparkles,
                    s.settings_shape_preview_action,
                    "",
                    false,
                );
                let _ = icon_button(ui, Icon::Center, "", false);
            });
        });
}

fn render_colors_card(
    ui: &mut Ui,
    theme: &ThemeConfig,
    s: &Strings,
    actions: &mut Vec<AppAction>,
) {
    render_card_shell(ui, |ui| {
        ui.label(
            RichText::new(s.settings_colors_label)
                .size(13.5)
                .strong()
                .color(colors::TEXT_PRIMARY),
        );
        ui.add_space(spacing::XS);
        ui.add(
            egui::Label::new(
                RichText::new(s.settings_colors_desc)
                    .size(12.0)
                    .color(colors::TEXT_MUTED),
            )
            .wrap(),
        );
        ui.add_space(spacing::SM);

        let mut next = theme.clone();
        let mut changed = false;
        changed |= render_color_row(ui, s.settings_color_title_bar, &mut next.title_bar_bg);
        changed |= render_color_row(ui, s.settings_color_activity_bar, &mut next.activity_bar_bg);
        changed |= render_color_row(ui, s.settings_color_surface, &mut next.surface_bg);
        changed |= render_color_row(ui, s.settings_color_canvas, &mut next.canvas_bg);
        changed |= render_color_row(ui, s.settings_color_accent, &mut next.accent_color);

        if changed {
            actions.push(AppAction::UpdateTheme(next));
        }
    });
}

fn render_color_row(ui: &mut Ui, label: &str, rgb: &mut [u8; 3]) -> bool {
    let mut changed = false;
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::XS + 2.0;
        ui.add_sized(
            [92.0, 22.0],
            egui::Label::new(RichText::new(label).size(12.5).color(colors::TEXT_SECONDARY)),
        );

        if ui.color_edit_button_srgb(rgb).changed() {
            changed = true;
        }

        let hex = format!("#{:02X}{:02X}{:02X}", rgb[0], rgb[1], rgb[2]);
        ui.add_sized(
            [62.0, 22.0],
            egui::Label::new(
                RichText::new(hex)
                    .monospace()
                    .size(11.5)
                    .color(colors::TEXT_MUTED),
            ),
        );

        changed |= render_rgb_channel(ui, "R", &mut rgb[0]);
        changed |= render_rgb_channel(ui, "G", &mut rgb[1]);
        changed |= render_rgb_channel(ui, "B", &mut rgb[2]);
    });
    ui.add_space(3.0);
    changed
}

fn render_rgb_channel(ui: &mut Ui, channel: &str, value: &mut u8) -> bool {
    ui.label(
        RichText::new(channel)
            .monospace()
            .size(11.0)
            .color(colors::TEXT_MUTED),
    );
    ui.add(
        DragValue::new(value)
            .range(0..=255)
            .speed(1.0)
            .fixed_decimals(0),
    )
    .changed()
}

fn render_presets_card(
    ui: &mut Ui,
    theme: &ThemeConfig,
    s: &Strings,
    actions: &mut Vec<AppAction>,
) {
    render_card_shell(ui, |ui| {
        ui.label(
            RichText::new(s.settings_presets_label)
                .size(13.5)
                .strong()
                .color(colors::TEXT_PRIMARY),
        );
        ui.add_space(spacing::XS);
        ui.add(
            egui::Label::new(
                RichText::new(s.settings_presets_desc)
                    .size(12.0)
                    .color(colors::TEXT_MUTED),
            )
            .wrap(),
        );
        ui.add_space(spacing::SM);
        render_preset_buttons(ui, theme, s, actions);
    });
}

fn render_preset_buttons(
    ui: &mut Ui,
    theme: &ThemeConfig,
    s: &Strings,
    actions: &mut Vec<AppAction>,
) {
    let presets = [
        (s.settings_preset_x_dark, ThemeConfig::preset_x_dark()),
        (s.settings_preset_linear_slate, ThemeConfig::preset_linear_slate()),
        (s.settings_preset_obsidian, ThemeConfig::preset_obsidian()),
    ];

    ui.horizontal_wrapped(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::XS + 2.0;
        for (label, cfg) in presets {
            let active = *theme == cfg;
            if ghost_pill_button(ui, label, active).clicked() && !active {
                actions.push(AppAction::UpdateTheme(cfg));
            }
        }
        let is_default = *theme == ThemeConfig::default();
        ui.add_enabled_ui(!is_default, |ui| {
            if icon_label_button(ui, Icon::Refresh, s.settings_reset_defaults, "", false).clicked()
            {
                actions.push(AppAction::UpdateTheme(ThemeConfig::default()));
            }
        });
    });
}
