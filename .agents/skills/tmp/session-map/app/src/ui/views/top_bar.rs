use egui::{
    pos2, Align, Align2, Color32, ComboBox, CursorIcon, FontId, Layout, Painter,
    Rect, Response, Rounding, Sense, Stroke, Ui, Vec2,
};

use crate::layout::LayoutMode;
use crate::model::{GraphDoc, HarnessKind, SessionInfo};
use crate::ui::atoms::{
    ghost_pill_button, icon_button, icon_label_button, live_dot_badge, toolbar_divider,
    toolbar_group,
};
use crate::ui::i18n::{fmt_proposal_btn, strings, Locale};
use crate::ui::icons::{paint_icon, Icon};
use crate::ui::tokens::{colors, radii, spacing};
use crate::ui::views::AppAction;

fn harness_short_tag(harness: HarnessKind) -> &'static str {
    match harness {
        HarnessKind::Antigravity => "AGY",
        HarnessKind::Codex => "Codex",
        HarnessKind::ClaudeCode => "Claude",
        HarnessKind::Unknown => "Other",
    }
}

fn format_session_label(session: &SessionInfo) -> String {
    format!("[{}] {}", harness_short_tag(session.harness), session.title)
}

fn is_live_status(status: &str) -> bool {
    let trimmed = status.trim();
    if trimmed.is_empty() {
        return false;
    }
    let lower = trimmed.to_ascii_lowercase();
    !(trimmed.contains("离线")
        || trimmed.contains("断开")
        || trimmed.contains("暂停")
        || trimmed.contains("错误")
        || trimmed.contains("失败")
        || trimmed.contains("未连接")
        || trimmed.contains("未监听")
        || lower.contains("offline")
        || lower.contains("not watching")
        || lower.contains("error"))
}

/// 顶部状态与视图控制条。
#[allow(clippy::too_many_arguments)]
pub fn render_top_bar(
    ui: &mut Ui,
    sessions: &[SessionInfo],
    active_session_idx: usize,
    doc: &GraphDoc,
    selected_node: Option<&str>,
    layout_mode: LayoutMode,
    can_undo: bool,
    can_redo: bool,
    link_mode_active: bool,
    settings_open: bool,
    proposal_count: usize,
    live_status: &str,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    ui.horizontal_centered(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::XS;
        render_left_controls(
            ui,
            sessions,
            active_session_idx,
            settings_open,
            live_status,
            locale,
            actions,
        );
        render_right_controls(
            ui,
            doc,
            selected_node,
            layout_mode,
            can_undo,
            can_redo,
            link_mode_active,
            proposal_count,
            locale,
            actions,
        );
    });
}

fn render_left_controls(
    ui: &mut Ui,
    sessions: &[SessionInfo],
    active_session_idx: usize,
    settings_open: bool,
    live_status: &str,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    toolbar_group(ui, |ui| {
        if icon_button(ui, Icon::Settings, s.top_bar_settings_tip, settings_open).clicked() {
            actions.push(AppAction::ToggleSettings);
        }
        if icon_button(ui, Icon::Tree, s.top_bar_toggle_outline_tip, false).clicked() {
            actions.push(AppAction::ToggleOutline);
        }
    });

    toolbar_divider(ui);

    toolbar_group(ui, |ui| {
        render_session_selector(ui, sessions, active_session_idx, locale, actions);
        if icon_button(ui, Icon::Refresh, s.top_bar_refresh_tip, false).clicked() {
            actions.push(AppAction::RefreshSessions);
        }
        if ghost_pill_button(ui, s.top_bar_open_jsonl, false)
            .on_hover_text(s.top_bar_open_jsonl_tip)
            .clicked()
        {
            actions.push(AppAction::OpenExternalTranscript);
        }
    });

    toolbar_divider(ui);

    let status_text = if live_status.trim().is_empty() {
        s.top_bar_not_watching
    } else {
        live_status.trim()
    };
    live_dot_badge(ui, status_text, is_live_status(status_text));
}

