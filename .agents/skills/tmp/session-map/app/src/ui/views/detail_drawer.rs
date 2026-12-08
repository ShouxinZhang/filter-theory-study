use egui::{
    pos2, vec2, Align, Frame, Layout, Margin, Painter, Rect, RichText, Rounding, ScrollArea,
    Stroke, Ui,
};

use crate::model::{GraphNode, TurnDetail};
use crate::ui::atoms::{icon_button, pill_badge};
use crate::ui::icons::{icon_view, Icon};
use crate::ui::tokens::{colors, radii, spacing};
use crate::ui::views::AppAction;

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

/// 按需懒加载的右侧详情抽屉：展示完整人类 Prompt 与 Agent 回答。
pub fn render_detail_drawer(
    ui: &mut Ui,
    node: &GraphNode,
    detail: &Result<TurnDetail, String>,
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

    let tool_calls = detail.as_ref().ok().map(|d| d.tool_call_count).unwrap_or(0);

    // ── 抽屉顶部标题栏 ──
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::SM;

        icon_view(ui, Icon::Prompt, 16.0, colors::NODE_ACTIVE_TOPIC);
        ui.label(
            RichText::new("轮次详情")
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
            if icon_button(ui, Icon::Close, "关闭详情抽屉", false).clicked() {
                actions.push(AppAction::CloseDetailDrawer);
            }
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
                                    RichText::new("用户提问")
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

                            render_prose_paragraphs(ui, prompt_text, colors::TEXT_PRIMARY);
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

                    // ── 2. Agent 回答卡片（工具调用次数徽章 + 舒展行距与内边距 + 代码块清晰留白） ──
                    let response_card = Frame::none()
                        .fill(colors::TOOLBAR_GROUP_BG)
                        .stroke(Stroke::new(1.0, colors::DIVIDER))
                        .rounding(Rounding::same(radii::LG))
                        .inner_margin(Margin::symmetric(spacing::LG, spacing::MD + 2.0))
                        .show(ui, |ui| {
                            ui.set_width(ui.available_width());

                            // 卡片 Header：Sparkles + Agent 回答 + 右侧工具调用次数徽章
                            ui.horizontal(|ui| {
                                ui.spacing_mut().item_spacing.x = spacing::XS + 2.0;
                                icon_view(ui, Icon::Sparkles, 14.0, colors::PROPOSAL_ACCENT);
                                ui.label(
                                    RichText::new("Agent 回答")
                                        .size(12.5)
                                        .strong()
                                        .color(colors::TEXT_PRIMARY),
                                );

                                if tool_calls > 0 {
                                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                        pill_badge(
                                            ui,
                                            &format!("{} 次工具调用", tool_calls),
                                            colors::PROPOSAL_ACCENT,
                                            colors::PROPOSAL_BG,
                                        );
                                    });
                                }
                            });

                            ui.add_space(spacing::SM);
                            paint_subtle_divider(ui);
                            ui.add_space(spacing::MD);

                            if turn_detail.agent_response.trim().is_empty() {
                                ui.add(
                                    egui::Label::new(
                                        RichText::new(
                                            "（该轮次暂无文本回答，可能仅包含工具调用或尚未生成完毕）",
                                        )
                                        .size(12.5)
                                        .color(colors::TEXT_MUTED),
                                    )
                                    .wrap(),
                                );
                            } else {
                                render_response_with_code_blocks(ui, &turn_detail.agent_response);
                            }
                        });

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
                                        RichText::new("节点摘要")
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
                                RichText::new("无法从原始会话记录中按需读取完整回答")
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

/// 按空行拆分段落，给予更舒展的段落间距，提升长文本可读性。
fn render_prose_paragraphs(ui: &mut Ui, text: &str, color: egui::Color32) {
    let mut rendered_any = false;
    for para in text.split("\n\n") {
        let trimmed = para.trim();
        if trimmed.is_empty() {
            continue;
        }
        if rendered_any {
            ui.add_space(spacing::SM + 2.0);
        }
        ui.add(
            egui::Label::new(
                RichText::new(trimmed)
                    .size(13.5)
                    .line_height(Some(21.0))
                    .color(color),
            )
            .wrap()
            .selectable(true),
        );
        rendered_any = true;
    }
}

enum ResponseSegment<'a> {
    Prose(String),
    Code { lang: &'a str, body: String },
}

fn split_code_blocks(text: &str) -> Vec<ResponseSegment<'_>> {
    let mut segments = Vec::new();
    let mut prose_buf: Vec<&str> = Vec::new();
    let mut code_buf: Vec<&str> = Vec::new();
    let mut in_code = false;
    let mut code_lang: &str = "";

    for line in text.lines() {
        let trimmed = line.trim_start();
        if let Some(rest) = trimmed.strip_prefix("```") {
            if !in_code {
                if !prose_buf.is_empty() {
                    segments.push(ResponseSegment::Prose(prose_buf.join("\n")));
                    prose_buf.clear();
                }
                in_code = true;
                code_lang = rest.trim();
            } else {
                segments.push(ResponseSegment::Code {
                    lang: code_lang,
                    body: code_buf.join("\n"),
                });
                code_buf.clear();
                in_code = false;
                code_lang = "";
            }
        } else if in_code {
            code_buf.push(line);
        } else {
            prose_buf.push(line);
        }
    }

    if in_code {
        segments.push(ResponseSegment::Code {
            lang: code_lang,
            body: code_buf.join("\n"),
        });
    } else if !prose_buf.is_empty() {
        segments.push(ResponseSegment::Prose(prose_buf.join("\n")));
    }

    segments
}

fn render_response_with_code_blocks(ui: &mut Ui, text: &str) {
    let segments = split_code_blocks(text);
    let mut rendered_any = false;

    for seg in segments {
        match seg {
            ResponseSegment::Prose(body) => {
                if body.trim().is_empty() {
                    continue;
                }
                if rendered_any {
                    ui.add_space(spacing::MD);
                }
                render_prose_paragraphs(ui, &body, colors::TEXT_SECONDARY);
                rendered_any = true;
            }
            ResponseSegment::Code { lang, body } => {
                if rendered_any {
                    ui.add_space(spacing::MD);
                }
                let code_resp = Frame::none()
                    .fill(colors::BG_VOID)
                    .stroke(Stroke::new(1.0, colors::DIVIDER))
                    .rounding(Rounding::same(radii::MD))
                    .inner_margin(Margin::symmetric(spacing::MD, spacing::SM + 2.0))
                    .show(ui, |ui| {
                        ui.set_width(ui.available_width());
                        if !lang.is_empty() {
                            ui.label(
                                RichText::new(lang)
                                    .size(10.5)
                                    .monospace()
                                    .color(colors::TEXT_MUTED),
                            );
                            ui.add_space(spacing::XS);
                            paint_subtle_divider(ui);
                            ui.add_space(spacing::XS + 2.0);
                        }
                        ui.add(
                            egui::Label::new(
                                RichText::new(body)
                                    .size(12.0)
                                    .line_height(Some(18.5))
                                    .monospace()
                                    .color(colors::TEXT_PRIMARY),
                            )
                            .wrap()
                            .selectable(true),
                        );
                    });
                if ui.is_rect_visible(code_resp.response.rect) {
                    paint_top_highlight(ui.painter(), code_resp.response.rect, radii::MD);
                }
                rendered_any = true;
            }
        }
    }
}
