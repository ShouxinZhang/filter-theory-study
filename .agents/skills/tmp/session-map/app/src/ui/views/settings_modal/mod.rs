mod appearance;

use egui::{
    pos2, vec2, Align, Align2, Area, Color32, CursorIcon, FontId, Frame, Id, Layout, Margin, Order,
    Painter, Rect, Response, RichText, Rounding, ScrollArea, Sense, Stroke, Ui, Vec2,
};

use crate::store::ThemeConfig;
use crate::ui::atoms::{icon_button, toolbar_group};
use crate::ui::i18n::{strings, Locale, Strings};
use crate::ui::icons::{icon_view, paint_icon, Icon};
use crate::ui::tokens::{self, colors, radii, spacing};
use crate::ui::views::AppAction;

const MODAL_WIDTH: f32 = 620.0;
const MODAL_HEIGHT: f32 = 440.0;
const SIDEBAR_WIDTH: f32 = 148.0;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum SettingsTab {
    #[default]
    General,
    Appearance,
}

/// 居中 X Dark 设置模态弹窗（扁平模块化骨架，各子块 ≤ 4 层缩进）。
pub fn render_settings_modal(
    ctx: &egui::Context,
    locale: Locale,
    theme: &ThemeConfig,
    active_tab: &mut SettingsTab,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    let screen_rect = ctx.screen_rect();
    let card_width = MODAL_WIDTH.min((screen_rect.width() - 32.0).max(360.0));
    let card_height = MODAL_HEIGHT.min((screen_rect.height() - 48.0).max(300.0));

    render_backdrop(ctx, screen_rect, actions);
    render_modal_card(ctx, card_width, card_height, locale, theme, active_tab, s, actions);
}

fn render_backdrop(ctx: &egui::Context, screen_rect: Rect, actions: &mut Vec<AppAction>) {
    Area::new(Id::new("settings_modal_backdrop"))
        .order(Order::Middle)
        .fixed_pos(screen_rect.min)
        .interactable(true)
        .show(ctx, |ui| {
            let (rect, resp) = ui.allocate_exact_size(screen_rect.size(), Sense::click());
            let bg = colors::with_alpha(colors::BG_VOID, 176);
            ui.painter().rect_filled(rect, Rounding::ZERO, bg);
            if resp.clicked() {
                actions.push(AppAction::ToggleSettings);
            }
        });
}

#[allow(clippy::too_many_arguments)]
fn render_modal_card(
    ctx: &egui::Context,
    card_width: f32,
    card_height: f32,
    locale: Locale,
    theme: &ThemeConfig,
    active_tab: &mut SettingsTab,
    s: &Strings,
    actions: &mut Vec<AppAction>,
) {
    let shadow = egui::epaint::Shadow {
        offset: vec2(0.0, 14.0),
        blur: 32.0,
        spread: 0.0,
        color: colors::CARD_SHADOW,
    };

    Area::new(Id::new("settings_modal_card"))
        .order(Order::Foreground)
        .anchor(Align2::CENTER_CENTER, Vec2::ZERO)
        .interactable(true)
        .show(ctx, |ui| {
            let card_resp = Frame::none()
                .fill(colors::BG_ELEVATED)
                .stroke(Stroke::new(1.0, colors::NODE_TOPIC_BORDER))
                .rounding(Rounding::same(radii::LG))
                .shadow(shadow)
                .inner_margin(Margin::ZERO)
                .show(ui, |ui| {
                    ui.set_width(card_width);
                    ui.set_min_height(card_height);
                    render_modal_header(ui, card_width, s, actions);
                    render_modal_body(
                        ui,
                        card_width,
                        card_height,
                        locale,
                        theme,
                        active_tab,
                        s,
                        actions,
                    );
                });

            if ui.is_rect_visible(card_resp.response.rect) {
                paint_top_highlight(ui.painter(), card_resp.response.rect, radii::LG);
            }
        });
}

fn render_modal_header(ui: &mut Ui, card_width: f32, s: &Strings, actions: &mut Vec<AppAction>) {
    Frame::none()
        .inner_margin(Margin::symmetric(spacing::LG, spacing::MD))
        .show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = spacing::SM;
                icon_view(ui, Icon::Settings, 16.0, tokens::accent_color());
                ui.label(
                    RichText::new(s.settings_title)
                        .size(15.0)
                        .strong()
                        .color(colors::TEXT_PRIMARY),
                );
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if icon_button(ui, Icon::Close, s.settings_close_tip, false).clicked() {
                        actions.push(AppAction::ToggleSettings);
                    }
                });
            });
        });

    let (_, sep_rect) = ui.allocate_space(vec2(card_width, 1.0));
    if ui.is_rect_visible(sep_rect) {
        ui.painter().line_segment(
            [sep_rect.left_center(), sep_rect.right_center()],
            Stroke::new(1.0, colors::DIVIDER),
        );
    }
}

