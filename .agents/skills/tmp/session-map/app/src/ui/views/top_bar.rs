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
        || lower.contains("offline")
        || lower.contains("error"))
}

/// 顶部状态与视图控制条。
#[allow(clippy::too_many_arguments)]
pub fn render_top_bar(
    ui: &mut Ui,
    sessions: &[SessionInfo],
    active_session_idx: usize,
    doc: &GraphDoc,
    layout_mode: LayoutMode,
    can_undo: bool,
    can_redo: bool,
    link_mode_active: bool,
    proposal_count: usize,
    live_status: &str,
    actions: &mut Vec<AppAction>,
) {
    ui.horizontal_centered(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::XS;

        // ── 左侧功能区：[Tree] | 会话选择器 + [Refresh] + [打开 .jsonl] | live_dot_badge ──
        toolbar_group(ui, |ui| {
            if icon_button(ui, Icon::Tree, "折叠 / 展开左侧大纲树", false).clicked() {
                actions.push(AppAction::ToggleOutline);
            }
        });

        toolbar_divider(ui);

        toolbar_group(ui, |ui| {
            let current_label = sessions
                .get(active_session_idx)
                .map(format_session_label)
                .unwrap_or_else(|| "暂无可用会话".to_string());

            ComboBox::from_id_salt("top_bar_session_selector")
                .width(224.0)
                .selected_text(current_label)
                .show_ui(ui, |ui| {
                    if sessions.is_empty() {
                        ui.weak("未发现会话，可点击右侧打开 .jsonl");
                    } else {
                        for (idx, session) in sessions.iter().enumerate() {
                            let label = format_session_label(session);
                            let selected = idx == active_session_idx;
                            if ui.selectable_label(selected, label).clicked() && !selected {
                                actions.push(AppAction::SwitchSession(idx));
                            }
                        }
                    }
                });

            if icon_button(ui, Icon::Refresh, "刷新会话列表", false).clicked() {
                actions.push(AppAction::RefreshSessions);
            }

            if ghost_pill_button(ui, "打开 .jsonl", false)
                .on_hover_text("从本机选择任意外部会话 .jsonl 文件")
                .clicked()
            {
                actions.push(AppAction::OpenExternalTranscript);
            }
        });

        toolbar_divider(ui);

        let status_text = if live_status.trim().is_empty() {
            "未监听"
        } else {
            live_status.trim()
        };
        live_dot_badge(ui, status_text, is_live_status(status_text));

        // ── 右侧功能区（right_to_left 逆序放置，视觉从左到右）：
        //    [横向|纵向] + [Center] | [连线显隐] + [连线模式] | [Undo][Redo] | [AI 提案 (N)] ──
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            ui.spacing_mut().item_spacing.x = spacing::XS;

            // 4. AI 提案 (N)
            if proposal_pill_button(ui, proposal_count).clicked() {
                actions.push(AppAction::ToggleProposalDrawer);
            }

            toolbar_divider(ui);

            // 3. [Undo][Redo]（right_to_left 下先放 Redo 再放 Undo）
            toolbar_group(ui, |ui| {
                ui.add_enabled_ui(can_redo, |ui| {
                    if icon_button(ui, Icon::Redo, "重做 (Ctrl+Y)", false).clicked() {
                        actions.push(AppAction::Redo);
                    }
                });
                ui.add_enabled_ui(can_undo, |ui| {
                    if icon_button(ui, Icon::Undo, "撤销 (Ctrl+Z)", false).clicked() {
                        actions.push(AppAction::Undo);
                    }
                });
            });

            toolbar_divider(ui);

            // 2. [连线显隐] + [连线模式]（right_to_left 下先放连线模式再放显隐）
            toolbar_group(ui, |ui| {
                let link_tooltip = if link_mode_active {
                    "退出跨枝连线模式 (Esc)"
                } else {
                    "进入跨枝连线模式（从当前活跃主题出发）"
                };
                if icon_button(ui, Icon::Link, link_tooltip, link_mode_active).clicked() {
                    if link_mode_active {
                        actions.push(AppAction::CancelLinkMode);
                    } else {
                        let source_id = if !doc.active_topic_id.is_empty() {
                            doc.active_topic_id.clone()
                        } else {
                            doc.root_id.clone()
                        };
                        actions.push(AppAction::StartLinkFrom(source_id));
                    }
                }

                let cross_icon = if doc.show_cross_links {
                    Icon::Eye
                } else {
                    Icon::EyeOff
                };
                let cross_tooltip = if doc.show_cross_links {
                    "隐藏所有跨枝语义连线"
                } else {
                    "显示所有跨枝语义连线"
                };
                if icon_label_button(ui, cross_icon, "连线", cross_tooltip, doc.show_cross_links)
                    .clicked()
                {
                    actions.push(AppAction::ToggleShowCrossLinks);
                }
            });

            toolbar_divider(ui);

            // 1. [横向|纵向] + [Center]（单层胶囊内 right_to_left 逆序排布，彻底消除嵌套错位）
            toolbar_group(ui, |ui| {
                if icon_button(ui, Icon::Center, "居中适应画布", false).clicked() {
                    actions.push(AppAction::FitCanvas);
                }

                let is_h = layout_mode == LayoutMode::HorizontalMindMap;
                let is_v = layout_mode == LayoutMode::VerticalTree;

                if compact_segment_button(ui, "纵向", is_v)
                    .on_hover_text("纵向层次树布局")
                    .clicked()
                    && !is_v
                {
                    actions.push(AppAction::SetLayoutMode(LayoutMode::VerticalTree));
                }
                if compact_segment_button(ui, "横向", is_h)
                    .on_hover_text("横向思维导图布局")
                    .clicked()
                    && !is_h
                {
                    actions.push(AppAction::SetLayoutMode(LayoutMode::HorizontalMindMap));
                }
            });
        });
    });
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

