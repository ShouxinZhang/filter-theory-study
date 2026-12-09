use std::time::Duration;

use egui::{
    pos2, vec2, Align, Align2, Color32, CursorIcon, FontId, Frame, Layout, Margin, Painter, Rect,
    Response, RichText, Rounding, ScrollArea, Sense, Stroke, Ui, Vec2,
};

use crate::model::{GraphNode, TurnDetail};
use crate::ui::atoms::{icon_button, pill_badge, toolbar_group, zoom_reset_pill};
use crate::ui::i18n::{fmt_tool_calls, strings, Locale};
use crate::ui::icons::{icon_view, Icon};
use crate::ui::tokens::{colors, radii, spacing};
use crate::ui::views::detail_drawer_worked::render_worked_section;
use crate::ui::views::AppAction;
use crate::ui::widgets::markdown::{render_markdown_virtual_body, text_doc_key};
use crate::ui::widgets::MarkdownCache;

/// 复制原文反馈持续时长（秒）。
const COPY_RAW_FEEDBACK_SECS: f64 = 1.8;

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

fn paint_subtle_divider(ui: &mut Ui) {
    let sep_rect = ui.allocate_space(vec2(ui.available_width(), 1.0)).1;
    if ui.is_rect_visible(sep_rect) {
        ui.painter().line_segment(
            [sep_rect.left_center(), sep_rect.right_center()],
            Stroke::new(1.0, colors::with_alpha(colors::DIVIDER, 180)),
        );
    }
}

/// 按需懒加载的右侧详情抽屉：展示完整人类 Prompt 与 Agent 回答（支持 Markdown 预览 / 原文双模式）。
pub fn render_detail_drawer(
    ui: &mut Ui,
    node: &GraphNode,
    detail: &Result<TurnDetail, String>,
    md_cache: &mut MarkdownCache,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let badge_text = match node.turn_index {
        Some(idx) => format!("p{}", idx + 1),
        None => node.id.clone(),
    };

    let timestamp_text = detail
        .as_ref()
        .ok()
        .map(|d| d.timestamp_bj.as_str())
        .filter(|s| !s.trim().is_empty())
        .unwrap_or(node.timestamp_bj.as_str())
        .trim();

    render_detail_header(ui, &badge_text, md_cache, locale, actions);
    ui.add_space(spacing::XS);
    ui.separator();
    ui.add_space(spacing::MD);

    let avail_size = ui.available_size().max(Vec2::splat(1.0));
    let (body_rect, _) = ui.allocate_exact_size(avail_size, Sense::hover());
    let mut body_ui = ui.new_child(
        egui::UiBuilder::new()
            .max_rect(body_rect)
            .layout(Layout::top_down(Align::Min)),
    );
    body_ui.set_clip_rect(body_rect.intersect(ui.clip_rect()));

    ScrollArea::vertical()
        .id_salt("detail_drawer_scroll")
        .auto_shrink([false, false])
        .show(&mut body_ui, |ui| {
            match detail {
                Ok(turn_detail) => {
                    let prompt_text = if turn_detail.user_prompt.trim().is_empty() {
                        node.title.as_str()
                    } else {
                        turn_detail.user_prompt.as_str()
                    };
                    render_prompt_card(ui, &badge_text, timestamp_text, prompt_text, md_cache, locale, actions);
                    ui.add_space(spacing::LG);
                    render_agent_response_card(ui, turn_detail, md_cache, locale, actions);
                }
                Err(err_msg) => {
                    render_detail_error_view(
                        ui,
                        node,
                        &badge_text,
                        timestamp_text,
                        err_msg,
                        md_cache.font_scale,
                        locale,
                    );
                }
            }
            ui.add_space(spacing::LG);
        });
}

fn render_detail_header(
    ui: &mut Ui,
    badge_text: &str,
    md_cache: &mut MarkdownCache,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::SM;

        icon_view(ui, Icon::Prompt, 16.0, colors::NODE_ACTIVE_TOPIC);
        ui.label(
            RichText::new(s.detail_title)
                .size(15.0)
                .strong()
                .color(colors::TEXT_PRIMARY),
        );

        pill_badge(ui, badge_text, colors::NODE_ACTIVE_TOPIC, colors::NODE_ACTIVE_TOPIC_BG);

        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            ui.spacing_mut().item_spacing.x = spacing::SM;
            if icon_button(ui, Icon::Close, s.detail_close_tip, false).clicked() {
                actions.push(AppAction::CloseDetailDrawer);
            }
            if zoom_reset_pill(ui, md_cache.font_scale) {
                actions.push(AppAction::ContentZoomReset);
            }
            toolbar_group(ui, |ui| {
                let is_raw = md_cache.raw_mode;
                if drawer_segment_button(ui, s.detail_mode_raw, is_raw)
                    .on_hover_text(s.detail_mode_raw_tip)
                    .clicked()
                {
                    md_cache.raw_mode = true;
                }
                if drawer_segment_button(ui, s.detail_mode_preview, !is_raw)
                    .on_hover_text(s.detail_mode_preview_tip)
                    .clicked()
                {
                    md_cache.raw_mode = false;
                }
            });
        });
    });
}