#[allow(clippy::too_many_arguments)]
fn render_modal_body(
    ui: &mut Ui,
    card_width: f32,
    card_height: f32,
    locale: Locale,
    theme: &ThemeConfig,
    active_tab: &mut SettingsTab,
    s: &Strings,
    actions: &mut Vec<AppAction>,
) {
    let body_height = (card_height - 56.0).max(200.0);
    let right_inner_w = (card_width - SIDEBAR_WIDTH - 1.0 - spacing::LG * 2.0).max(200.0);

    ui.horizontal_top(|ui| {
        ui.spacing_mut().item_spacing.x = 0.0;
        render_sidebar(ui, body_height, active_tab, s);
        paint_vertical_divider(ui, body_height + spacing::MD * 2.0);
        render_right_scroll_pane(ui, right_inner_w, body_height, locale, theme, *active_tab, s, actions);
    });
}

fn render_sidebar(ui: &mut Ui, body_height: f32, active_tab: &mut SettingsTab, s: &Strings) {
    let rounding = Rounding {
        nw: 0.0,
        ne: 0.0,
        sw: radii::LG,
        se: 0.0,
    };
    Frame::none()
        .fill(tokens::surface_bg())
        .rounding(rounding)
        .inner_margin(Margin::symmetric(spacing::SM, spacing::MD))
        .show(ui, |ui| {
            ui.vertical(|ui| {
                ui.set_width(SIDEBAR_WIDTH - spacing::SM * 2.0);
                ui.set_min_height(body_height);
                ui.spacing_mut().item_spacing.y = spacing::XS;
                if render_nav_item(
                    ui,
                    Icon::Settings,
                    s.settings_nav_general,
                    *active_tab == SettingsTab::General,
                )
                .clicked()
                {
                    *active_tab = SettingsTab::General;
                }
                if render_nav_item(
                    ui,
                    Icon::Sparkles,
                    s.settings_nav_appearance,
                    *active_tab == SettingsTab::Appearance,
                )
                .clicked()
                {
                    *active_tab = SettingsTab::Appearance;
                }
            });
        });
}

#[allow(clippy::too_many_arguments)]
fn render_right_scroll_pane(
    ui: &mut Ui,
    inner_width: f32,
    body_height: f32,
    locale: Locale,
    theme: &ThemeConfig,
    active_tab: SettingsTab,
    s: &Strings,
    actions: &mut Vec<AppAction>,
) {
    Frame::none()
        .inner_margin(Margin::symmetric(spacing::LG, spacing::MD))
        .show(ui, |ui| {
            ui.vertical(|ui| {
                ui.set_width(inner_width);
                ui.set_min_height(body_height);
                render_right_scroll_body(ui, inner_width, body_height, locale, theme, active_tab, s, actions);
            });
        });
}

#[allow(clippy::too_many_arguments)]
fn render_right_scroll_body(
    ui: &mut Ui,
    inner_width: f32,
    body_height: f32,
    locale: Locale,
    theme: &ThemeConfig,
    active_tab: SettingsTab,
    s: &Strings,
    actions: &mut Vec<AppAction>,
) {
    ScrollArea::vertical()
        .id_salt("settings_content_scroll")
        .max_height(body_height)
        .auto_shrink([false, false])
        .show(ui, |ui| {
            ui.vertical(|ui| {
                ui.set_width(inner_width);
                match active_tab {
                    SettingsTab::General => render_general_pane(ui, locale, s, actions),
                    SettingsTab::Appearance => {
                        appearance::render_appearance_pane(ui, theme, s, actions);
                    }
                }
            });
        });
}

fn render_general_pane(ui: &mut Ui, locale: Locale, s: &Strings, actions: &mut Vec<AppAction>) {
    ui.label(
        RichText::new(s.settings_section_general)
            .size(12.0)
            .strong()
            .color(colors::TEXT_MUTED),
    );
    ui.add_space(spacing::SM + 2.0);
    render_language_row(ui, locale, s, actions);
}

fn render_language_row(ui: &mut Ui, locale: Locale, s: &Strings, actions: &mut Vec<AppAction>) {
    let row_resp = Frame::none()
        .fill(tokens::surface_bg())
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(Rounding::same(radii::MD))
        .inner_margin(Margin::same(spacing::MD))
        .show(ui, |ui| {
            ui.vertical(|ui| {
                ui.set_width(ui.available_width());
                render_language_header(ui, locale, s, actions);
                ui.add_space(spacing::XS + 2.0);
                ui.add(
                    egui::Label::new(
                        RichText::new(s.settings_language_desc)
                            .size(12.0)
                            .color(colors::TEXT_MUTED),
                    )
                    .wrap(),
                );
            });
        });

    if ui.is_rect_visible(row_resp.response.rect) {
        paint_top_highlight(ui.painter(), row_resp.response.rect, radii::MD);
    }
}