fn proposal_pill_button(ui: &mut Ui, proposal_count: usize) -> Response {
    let has_proposals = proposal_count > 0;
    let label = format!("AI 提案 ({})", proposal_count);
    let font = FontId::proportional(12.5);
    let galley = ui
        .painter()
        .layout_no_wrap(label.clone(), font.clone(), colors::TEXT_PRIMARY);

    let icon_size = 14.0;
    let gap = 6.0;
    let pad_x = 12.0;
    let desired = Vec2::new(pad_x * 2.0 + icon_size + gap + galley.size().x, 28.0);
    let (rect, response) = ui.allocate_exact_size(desired, Sense::click());

    if response.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    if ui.is_rect_visible(rect) {
        let hovered = response.hovered();
        let pressed = response.is_pointer_button_down_on();
        let (bg, fg, border, draw_highlight) = if has_proposals {
            let bg = if pressed {
                colors::with_alpha(colors::PROPOSAL_ACCENT, 76)
            } else if hovered {
                colors::with_alpha(colors::PROPOSAL_ACCENT, 58)
            } else {
                colors::PROPOSAL_BG
            };
            let border_alpha = if pressed {
                235
            } else if hovered {
                220
            } else {
                180
            };
            (
                bg,
                colors::PROPOSAL_ACCENT,
                Stroke::new(1.0, colors::with_alpha(colors::PROPOSAL_ACCENT, border_alpha)),
                !pressed,
            )
        } else if pressed {
            (
                colors::BG_PRESS,
                colors::TEXT_PRIMARY,
                Stroke::new(1.0, colors::DIVIDER),
                false,
            )
        } else if hovered {
            (
                colors::BG_HOVER,
                colors::TEXT_PRIMARY,
                Stroke::new(1.0, colors::NODE_TOPIC_BORDER),
                true,
            )
        } else {
            (
                colors::BG_PILL,
                colors::PILL_INACTIVE_FG,
                Stroke::new(1.0, colors::DIVIDER),
                true,
            )
        };

        let painter = ui.painter();

        // 有提案时绘制柔和微光外框
        if has_proposals {
            let glow_alpha = if pressed {
                22
            } else if hovered {
                56
            } else {
                34
            };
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
        let icon_rect = Rect::from_center_size(icon_center, Vec2::splat(icon_size));
        paint_icon(painter, icon_rect, Icon::Sparkles, fg);

        let text_pos = pos2(rect.left() + pad_x + icon_size + gap, rect.center().y);
        painter.text(text_pos, Align2::LEFT_CENTER, &label, font, fg);
    }

    response.on_hover_text("打开 / 关闭 Agent 归纳提案审批抽屉")
}
