use egui::{
    pos2, vec2, Align2, Area, Color32, CursorIcon, FontId, Frame, Id, Key, Margin, Order, Pos2,
    Rect, Response, Rounding, Sense, Stroke, TextEdit, Ui, Vec2,
};

use crate::layout::{GraphLayout, LayoutMode};
use crate::model::GraphDoc;
use crate::ui::i18n::{fmt_canvas_link_banner, strings, Locale};
use crate::ui::icons::{paint_icon, Icon};
use crate::ui::tokens::{colors, radii, spacing};
use crate::ui::views::AppAction;

use super::viewport::{
    first_non_empty_line, truncate_chars, world_to_screen, zoom_around_screen_point,
};
use super::CanvasState;

/// 连线模式顶部状态提示胶囊。
pub(super) fn render_link_mode_banner(
    ui: &mut Ui,
    viewport: Rect,
    doc: &GraphDoc,
    src_id: &str,
    state: &mut CanvasState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let src_title = doc
        .nodes
        .get(src_id)
        .map(|n| truncate_chars(first_non_empty_line(&n.title, src_id), 16))
        .unwrap_or_else(|| src_id.to_string());

    let anchor = pos2(viewport.center().x, viewport.top() + spacing::MD);
    Area::new(Id::new("canvas_link_mode_banner"))
        .order(Order::Foreground)
        .pivot(Align2::CENTER_TOP)
        .fixed_pos(anchor)
        .show(ui.ctx(), |ui| {
            Frame::none()
                .fill(colors::BG_ELEVATED)
                .stroke(Stroke::new(1.0, colors::CROSS_LINK))
                .rounding(Rounding::same(radii::PILL))
                .inner_margin(Margin::symmetric(14.0, 6.0))
                .show(ui, |ui| {
                    render_link_mode_banner_row(ui, &src_title, state, locale, actions);
                });
        });
}

fn render_link_mode_banner_row(
    ui: &mut Ui,
    src_title: &str,
    state: &mut CanvasState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::SM;
        let (icon_rect, _) = ui.allocate_exact_size(Vec2::splat(14.0), Sense::hover());
        paint_icon(ui.painter(), icon_rect, Icon::Link, colors::CROSS_LINK);
        ui.colored_label(
            colors::TEXT_PRIMARY,
            fmt_canvas_link_banner(locale, src_title),
        );
        if ui.small_button(s.canvas_cancel).clicked() {
            state.pending_link_target = None;
            state.link_label_draft.clear();
            actions.push(AppAction::CancelLinkMode);
        }
    });
}

/// 连线模式下点击目标节点后弹出的紧凑内联短标签确认浮条。
#[allow(clippy::too_many_arguments)]
pub(super) fn render_link_confirm_popover(
    ui: &mut Ui,
    viewport: Rect,
    doc: &GraphDoc,
    layout: &GraphLayout,
    src_id: &str,
    target_id: &str,
    state: &mut CanvasState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let anchor = compute_link_popover_anchor(viewport, layout, src_id, target_id, state);
    let target_title = doc
        .nodes
        .get(target_id)
        .map(|n| truncate_chars(first_non_empty_line(&n.title, target_id), 14))
        .unwrap_or_else(|| target_id.to_string());

    Area::new(Id::new("canvas_link_confirm_popover"))
        .order(Order::Foreground)
        .pivot(Align2::CENTER_CENTER)
        .fixed_pos(anchor)
        .show(ui.ctx(), |ui| {
            Frame::none()
                .fill(colors::BG_ELEVATED)
                .stroke(Stroke::new(1.2, colors::CROSS_LINK))
                .rounding(Rounding::same(radii::MD))
                .inner_margin(Margin::symmetric(10.0, 8.0))
                .show(ui, |ui| {
                    render_link_confirm_row(
                        ui,
                        src_id,
                        target_id,
                        &target_title,
                        state,
                        locale,
                        actions,
                    );
                });
        });
}

