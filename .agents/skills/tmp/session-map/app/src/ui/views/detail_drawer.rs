use std::time::Duration;

use egui::{
    pos2, vec2, Align, Align2, Color32, CursorIcon, FontId, Frame, Layout, Margin, Painter, Rect,
    Response, RichText, Rounding, ScrollArea, Sense, Stroke, Ui, Vec2,
};

use crate::model::{GraphNode, TurnDetail};
use crate::ui::atoms::{icon_button, pill_badge, toolbar_group};
use crate::ui::i18n::{fmt_tool_calls, strings, Locale};
use crate::ui::icons::{icon_view, Icon};
use crate::ui::tokens::{colors, radii, spacing};
use crate::ui::views::AppAction;
use crate::ui::widgets::{render_markdown_with_links, MarkdownCache};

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
    let s = strings(locale);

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

    let tool_calls = detail.as_ref().ok().map(|d| d.tool_call_count).unwrap_or(0);

    // ── 抽屉顶部标题栏（右侧：[ 预览 | 原文 ] 双段胶囊 + 关闭按钮） ──
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::SM;

        icon_view(ui, Icon::Prompt, 16.0, colors::NODE_ACTIVE_TOPIC);
        ui.label(
            RichText::new(s.detail_title)
                .size(15.0)
                .strong()
                .color(colors::TEXT_PRIMARY),
        );

        pill_badge(
            ui,
            &badge_text,
            colors::NODE_ACTIVE_TOPIC,
            colors::NODE_ACTIVE_TOPIC_BG,
        );

        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            ui.spacing_mut().item_spacing.x = spacing::SM;

            if icon_button(ui, Icon::Close, s.detail_close_tip, false).clicked() {
                actions.push(AppAction::CloseDetailDrawer);
            }

            // right_to_left 下先放「原文」再放「预览」，视觉从左到右为 [ 预览 | 原文 ]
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

    ui.add_space(spacing::XS);
    ui.separator();
    ui.add_space(spacing::MD);

    // ── 主体滚动区 ──
    ScrollArea::vertical()
        .id_salt("detail_drawer_scroll")
        .auto_shrink([false, false])
        .show(ui, |ui| {
            match detail {
                Ok(turn_detail) => {
                    // ── 1. 用户提问卡片（p{N} 徽标 + 时间戳 + 柔和顶高光 + 左侧语义色条） ──
                    let prompt_text = if turn_detail.user_prompt.trim().is_empty() {
                        node.title.as_str()
                    } else {
                        turn_detail.user_prompt.as_str()
                    };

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

                            // 卡片 Header：用户提问 + p{N} 徽标 + 右侧时间戳
                            ui.horizontal(|ui| {
                                ui.spacing_mut().item_spacing.x = spacing::XS + 2.0;
                                pill_badge(
                                    ui,
                                    &badge_text,
                                    colors::NODE_ACTIVE_TOPIC,
                                    colors::NODE_ACTIVE_TOPIC_BG,
                                );
                                ui.label(
                                    RichText::new(s.detail_user_prompt)
                                        .size(12.0)
                                        .strong()
                                        .color(colors::TEXT_SECONDARY),
                                );

                                if !timestamp_text.is_empty() {
                                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                        ui.label(
                                            RichText::new(timestamp_text)
                                                .size(11.0)
                                                .color(colors::TEXT_MUTED),
                                        );
                                    });
                                }
                            });

                            ui.add_space(spacing::SM);
                            paint_subtle_divider(ui);
                            ui.add_space(spacing::SM + 2.0);

                            if md_cache.raw_mode {
                                render_raw_markdown(ui, prompt_text);
                            } else {
                                let mut clicked_links = Vec::new();
                                render_markdown_with_links(
                                    ui,
                                    prompt_text,
                                    md_cache,
                                    &mut clicked_links,
                                );
                                for url in clicked_links {
                                    actions.push(AppAction::OpenLocalLink {
                                        url,
                                        base_dir: None,
                                    });
                                }
                            }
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
                            painter.rect_filled(
                                bar_rect,
                                Rounding::same(1.5),
                                colors::NODE_ACTIVE_TOPIC,
                            );
                        }
                    }

                    ui.add_space(spacing::LG);

                    // ── 2. Agent 回答卡片（工具调用次数徽章 + 原文复制按钮 + 富文本/原文切换） ──
                    let now = ui.input(|i| i.time);
                    let is_raw_copied = match md_cache.copied_raw_at {
                        Some(ts) if (now - ts) < COPY_RAW_FEEDBACK_SECS => {
                            let remaining = (COPY_RAW_FEEDBACK_SECS - (now - ts)).max(0.05);
                            ui.ctx()
                                .request_repaint_after(Duration::from_secs_f64(remaining));
                            true
                        }
                        Some(ts) if (now - ts) >= COPY_RAW_FEEDBACK_SECS => {
                            md_cache.copied_raw_at = None;
                            false
                        }
                        _ => false,
                    };

                    let has_response = !turn_detail.agent_response.trim().is_empty();
                    let mut copy_raw_clicked = false;

                    let response_card = Frame::none()
                        .fill(colors::TOOLBAR_GROUP_BG)
                        .stroke(Stroke::new(1.0, colors::DIVIDER))
                        .rounding(Rounding::same(radii::LG))
                        .inner_margin(Margin::symmetric(spacing::LG, spacing::MD + 2.0))
                        .show(ui, |ui| {
                            ui.set_width(ui.available_width());

                            // 卡片 Header：Sparkles + Agent 回答 + 右侧工具调用徽章 / 原文复制按钮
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

                                    if md_cache.raw_mode && has_response
                                        && render_copy_raw_button(ui, is_raw_copied, locale)
                                    {
                                        copy_raw_clicked = true;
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

                            ui.add_space(spacing::SM);
                            paint_subtle_divider(ui);
                            ui.add_space(spacing::MD);

                            if !has_response {
                                ui.add(
                                    egui::Label::new(
                                        RichText::new(s.detail_empty_reply)
                                            .size(12.5)
                                            .color(colors::TEXT_MUTED),
                                    )
                                    .wrap(),
                                );
                            } else if md_cache.raw_mode {
                                render_raw_markdown(ui, &turn_detail.agent_response);
                            } else {
                                let mut clicked_links = Vec::new();
                                render_markdown_with_links(
                                    ui,
                                    &turn_detail.agent_response,
                                    md_cache,
                                    &mut clicked_links,
                                );
                                for url in clicked_links {
                                    actions.push(AppAction::OpenLocalLink {
                                        url,
                                        base_dir: None,
                                    });
                                }
                            }
                        });

                    if copy_raw_clicked {
                        ui.ctx().copy_text(turn_detail.agent_response.clone());
                        md_cache.copied_raw_at = Some(now);
                        ui.ctx()
                            .request_repaint_after(Duration::from_secs_f64(COPY_RAW_FEEDBACK_SECS));
                    }

                    if ui.is_rect_visible(response_card.response.rect) {
                        paint_top_highlight(ui.painter(), response_card.response.rect, radii::LG);
                    }
                }
                Err(err_msg) => {
                    if !node.title.trim().is_empty() {
                        let summary_card = Frame::none()
                            .fill(colors::BG_ELEVATED)
                            .stroke(Stroke::new(1.0, colors::DIVIDER))
                            .rounding(Rounding::same(radii::LG))
                            .inner_margin(Margin::symmetric(spacing::LG, spacing::MD))
                            .show(ui, |ui| {
                                ui.set_width(ui.available_width());
                                ui.horizontal(|ui| {
                                    pill_badge(
                                        ui,
                                        &badge_text,
                                        colors::NODE_ACTIVE_TOPIC,
                                        colors::NODE_ACTIVE_TOPIC_BG,
                                    );
                                    ui.label(
                                        RichText::new(s.detail_node_summary)
                                            .size(12.0)
                                            .strong()
                                            .color(colors::TEXT_SECONDARY),
                                    );
                                    if !timestamp_text.is_empty() {
                                        ui.with_layout(
                                            Layout::right_to_left(Align::Center),
                                            |ui| {
                                                ui.label(
                                                    RichText::new(timestamp_text)
                                                        .size(11.0)
                                                        .color(colors::TEXT_MUTED),
                                                );
                                            },
                                        );
                                    }
                                });
                                ui.add_space(spacing::SM);
                                paint_subtle_divider(ui);
                                ui.add_space(spacing::SM);
                                ui.add(
                                    egui::Label::new(
                                        RichText::new(&node.title)
                                            .size(13.5)
                                            .color(colors::TEXT_PRIMARY),
                                    )
                                    .wrap()
                                    .selectable(true),
                                );
                            });
                        if ui.is_rect_visible(summary_card.response.rect) {
                            paint_top_highlight(
                                ui.painter(),
                                summary_card.response.rect,
                                radii::LG,
                            );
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
                                    .size(13.0)
                                    .strong()
                                    .color(colors::DANGER),
                            );
                            ui.add_space(spacing::XS + 2.0);
                            ui.add(
                                egui::Label::new(
                                    RichText::new(err_msg)
                                        .size(12.0)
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
            }

            ui.add_space(spacing::LG);
        });
}

/// 以清晰等宽字体展示完整原始 Markdown 源码，支持框选核对 LaTeX 与代码块。
fn render_raw_markdown(ui: &mut Ui, raw_text: &str) {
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
                        .font(FontId::monospace(12.0))
                        .line_height(Some(18.5))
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