fn render_session_selector(
    ui: &mut Ui,
    sessions: &[SessionInfo],
    active_session_idx: usize,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    let current_label = sessions
        .get(active_session_idx)
        .map(format_session_label)
        .unwrap_or_else(|| s.top_bar_no_sessions.to_string());

    ComboBox::from_id_salt("top_bar_session_selector")
        .width(224.0)
        .selected_text(current_label)
        .show_ui(ui, |ui| {
            if sessions.is_empty() {
                ui.weak(s.top_bar_no_sessions_hint);
                return;
            }
            for (idx, session) in sessions.iter().enumerate() {
                let label = format_session_label(session);
                let selected = idx == active_session_idx;
                if ui.selectable_label(selected, label).clicked() && !selected {
                    actions.push(AppAction::SwitchSession(idx));
                }
            }
        });
}

#[allow(clippy::too_many_arguments)]
fn render_right_controls(
    ui: &mut Ui,
    doc: &GraphDoc,
    selected_node: Option<&str>,
    layout_mode: LayoutMode,
    can_undo: bool,
    can_redo: bool,
    link_mode_active: bool,
    proposal_count: usize,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
        ui.spacing_mut().item_spacing.x = spacing::XS;

        if proposal_pill_button(ui, proposal_count, locale).clicked() {
            actions.push(AppAction::ToggleProposalDrawer);
        }
        toolbar_divider(ui);

        toolbar_group(ui, |ui| {
            ui.add_enabled_ui(can_redo, |ui| {
                if icon_button(ui, Icon::Redo, s.top_bar_redo_tip, false).clicked() {
                    actions.push(AppAction::Redo);
                }
            });
            ui.add_enabled_ui(can_undo, |ui| {
                if icon_button(ui, Icon::Undo, s.top_bar_undo_tip, false).clicked() {
                    actions.push(AppAction::Undo);
                }
            });
        });
        toolbar_divider(ui);

        toolbar_group(ui, |ui| {
            render_link_controls(ui, doc, selected_node, link_mode_active, locale, actions);
        });
        toolbar_divider(ui);

        toolbar_group(ui, |ui| {
            render_layout_controls(ui, layout_mode, locale, actions);
        });
    });
}

fn render_link_controls(
    ui: &mut Ui,
    doc: &GraphDoc,
    selected_node: Option<&str>,
    link_mode_active: bool,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    let link_tooltip = if link_mode_active {
        s.top_bar_exit_link_mode_tip
    } else {
        s.top_bar_enter_link_mode_tip
    };
    if icon_button(ui, Icon::Link, link_tooltip, link_mode_active).clicked() {
        if link_mode_active {
            actions.push(AppAction::CancelLinkMode);
        } else {
            let source_id = selected_node
                .filter(|id| doc.nodes.contains_key(*id))
                .map(str::to_string)
                .or_else(|| {
                    (!doc.active_topic_id.is_empty()
                        && doc.nodes.contains_key(&doc.active_topic_id))
                        .then(|| doc.active_topic_id.clone())
                })
                .unwrap_or_else(|| doc.root_id.clone());
            actions.push(AppAction::StartLinkFrom(source_id));
        }
    }

    let cross_icon = if doc.show_cross_links { Icon::Eye } else { Icon::EyeOff };
    let cross_tooltip = if doc.show_cross_links {
        s.top_bar_hide_cross_links_tip
    } else {
        s.top_bar_show_cross_links_tip
    };
    if icon_label_button(ui, cross_icon, s.top_bar_cross_links, cross_tooltip, doc.show_cross_links).clicked() {
        actions.push(AppAction::ToggleShowCrossLinks);
    }
}

fn render_layout_controls(
    ui: &mut Ui,
    layout_mode: LayoutMode,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    if icon_button(ui, Icon::Center, s.top_bar_fit_canvas_tip, false).clicked() {
        actions.push(AppAction::FitCanvas);
    }
    let is_h = layout_mode == LayoutMode::HorizontalMindMap;
    let is_v = layout_mode == LayoutMode::VerticalTree;

    if compact_segment_button(ui, s.top_bar_layout_vertical, is_v)
        .on_hover_text(s.top_bar_layout_vertical_tip)
        .clicked()
        && !is_v
    {
        actions.push(AppAction::SetLayoutMode(LayoutMode::VerticalTree));
    }
    if compact_segment_button(ui, s.top_bar_layout_horizontal, is_h)
        .on_hover_text(s.top_bar_layout_horizontal_tip)
        .clicked()
        && !is_h
    {
        actions.push(AppAction::SetLayoutMode(LayoutMode::HorizontalMindMap));
    }
}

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