fn compute_link_popover_anchor(
    viewport: Rect,
    layout: &GraphLayout,
    src_id: &str,
    target_id: &str,
    state: &CanvasState,
) -> Pos2 {
    match (layout.placements.get(src_id), layout.placements.get(target_id)) {
        (Some(s), Some(t)) => {
            let mid_world = [
                (s.pos[0] + s.size[0] * 0.5 + t.pos[0] + t.size[0] * 0.5) * 0.5,
                (s.pos[1] + s.size[1] * 0.5 + t.pos[1] + t.size[1] * 0.5) * 0.5,
            ];
            let p = world_to_screen(viewport, state, mid_world);
            pos2(
                p.x.clamp(
                    viewport.left() + 180.0,
                    (viewport.right() - 180.0).max(viewport.left() + 180.0),
                ),
                (p.y - 32.0).clamp(
                    viewport.top() + 58.0,
                    (viewport.bottom() - 56.0).max(viewport.top() + 58.0),
                ),
            )
        }
        _ => viewport.center(),
    }
}

fn render_link_confirm_row(
    ui: &mut Ui,
    src_id: &str,
    target_id: &str,
    target_title: &str,
    state: &mut CanvasState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::XS;
        ui.colored_label(colors::CROSS_LINK, format!("→ {target_title}"));

        let edit_resp = ui.add(
            TextEdit::singleline(&mut state.link_label_draft)
                .desired_width(156.0)
                .hint_text(s.canvas_link_label_hint),
        );
        if !edit_resp.has_focus() && !ui.input(|i| i.pointer.any_down()) {
            edit_resp.request_focus();
        }

        let enter_commit = edit_resp.lost_focus() && ui.input(|i| i.key_pressed(Key::Enter));
        let confirm_btn = egui::Button::new(
            egui::RichText::new(s.canvas_confirm).color(colors::PILL_ACTIVE_FG),
        )
        .fill(colors::PILL_ACTIVE_BG)
        .rounding(Rounding::same(radii::SM));

        if enter_commit || ui.add(confirm_btn).clicked() {
            let label = state.link_label_draft.trim().to_string();
            actions.push(AppAction::CompleteLink {
                from: src_id.to_string(),
                to: target_id.to_string(),
                label,
            });
            state.pending_link_target = None;
            state.link_label_draft.clear();
        }

        if ui.small_button("×").clicked() {
            state.pending_link_target = None;
            state.link_label_draft.clear();
            actions.push(AppAction::CancelLinkMode);
        }
    });
}

fn floating_hud_frame() -> Frame {
    let shadow = egui::epaint::Shadow {
        offset: vec2(0.0, 4.0),
        blur: 14.0,
        spread: 0.0,
        color: colors::CARD_SHADOW,
    };
    Frame::none()
        .fill(colors::with_alpha(colors::TOOLBAR_GROUP_BG, 0xEC))
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(Rounding::same(radii::PILL))
        .shadow(shadow)
        .inner_margin(Margin::symmetric(7.0, 4.0))
}

/// 画布左下角悬浮控制条：布局切换（横向/纵向）、跨枝连线显隐与连线模式开关。
#[allow(clippy::too_many_arguments)]
pub(super) fn render_canvas_left_hud(
    ui: &mut Ui,
    viewport: Rect,
    doc: &GraphDoc,
    layout_mode: LayoutMode,
    selected_node: Option<&str>,
    link_source: Option<&str>,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    if viewport.width() < 120.0 || viewport.height() < 60.0 {
        return;
    }

    let anchor = pos2(viewport.left() + 14.0, viewport.bottom() - 14.0);
    Area::new(Id::new("canvas_floating_left_hud"))
        .order(Order::Foreground)
        .pivot(Align2::LEFT_BOTTOM)
        .fixed_pos(anchor)
        .interactable(true)
        .show(ui.ctx(), |ui| {
            floating_hud_frame().show(ui, |ui| {
                render_left_hud_controls(
                    ui,
                    doc,
                    layout_mode,
                    selected_node,
                    link_source,
                    locale,
                    actions,
                );
            });
        });
}

