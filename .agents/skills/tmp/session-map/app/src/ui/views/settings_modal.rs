use egui::{
    pos2, vec2, Align, Align2, Area, Color32, CursorIcon, FontId, Frame, Id, Layout, Margin, Order,
    Painter, Rect, Response, RichText, Rounding, Sense, Stroke, Ui, Vec2,
};

use crate::ui::atoms::{icon_button, toolbar_group};
use crate::ui::i18n::{strings, Locale};
use crate::ui::icons::{icon_view, paint_icon, Icon};
use crate::ui::tokens::{colors, radii, spacing};
use crate::ui::views::AppAction;

const MODAL_WIDTH: f32 = 520.0;
const MODAL_MIN_HEIGHT: f32 = 280.0;
const SIDEBAR_WIDTH: f32 = 136.0;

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

/// 居中 X Dark 设置模态弹窗（带半透明暗色遮罩、左侧分类导航栏与右侧设置列表）。
pub fn render_settings_modal(ctx: &egui::Context, locale: Locale, actions: &mut Vec<AppAction>) {
    let s = strings(locale);
    let screen_rect = ctx.screen_rect();

    // ── 1. 半透明暗色背景遮罩（点击遮罩外部关闭设置） ──
    Area::new(Id::new("settings_modal_backdrop"))
        .order(Order::Foreground)
        .fixed_pos(screen_rect.min)
        .interactable(true)
        .show(ctx, |ui| {
            let (rect, resp) = ui.allocate_exact_size(screen_rect.size(), Sense::click());
            ui.painter().rect_filled(
                rect,
                Rounding::ZERO,
                colors::with_alpha(colors::BG_VOID, 176),
            );
            if resp.clicked() {
                actions.push(AppAction::ToggleSettings);
            }
        });

    // ── 2. 居中精致 X Dark 设置卡片 ──
    let card_width = MODAL_WIDTH.min((screen_rect.width() - 32.0).max(320.0));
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
                    ui.set_min_height(MODAL_MIN_HEIGHT);

                    // ── 顶栏：Settings 图标 + 标题 + 右侧关闭按钮 ──
                    Frame::none()
                        .inner_margin(Margin::symmetric(spacing::LG, spacing::MD))
                        .show(ui, |ui| {
                            ui.horizontal(|ui| {
                                ui.spacing_mut().item_spacing.x = spacing::SM;
                                icon_view(ui, Icon::Settings, 16.0, colors::NODE_ACTIVE_TOPIC);
                                ui.label(
                                    RichText::new(s.settings_title)
                                        .size(15.0)
                                        .strong()
                                        .color(colors::TEXT_PRIMARY),
                                );
                                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                    if icon_button(ui, Icon::Close, s.settings_close_tip, false)
                                        .clicked()
                                    {
                                        actions.push(AppAction::ToggleSettings);
                                    }
                                });
                            });
                        });

                    // 顶栏底部分割线
                    let (_, sep_rect) = ui.allocate_space(vec2(card_width, 1.0));
                    if ui.is_rect_visible(sep_rect) {
                        ui.painter().line_segment(
                            [sep_rect.left_center(), sep_rect.right_center()],
                            Stroke::new(1.0, colors::DIVIDER),
                        );
                    }

                    // ── 左右两栏主体 ──
                    let body_height = MODAL_MIN_HEIGHT - 56.0;
                    ui.horizontal_top(|ui| {
                        ui.spacing_mut().item_spacing.x = 0.0;

                        // 左侧导航栏（当前激活「通用 / General」，预留未来扩展）
                        Frame::none()
                            .fill(colors::BG_SURFACE)
                            .rounding(Rounding {
                                nw: 0.0,
                                ne: 0.0,
                                sw: radii::LG,
                                se: 0.0,
                            })
                            .inner_margin(Margin::symmetric(spacing::SM, spacing::MD))
                            .show(ui, |ui| {
                                ui.vertical(|ui| {
                                    ui.set_width(SIDEBAR_WIDTH - spacing::SM * 2.0);
                                    ui.set_min_height(body_height);
                                    render_nav_item(
                                        ui,
                                        Icon::Settings,
                                        s.settings_nav_general,
                                        true,
                                    );
                                });
                            });

                        // 垂直 1px 分割线
                        let (_, vsep_rect) =
                            ui.allocate_space(vec2(1.0, body_height + spacing::MD * 2.0));
                        if ui.is_rect_visible(vsep_rect) {
                            ui.painter().line_segment(
                                [vsep_rect.center_top(), vsep_rect.center_bottom()],
                                Stroke::new(1.0, colors::DIVIDER),
                            );
                        }

                        // 右侧设置列表（显式 vertical，避免继承外层 horizontal_top 导致元素横排挤扁）
                        let right_inner_w = (card_width - SIDEBAR_WIDTH - 1.0 - spacing::LG * 2.0)
                            .max(180.0);
                        Frame::none()
                            .inner_margin(Margin::symmetric(spacing::LG, spacing::MD))
                            .show(ui, |ui| {
                                ui.vertical(|ui| {
                                    ui.set_width(right_inner_w);
                                    ui.set_min_height(body_height);

                                    ui.label(
                                        RichText::new(s.settings_section_general)
                                            .size(12.0)
                                            .strong()
                                            .color(colors::TEXT_MUTED),
                                    );

                                    ui.add_space(spacing::SM + 2.0);

                                    // 首项：界面语言 / Language + [ 中文 | English ] 双段胶囊
                                    let row_resp = Frame::none()
                                        .fill(colors::BG_SURFACE)
                                        .stroke(Stroke::new(1.0, colors::DIVIDER))
                                        .rounding(Rounding::same(radii::MD))
                                        .inner_margin(Margin::symmetric(spacing::MD, spacing::MD))
                                        .show(ui, |ui| {
                                            ui.vertical(|ui| {
                                                ui.set_width(ui.available_width());
                                                ui.horizontal(|ui| {
                                                    ui.label(
                                                        RichText::new(s.settings_language_label)
                                                            .size(13.5)
                                                            .strong()
                                                            .color(colors::TEXT_PRIMARY),
                                                    );

                                                    ui.with_layout(
                                                        Layout::right_to_left(Align::Center),
                                                        |ui| {
                                                            // right_to_left 下先放 English 再放 中文，视觉从左到右为 [ 中文 | English ]
                                                            toolbar_group(ui, |ui| {
                                                                let is_en = locale == Locale::EnUs;
                                                                let is_zh = locale == Locale::ZhCn;

                                                                if modal_segment_button(
                                                                    ui,
                                                                    s.settings_lang_en,
                                                                    is_en,
                                                                )
                                                                .clicked()
                                                                    && !is_en
                                                                {
                                                                    actions.push(
                                                                        AppAction::SetLocale(
                                                                            Locale::EnUs,
                                                                        ),
                                                                    );
                                                                }

                                                                if modal_segment_button(
                                                                    ui,
                                                                    s.settings_lang_zh,
                                                                    is_zh,
                                                                )
                                                                .clicked()
                                                                    && !is_zh
                                                                {
                                                                    actions.push(
                                                                        AppAction::SetLocale(
                                                                            Locale::ZhCn,
                                                                        ),
                                                                    );
                                                                }
                                                            });
                                                        },
                                                    );
                                                });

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
                                        paint_top_highlight(
                                            ui.painter(),
                                            row_resp.response.rect,
                                            radii::MD,
                                        );
                                    }
                                });
                            });
                    });
                });

            // 顶部 1px 玻璃微高光
            if ui.is_rect_visible(card_resp.response.rect) {
                paint_top_highlight(ui.painter(), card_resp.response.rect, radii::LG);
            }
        });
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
        if active {
            let bar = Rect::from_min_max(
                pos2(rect.left() + 1.5, rect.top() + 5.0),
                pos2(rect.left() + 4.0, rect.bottom() - 5.0),
            );
            painter.rect_filled(bar, Rounding::same(1.5), colors::NODE_ACTIVE_TOPIC);
            paint_top_highlight(painter, rect, radii::SM);
        }

        let icon_color = if active {
            colors::NODE_ACTIVE_TOPIC
        } else {
            colors::TEXT_MUTED
        };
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

/// 模态框内双段胶囊切换按钮（与顶栏/抽屉 `toolbar_group` 风格一致）。
fn modal_segment_button(ui: &mut Ui, label: &str, active: bool) -> Response {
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

        let painter = ui.painter();
        if bg != Color32::TRANSPARENT {
            painter.rect_filled(rect, Rounding::same(radii::PILL), bg);
        }
        if draw_highlight {
            paint_top_highlight(painter, rect, rect.height() * 0.45);
        }
        painter.text(rect.center(), Align2::CENTER_CENTER, label, font, fg);
    }

    response
}