fn compact_segment_button(ui: &mut Ui, label: &str, active: bool) -> Response {
    let font = FontId::proportional(12.0);
    let galley = ui
        .painter()
        .layout_no_wrap(label.to_owned(), font.clone(), colors::TEXT_PRIMARY);
    let desired = Vec2::new((galley.size().x + 18.0).max(44.0), 24.0);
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

fn resolve_proposal_pill_visual(
    has_proposals: bool,
    hovered: bool,
    pressed: bool,
) -> (Color32, Color32, Stroke, bool) {
    if has_proposals {
        let bg = if pressed {
            colors::with_alpha(colors::PROPOSAL_ACCENT, 76)
        } else if hovered {
            colors::with_alpha(colors::PROPOSAL_ACCENT, 58)
        } else {
            colors::PROPOSAL_BG
        };
        let border_alpha = if pressed { 235 } else if hovered { 220 } else { 180 };
        return (
            bg,
            colors::PROPOSAL_ACCENT,
            Stroke::new(1.0, colors::with_alpha(colors::PROPOSAL_ACCENT, border_alpha)),
            !pressed,
        );
    }
    if pressed {
        (colors::BG_PRESS, colors::TEXT_PRIMARY, Stroke::new(1.0, colors::DIVIDER), false)
    } else if hovered {
        (colors::BG_HOVER, colors::TEXT_PRIMARY, Stroke::new(1.0, colors::NODE_TOPIC_BORDER), true)
    } else {
        (colors::BG_PILL, colors::PILL_INACTIVE_FG, Stroke::new(1.0, colors::DIVIDER), true)
    }
}

fn proposal_pill_button(ui: &mut Ui, proposal_count: usize, locale: Locale) -> Response {
    let s = strings(locale);
    let has_proposals = proposal_count > 0;
    let label = fmt_proposal_btn(locale, proposal_count);
    let font = FontId::proportional(12.5);
    let galley = ui
        .painter()
        .layout_no_wrap(label.clone(), font.clone(), colors::TEXT_PRIMARY);

    let (icon_size, gap, pad_x) = (14.0, 6.0, 12.0);
    let desired = Vec2::new(pad_x * 2.0 + icon_size + gap + galley.size().x, 28.0);
    let (rect, response) = ui.allocate_exact_size(desired, Sense::click());

    if response.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    if ui.is_rect_visible(rect) {
        let hovered = response.hovered();
        let pressed = response.is_pointer_button_down_on();
        let (bg, fg, border, draw_highlight) = resolve_proposal_pill_visual(has_proposals, hovered, pressed);
        let painter = ui.painter();

        if has_proposals {
            let glow_alpha = if pressed { 22 } else if hovered { 56 } else { 34 };
            painter.rect_stroke(
                rect.expand(1.5),
                Rounding::same(radii::PILL),
                Stroke::new(2.0, colors::with_alpha(colors::PROPOSAL_ACCENT, glow_alpha)),
            );
        }

        painter.rect_filled(rect, Rounding::same(radii::PILL), bg);
        if draw_highlight {
            paint_top_highlight(painter, rect, rect.height() * 0.45);
        }
        painter.rect_stroke(rect, Rounding::same(radii::PILL), border);

        let icon_center = pos2(rect.left() + pad_x + icon_size * 0.5, rect.center().y);
        paint_icon(painter, Rect::from_center_size(icon_center, Vec2::splat(icon_size)), Icon::Sparkles, fg);

        let text_pos = pos2(rect.left() + pad_x + icon_size + gap, rect.center().y);
        painter.text(text_pos, Align2::LEFT_CENTER, &label, font, fg);
    }

    response.on_hover_text(s.top_bar_proposals_tip)
}