fn render_language_header(ui: &mut Ui, locale: Locale, s: &Strings, actions: &mut Vec<AppAction>) {
    ui.horizontal(|ui| {
        ui.label(
            RichText::new(s.settings_language_label)
                .size(13.5)
                .strong()
                .color(colors::TEXT_PRIMARY),
        );
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            render_locale_toggle(ui, locale, s, actions);
        });
    });
}

fn render_locale_toggle(ui: &mut Ui, locale: Locale, s: &Strings, actions: &mut Vec<AppAction>) {
    // right_to_left 下先放 English 再放 中文，视觉从左到右为 [ 中文 | English ]
    toolbar_group(ui, |ui| {
        let is_en = locale == Locale::EnUs;
        if modal_segment_button(ui, s.settings_lang_en, is_en).clicked() && !is_en {
            actions.push(AppAction::SetLocale(Locale::EnUs));
        }
        let is_zh = locale == Locale::ZhCn;
        if modal_segment_button(ui, s.settings_lang_zh, is_zh).clicked() && !is_zh {
            actions.push(AppAction::SetLocale(Locale::ZhCn));
        }
    });
}

fn paint_vertical_divider(ui: &mut Ui, height: f32) {
    let (_, rect) = ui.allocate_space(vec2(1.0, height));
    if ui.is_rect_visible(rect) {
        ui.painter().line_segment(
            [rect.center_top(), rect.center_bottom()],
            Stroke::new(1.0, colors::DIVIDER),
        );
    }
}

#[inline]
pub(super) fn paint_top_highlight(painter: &Painter, rect: Rect, inset_x: f32) {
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

fn render_nav_item(ui: &mut Ui, icon: Icon, label: &str, active: bool) -> Response {
    let desired = vec2(ui.available_width(), 30.0);
    let (rect, resp) = ui.allocate_exact_size(desired, Sense::click());

    if resp.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    if ui.is_rect_visible(rect) {
        let painter = ui.painter();
        let bg = if active {
            colors::BG_ACTIVE_ROW
        } else if resp.hovered() {
            colors::BG_HOVER
        } else {
            Color32::TRANSPARENT
        };
        if bg != Color32::TRANSPARENT {
            painter.rect_filled(rect, Rounding::same(radii::SM), bg);
        }
        let accent = tokens::accent_color();
        if active {
            let bar = Rect::from_min_max(
                pos2(rect.left() + 1.5, rect.top() + 5.0),
                pos2(rect.left() + 4.0, rect.bottom() - 5.0),
            );
            painter.rect_filled(bar, Rounding::same(1.5), accent);
            paint_top_highlight(painter, rect, radii::SM);
        }

        let icon_color = if active { accent } else { colors::TEXT_MUTED };
        let icon_rect = Rect::from_center_size(
            pos2(rect.left() + 18.0, rect.center().y),
            Vec2::splat(13.5),
        );
        paint_icon(painter, icon_rect, icon, icon_color);

        let text_color = if active {
            colors::TEXT_PRIMARY
        } else {
            colors::TEXT_SECONDARY
        };
        painter.text(
            pos2(icon_rect.right() + 8.0, rect.center().y),
            Align2::LEFT_CENTER,
            label,
            FontId::proportional(13.0),
            text_color,
        );
    }

    resp
}

/// 模态框内分段切换按钮（跟随运行时按钮形状令牌）。
pub(super) fn modal_segment_button(ui: &mut Ui, label: &str, active: bool) -> Response {
    let font = FontId::proportional(12.0);
    let galley = ui
        .painter()
        .layout_no_wrap(label.to_owned(), font.clone(), colors::TEXT_PRIMARY);
    let desired = Vec2::new((galley.size().x + 20.0).max(52.0), 24.0);
    let (rect, response) = ui.allocate_exact_size(desired, Sense::click());

    if response.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    if ui.is_rect_visible(rect) {
        let hovered = response.hovered();
        let pressed = response.is_pointer_button_down_on();
        let (bg, fg, draw_highlight) = if active {
            let bg = if pressed {
                colors::PILL_ACTIVE_PRESS
            } else if hovered {
                colors::PILL_ACTIVE_HOVER
            } else {
                colors::PILL_ACTIVE_BG
            };
            (bg, colors::PILL_ACTIVE_FG, false)
        } else if pressed {
            (colors::BG_PRESS, colors::TEXT_PRIMARY, false)
        } else if hovered {
            (colors::BG_HOVER, colors::TEXT_PRIMARY, true)
        } else {
            (Color32::TRANSPARENT, colors::PILL_INACTIVE_FG, false)
        };

        let rounding = tokens::button_rounding(rect.height());
        let painter = ui.painter();
        if bg != Color32::TRANSPARENT {
            painter.rect_filled(rect, rounding, bg);
        }
        if draw_highlight {
            paint_top_highlight(painter, rect, rounding.nw.min(rect.height() * 0.45));
        }
        painter.text(rect.center(), Align2::CENTER_CENTER, label, font, fg);
    }

    response
}