fn render_left_hud_controls(
    ui: &mut Ui,
    doc: &GraphDoc,
    layout_mode: LayoutMode,
    selected_node: Option<&str>,
    link_source: Option<&str>,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    let is_h = layout_mode == LayoutMode::HorizontalMindMap;
    let is_v = layout_mode == LayoutMode::VerticalTree;
    let link_mode_active = link_source.is_some();

    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = 2.0;

        if hud_segment_button(ui, s.top_bar_layout_horizontal, is_h)
            .on_hover_text(s.top_bar_layout_horizontal_tip)
            .clicked()
            && !is_h
        {
            actions.push(AppAction::SetLayoutMode(LayoutMode::HorizontalMindMap));
        }

        if hud_segment_button(ui, s.top_bar_layout_vertical, is_v)
            .on_hover_text(s.top_bar_layout_vertical_tip)
            .clicked()
            && !is_v
        {
            actions.push(AppAction::SetLayoutMode(LayoutMode::VerticalTree));
        }

        paint_hud_separator(ui);

        let cross_icon = if doc.show_cross_links { Icon::Eye } else { Icon::EyeOff };
        let cross_tip = if doc.show_cross_links {
            s.top_bar_hide_cross_links_tip
        } else {
            s.top_bar_show_cross_links_tip
        };
        if hud_icon_label_button(
            ui,
            cross_icon,
            s.top_bar_cross_links,
            cross_tip,
            doc.show_cross_links,
        )
        .clicked()
        {
            actions.push(AppAction::ToggleShowCrossLinks);
        }

        let link_tip = if link_mode_active {
            s.top_bar_exit_link_mode_tip
        } else {
            s.top_bar_enter_link_mode_tip
        };
        if hud_toggle_icon_button(ui, Icon::Link, link_tip, link_mode_active).clicked() {
            if link_mode_active {
                actions.push(AppAction::CancelLinkMode);
            } else {
                let source_id = resolve_link_source_id(doc, selected_node);
                actions.push(AppAction::StartLinkFrom(source_id));
            }
        }
    });
}

fn resolve_link_source_id(doc: &GraphDoc, selected_node: Option<&str>) -> String {
    selected_node
        .filter(|id| doc.nodes.contains_key(*id))
        .map(str::to_string)
        .or_else(|| {
            (!doc.active_topic_id.is_empty() && doc.nodes.contains_key(&doc.active_topic_id))
                .then(|| doc.active_topic_id.clone())
        })
        .unwrap_or_else(|| doc.root_id.clone())
}

fn hud_segment_button(ui: &mut Ui, label: &str, active: bool) -> Response {
    let font = FontId::proportional(11.5);
    let galley = ui
        .painter()
        .layout_no_wrap(label.to_owned(), font.clone(), colors::TEXT_PRIMARY);
    let desired = Vec2::new((galley.size().x + 16.0).max(40.0), 24.0);
    let (rect, resp) = ui.allocate_exact_size(desired, Sense::click());

    if resp.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    if ui.is_rect_visible(rect) {
        let (bg, fg) = hud_toggle_colors(active, resp.hovered(), resp.is_pointer_button_down_on());
        let painter = ui.painter();
        if bg != Color32::TRANSPARENT {
            painter.rect_filled(rect, Rounding::same(radii::PILL), bg);
        }
        painter.text(rect.center(), Align2::CENTER_CENTER, label, font, fg);
    }

    resp
}