fn render_markdown_or_raw(
    ui: &mut Ui,
    text: &str,
    md_cache: &mut MarkdownCache,
    actions: &mut Vec<AppAction>,
) {
    if md_cache.raw_mode {
        render_raw_markdown(ui, text, md_cache.font_scale);
        return;
    }
    let mut clicked_links = Vec::new();
    let perf_scope = crate::ui::perf::scope("md_detail");
    let doc_key = text_doc_key(text);
    let salt = ("detail_reply", ui.id(), doc_key);
    let stats = render_markdown_virtual_body(ui, salt, doc_key, text, md_cache, &mut clicked_links);
    drop(perf_scope);
    crate::ui::perf::note("md_detail", || stats.summary());
    for url in clicked_links {
        actions.push(AppAction::OpenLocalLink { url, base_dir: None });
    }
}

fn render_prompt_card(
    ui: &mut Ui,
    badge_text: &str,
    timestamp_text: &str,
    prompt_text: &str,
    md_cache: &mut MarkdownCache,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    let prompt_card = Frame::none()
        .fill(colors::BG_ELEVATED)
        .stroke(Stroke::new(1.0, colors::NODE_TOPIC_BORDER))
        .rounding(Rounding::same(radii::LG))
        .inner_margin(Margin {
            left: spacing::LG + 4.0,
            right: spacing::LG,
            top: spacing::MD,
            bottom: spacing::MD + 2.0,
        })
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            render_prompt_card_header(ui, badge_text, s.detail_user_prompt, timestamp_text);
            ui.add_space(spacing::SM);
            paint_subtle_divider(ui);
            ui.add_space(spacing::SM + 2.0);
            render_markdown_or_raw(ui, prompt_text, md_cache, actions);
        });

    let p_rect = prompt_card.response.rect;
    if ui.is_rect_visible(p_rect) {
        let painter = ui.painter();
        paint_top_highlight(painter, p_rect, radii::LG);
        let bar_rect = Rect::from_min_max(
            pos2(p_rect.left() + 4.0, p_rect.top() + 10.0),
            pos2(p_rect.left() + 7.0, p_rect.bottom() - 10.0),
        );
        if bar_rect.height() > 2.0 {
            painter.rect_filled(bar_rect, Rounding::same(1.5), colors::NODE_ACTIVE_TOPIC);
        }
    }
}

fn render_prompt_card_header(ui: &mut Ui, badge_text: &str, title: &str, timestamp_text: &str) {
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::XS + 2.0;
        pill_badge(ui, badge_text, colors::NODE_ACTIVE_TOPIC, colors::NODE_ACTIVE_TOPIC_BG);
        ui.label(RichText::new(title).size(12.0).strong().color(colors::TEXT_SECONDARY));
        if !timestamp_text.is_empty() {
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                ui.label(RichText::new(timestamp_text).size(11.0).color(colors::TEXT_MUTED));
            });
        }
    });
}

fn check_raw_copied_state(ui: &Ui, md_cache: &mut MarkdownCache, now: f64) -> bool {
    match md_cache.copied_raw_at {
        Some(ts) if (now - ts) < COPY_RAW_FEEDBACK_SECS => {
            let remaining = (COPY_RAW_FEEDBACK_SECS - (now - ts)).max(0.05);
            ui.ctx().request_repaint_after(Duration::from_secs_f64(remaining));
            true
        }
        Some(_) => {
            md_cache.copied_raw_at = None;
            false
        }
        None => false,
    }
}

fn build_raw_response_text(turn_detail: &TurnDetail) -> String {
    if !turn_detail.segments.is_empty() {
        let joined: Vec<&str> = turn_detail
            .segments
            .iter()
            .map(|seg| seg.response.trim())
            .filter(|s| !s.is_empty())
            .collect();
        if !joined.is_empty() {
            return joined.join("\n\n");
        }
    }
    turn_detail.agent_response.clone()
}