fn hud_icon_label_button(
    ui: &mut Ui,
    icon: Icon,
    label: &str,
    tooltip: &str,
    active: bool,
) -> Response {
    let font = FontId::proportional(11.5);
    let galley = ui
        .painter()
        .layout_no_wrap(label.to_owned(), font.clone(), colors::TEXT_PRIMARY);
    let (icon_size, gap, pad_x) = (13.0, 5.0, 9.0);
    let desired = Vec2::new(pad_x * 2.0 + icon_size + gap + galley.size().x, 24.0);
    let (rect, resp) = ui.allocate_exact_size(desired, Sense::click());

    if resp.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    if ui.is_rect_visible(rect) {
        let (bg, fg) = hud_toggle_colors(active, resp.hovered(), resp.is_pointer_button_down_on());
        let painter = ui.painter();
        if bg != Color32::TRANSPARENT {
            painter.rect_filled(rect, Rounding::same(radii::PILL), bg);
        }
        let icon_center = pos2(rect.left() + pad_x + icon_size * 0.5, rect.center().y);
        paint_icon(
            painter,
            Rect::from_center_size(icon_center, Vec2::splat(icon_size)),
            icon,
            fg,
        );
        let text_pos = pos2(rect.left() + pad_x + icon_size + gap, rect.center().y);
        painter.text(text_pos, Align2::LEFT_CENTER, label, font, fg);
    }

    resp.on_hover_text(tooltip)
}

fn hud_toggle_icon_button(ui: &mut Ui, icon: Icon, tooltip: &str, active: bool) -> Response {
    let (rect, resp) = ui.allocate_exact_size(Vec2::splat(24.0), Sense::click());
    if resp.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }
    if ui.is_rect_visible(rect) {
        let (bg, fg) = hud_toggle_colors(active, resp.hovered(), resp.is_pointer_button_down_on());
        if bg != Color32::TRANSPARENT {
            ui.painter().rect_filled(rect, Rounding::same(radii::PILL), bg);
        }
        paint_icon(ui.painter(), rect.shrink(5.0), icon, fg);
    }
    resp.on_hover_text(tooltip)
}

fn hud_toggle_colors(active: bool, hovered: bool, pressed: bool) -> (Color32, Color32) {
    if active {
        let bg = if pressed {
            colors::PILL_ACTIVE_PRESS
        } else if hovered {
            colors::PILL_ACTIVE_HOVER
        } else {
            colors::PILL_ACTIVE_BG
        };
        (bg, colors::PILL_ACTIVE_FG)
    } else if pressed {
        (colors::BG_PRESS, colors::TEXT_PRIMARY)
    } else if hovered {
        (colors::BG_HOVER, colors::TEXT_PRIMARY)
    } else {
        (Color32::TRANSPARENT, colors::TEXT_SECONDARY)
    }
}

/// 画布右下角悬浮控制条（Floating Canvas HUD）：缩放 `- / N% / +`、适应画布、重置位置。
pub(super) fn render_canvas_hud(
    ui: &mut Ui,
    viewport: Rect,
    state: &mut CanvasState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    if viewport.width() < 120.0 || viewport.height() < 60.0 {
        return;
    }

    let anchor = pos2(viewport.right() - 14.0, viewport.bottom() - 14.0);
    Area::new(Id::new("canvas_floating_hud"))
        .order(Order::Foreground)
        .pivot(Align2::RIGHT_BOTTOM)
        .fixed_pos(anchor)
        .interactable(true)
        .show(ui.ctx(), |ui| {
            floating_hud_frame().show(ui, |ui| {
                render_hud_controls(ui, viewport, state, locale, actions);
            });
        });
}