fn render_response_segments(
    ui: &mut Ui,
    turn_detail: &TurnDetail,
    md_cache: &mut MarkdownCache,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    for (seg_idx, seg) in turn_detail.segments.iter().enumerate() {
        if seg_idx > 0 {
            ui.add_space(spacing::MD);
        }
        if !seg.work_steps.is_empty() {
            render_worked_section(
                ui,
                turn_detail.turn_index,
                seg_idx,
                &seg.work_steps,
                seg.duration_secs,
                turn_detail.timing_source,
                md_cache,
                locale,
                actions,
            );
        }
        if !seg.response.trim().is_empty() {
            render_markdown_or_raw(ui, &seg.response, md_cache, actions);
        }
    }
}

fn render_agent_response_card(
    ui: &mut Ui,
    turn_detail: &TurnDetail,
    md_cache: &mut MarkdownCache,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    let now = ui.input(|i| i.time);
    let is_raw_copied = check_raw_copied_state(ui, md_cache, now);
    let raw_text = build_raw_response_text(turn_detail);
    let has_response = !raw_text.trim().is_empty();
    let mut copy_raw_clicked = false;

    let response_card = Frame::none()
        .fill(colors::TOOLBAR_GROUP_BG)
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(Rounding::same(radii::LG))
        .inner_margin(Margin::symmetric(spacing::LG, spacing::MD + 2.0))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            copy_raw_clicked = render_response_header(
                ui,
                turn_detail.tool_call_count,
                md_cache.raw_mode && has_response,
                is_raw_copied,
                locale,
            );
            ui.add_space(spacing::SM);
            paint_subtle_divider(ui);
            ui.add_space(spacing::MD);

            if md_cache.raw_mode {
                if has_response {
                    render_raw_markdown(ui, &raw_text, md_cache.font_scale);
                } else {
                    render_empty_reply_hint(ui, s.detail_empty_reply, md_cache.font_scale);
                }
            } else if !turn_detail.segments.is_empty() {
                render_response_segments(ui, turn_detail, md_cache, locale, actions);
            } else {
                render_worked_section(
                    ui,
                    turn_detail.turn_index,
                    0,
                    &turn_detail.work_steps,
                    turn_detail.duration_secs,
                    turn_detail.timing_source,
                    md_cache,
                    locale,
                    actions,
                );
                if has_response {
                    render_markdown_or_raw(ui, &turn_detail.agent_response, md_cache, actions);
                } else if turn_detail.work_steps.is_empty() {
                    render_empty_reply_hint(ui, s.detail_empty_reply, md_cache.font_scale);
                }
            }
        });

    if copy_raw_clicked {
        ui.ctx().copy_text(raw_text);
        md_cache.copied_raw_at = Some(now);
        ui.ctx().request_repaint_after(Duration::from_secs_f64(COPY_RAW_FEEDBACK_SECS));
    }
    if ui.is_rect_visible(response_card.response.rect) {
        paint_top_highlight(ui.painter(), response_card.response.rect, radii::LG);
    }
}

fn render_empty_reply_hint(ui: &mut Ui, hint: &str, scale: f32) {
    ui.add(
        egui::Label::new(
            RichText::new(hint)
                .size(12.5 * scale)
                .color(colors::TEXT_MUTED),
        )
        .wrap(),
    );
}

fn render_response_header(
    ui: &mut Ui,
    tool_calls: usize,
    show_copy_raw: bool,
    is_raw_copied: bool,
    locale: Locale,
) -> bool {
    let s = strings(locale);
    let mut copy_clicked = false;
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::XS + 2.0;
        icon_view(ui, Icon::Sparkles, 14.0, colors::PROPOSAL_ACCENT);
        ui.label(
            RichText::new(s.detail_agent_reply)
                .size(12.5)
                .strong()
                .color(colors::TEXT_PRIMARY),
        );
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            ui.spacing_mut().item_spacing.x = spacing::XS + 2.0;
            if show_copy_raw && render_copy_raw_button(ui, is_raw_copied, locale) {
                copy_clicked = true;
            }
            if tool_calls > 0 {
                pill_badge(
                    ui,
                    &fmt_tool_calls(locale, tool_calls),
                    colors::PROPOSAL_ACCENT,
                    colors::PROPOSAL_BG,
                );
            }
        });
    });
    copy_clicked
}

fn render_detail_error_view(
    ui: &mut Ui,
    node: &GraphNode,
    badge_text: &str,
    timestamp_text: &str,
    err_msg: &str,
    scale: f32,
    locale: Locale,
) {
    let s = strings(locale);
    if !node.title.trim().is_empty() {
        let summary_card = Frame::none()
            .fill(colors::BG_ELEVATED)
            .stroke(Stroke::new(1.0, colors::DIVIDER))
            .rounding(Rounding::same(radii::LG))
            .inner_margin(Margin::symmetric(spacing::LG, spacing::MD))
            .show(ui, |ui| {
                ui.set_width(ui.available_width());
                render_prompt_card_header(ui, badge_text, s.detail_node_summary, timestamp_text);
                ui.add_space(spacing::SM);
                paint_subtle_divider(ui);
                ui.add_space(spacing::SM);
                ui.add(
                    egui::Label::new(
                        RichText::new(&node.title)
                            .size(13.5 * scale)
                            .color(colors::TEXT_PRIMARY),
                    )
                    .wrap()
                    .selectable(true),
                );
            });
        if ui.is_rect_visible(summary_card.response.rect) {
            paint_top_highlight(ui.painter(), summary_card.response.rect, radii::LG);
        }
        ui.add_space(spacing::MD);
    }

    let err_card = Frame::none()
        .fill(colors::with_alpha(colors::DANGER, 22))
        .stroke(Stroke::new(1.0, colors::with_alpha(colors::DANGER, 180)))
        .rounding(Rounding::same(radii::LG))
        .inner_margin(Margin::symmetric(spacing::LG, spacing::MD))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.label(
                RichText::new(s.detail_load_error_title)
                    .size(13.0 * scale)
                    .strong()
                    .color(colors::DANGER),
            );
            ui.add_space(spacing::XS + 2.0);
            ui.add(
                egui::Label::new(
                    RichText::new(err_msg)
                        .size(12.0 * scale)
                        .color(colors::TEXT_SECONDARY),
                )
                .wrap()
                .selectable(true),
            );
        });
    if ui.is_rect_visible(err_card.response.rect) {
        paint_top_highlight(ui.painter(), err_card.response.rect, radii::LG);
    }
}

/// 以清晰等宽字体展示完整原始 Markdown 源码，支持框选核对 LaTeX 与代码块。
fn render_raw_markdown(ui: &mut Ui, raw_text: &str, scale: f32) {
    Frame::none()
        .fill(colors::BG_CANVAS)
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(Rounding::same(radii::MD))
        .inner_margin(Margin::symmetric(spacing::MD, spacing::SM + 2.0))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.add(
                egui::Label::new(
                    RichText::new(raw_text)
                        .font(FontId::monospace(12.0 * scale))
                        .line_height(Some((18.5 * scale).round()))
                        .color(colors::TEXT_PRIMARY),
                )
                .wrap()
                .selectable(true),
            );
        });
}

/// 抽屉标题栏双段胶囊切换按钮（与顶栏 `toolbar_group` 风格一致）。
fn drawer_segment_button(ui: &mut Ui, label: &str, active: bool) -> Response {
    let font = FontId::proportional(11.5);
    let galley = ui
        .painter()
        .layout_no_wrap(label.to_owned(), font.clone(), colors::TEXT_PRIMARY);
    let desired = Vec2::new((galley.size().x + 16.0).max(42.0), 22.0);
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

/// 原文模式下的「复制原文」紧凑按钮。
fn render_copy_raw_button(ui: &mut Ui, is_copied: bool, locale: Locale) -> bool {
    let s = strings(locale);
    let (icon, label, fg) = if is_copied {
        (Icon::Check, s.detail_copied, colors::LIVE_GREEN)
    } else {
        (Icon::Copy, s.detail_copy_raw, colors::TEXT_MUTED)
    };

    let bg = if is_copied {
        colors::BG_ELEVATED
    } else {
        colors::BG_PILL
    };

    let resp = Frame::none()
        .fill(bg)
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(Rounding::same(radii::SM))
        .inner_margin(Margin::symmetric(spacing::SM, 2.5))
        .show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = spacing::XS;
                icon_view(ui, icon, 12.0, fg);
                ui.label(RichText::new(label).size(11.0).color(fg));
            });
        })
        .response
        .interact(Sense::click());

    if resp.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    resp.on_hover_text(s.detail_copy_raw_tip).clicked()
}