fn render_hud_controls(
    ui: &mut Ui,
    viewport: Rect,
    state: &mut CanvasState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = 2.0;

        // 缩小 `-`
        if hud_minus_button(ui, s.canvas_hud_zoom_out_tip).clicked() {
            zoom_around_screen_point(viewport, state, viewport.center(), state.zoom / 1.18);
        }

        // 当前缩放百分比（点击复原 100%）
        render_hud_zoom_pct(ui, viewport, state, s.canvas_hud_zoom_reset_tip);

        // 放大 `+`
        if hud_icon_button(ui, Icon::Plus, s.canvas_hud_zoom_in_tip).clicked() {
            zoom_around_screen_point(viewport, state, viewport.center(), state.zoom * 1.18);
        }

        paint_hud_separator(ui);

        // 适应画布
        if hud_icon_button(ui, Icon::Center, s.canvas_hud_fit_tip).clicked() {
            actions.push(AppAction::FitCanvas);
        }

        // 重置手动位置
        if hud_icon_button(ui, Icon::Refresh, s.canvas_hud_reset_pos_tip).clicked() {
            actions.push(AppAction::ResetPositions);
        }
    });
}

fn render_hud_zoom_pct(
    ui: &mut Ui,
    viewport: Rect,
    state: &mut CanvasState,
    tooltip: &str,
) {
    let pct_label = format!("{}%", (state.zoom * 100.0).round() as i32);
    let (pct_rect, pct_resp) = ui.allocate_exact_size(vec2(44.0, 24.0), Sense::click());
    if pct_resp.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
        let fill = if pct_resp.is_pointer_button_down_on() {
            colors::BG_PRESS
        } else {
            colors::BG_HOVER
        };
        ui.painter()
            .rect_filled(pct_rect, Rounding::same(radii::SM), fill);
    }
    let pct_color = if (state.zoom - 1.0).abs() < 0.015 {
        colors::TEXT_SECONDARY
    } else {
        colors::TEXT_PRIMARY
    };
    ui.painter().text(
        pct_rect.center(),
        Align2::CENTER_CENTER,
        pct_label,
        FontId::monospace(11.5),
        pct_color,
    );
    if pct_resp.clicked() {
        zoom_around_screen_point(viewport, state, viewport.center(), 1.0);
    }
    pct_resp.on_hover_text(tooltip);
}

fn paint_hud_separator(ui: &mut Ui) {
    let (sep_rect, _) = ui.allocate_exact_size(vec2(8.0, 24.0), Sense::hover());
    ui.painter().line_segment(
        [
            pos2(sep_rect.center().x, sep_rect.top() + 5.0),
            pos2(sep_rect.center().x, sep_rect.bottom() - 5.0),
        ],
        Stroke::new(1.0, colors::DIVIDER),
    );
}

fn hud_icon_button(ui: &mut Ui, icon: Icon, tooltip: &str) -> egui::Response {
    let (rect, resp) = ui.allocate_exact_size(Vec2::splat(24.0), Sense::click());
    let hovered = resp.hovered();
    if hovered {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
        let fill = if resp.is_pointer_button_down_on() {
            colors::BG_PRESS
        } else {
            colors::BG_HOVER
        };
        ui.painter()
            .rect_filled(rect, Rounding::same(radii::PILL), fill);
    }
    let color = if hovered {
        colors::TEXT_PRIMARY
    } else {
        colors::TEXT_SECONDARY
    };
    paint_icon(ui.painter(), rect.shrink(5.0), icon, color);
    resp.on_hover_text(tooltip)
}

fn hud_minus_button(ui: &mut Ui, tooltip: &str) -> egui::Response {
    let (rect, resp) = ui.allocate_exact_size(Vec2::splat(24.0), Sense::click());
    let hovered = resp.hovered();
    if hovered {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
        let fill = if resp.is_pointer_button_down_on() {
            colors::BG_PRESS
        } else {
            colors::BG_HOVER
        };
        ui.painter()
            .rect_filled(rect, Rounding::same(radii::PILL), fill);
    }
    let color = if hovered {
        colors::TEXT_PRIMARY
    } else {
        colors::TEXT_SECONDARY
    };
    let c = rect.center();
    let half = 4.5;
    ui.painter().line_segment(
        [pos2(c.x - half, c.y), pos2(c.x + half, c.y)],
        Stroke::new(1.5, color),
    );
    resp.on_hover_text(tooltip)
}
