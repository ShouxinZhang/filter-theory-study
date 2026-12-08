use egui::{pos2, Align, Frame, Layout, Margin, Painter, Rect, RichText, Rounding, ScrollArea, Stroke, Ui};

use crate::model::ProposalQueue;
use crate::ui::atoms::{icon_button, pill_badge, primary_pill_button};
use crate::ui::icons::{icon_view, Icon};
use crate::ui::tokens::{colors, radii, spacing};
use crate::ui::views::AppAction;
use crate::ui::widgets::render_proposal_card;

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

/// 右侧 Agent 归纳提案审批抽屉。
pub fn render_proposal_drawer(
    ui: &mut Ui,
    queue: &ProposalQueue,
    actions: &mut Vec<AppAction>,
) {
    // ── 顶部标题栏 ──
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::SM;

        icon_view(ui, Icon::Sparkles, 16.0, colors::PROPOSAL_ACCENT);
        ui.label(
            RichText::new("Agent 归纳提案")
                .size(15.0)
                .strong()
                .color(colors::TEXT_PRIMARY),
        );

        if !queue.proposals.is_empty() {
            pill_badge(
                ui,
                &format!("{} 待审批", queue.proposals.len()),
                colors::PROPOSAL_ACCENT,
                colors::PROPOSAL_BG,
            );
        }

        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            if icon_button(ui, Icon::Close, "关闭提案抽屉", false).clicked() {
                actions.push(AppAction::ToggleProposalDrawer);
            }
        });
    });

    ui.add_space(spacing::XS);
    ui.separator();
    ui.add_space(spacing::SM);

    // ── 空状态 / 提案列表 ──
    if queue.proposals.is_empty() {
        let empty_resp = Frame::none()
            .fill(colors::BG_ELEVATED)
            .stroke(Stroke::new(1.0, colors::DIVIDER))
            .rounding(Rounding::same(radii::LG))
            .inner_margin(Margin::same(spacing::LG))
            .show(ui, |ui| {
                ui.set_width(ui.available_width());
                ui.vertical_centered(|ui| {
                    icon_view(ui, Icon::Sparkles, 28.0, colors::PROPOSAL_ACCENT);
                    ui.add_space(spacing::SM);
                    ui.label(
                        RichText::new("暂无待审批提案")
                            .size(14.0)
                            .strong()
                            .color(colors::TEXT_PRIMARY),
                    );
                    ui.add_space(spacing::XS);
                    ui.add(
                        egui::Label::new(
                            RichText::new(
                                "Agent 可将归纳建议写入 map/agent-proposals.json，本界面会自动热同步并交由你审批",
                            )
                            .size(12.5)
                            .color(colors::TEXT_SECONDARY),
                        )
                        .wrap(),
                    );
                });
            });
        if ui.is_rect_visible(empty_resp.response.rect) {
            paint_top_highlight(ui.painter(), empty_resp.response.rect, radii::LG);
        }
        return;
    }

    // ── 批量审批容器（TOOLBAR_GROUP_BG 圆角底板 + 1px 顶部高光与边框） ──
    let batch_resp = Frame::none()
        .fill(colors::TOOLBAR_GROUP_BG)
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(Rounding::same(radii::LG))
        .inner_margin(Margin::symmetric(spacing::MD, spacing::SM + 2.0))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.vertical(|ui| {
                    ui.spacing_mut().item_spacing.y = 2.0;
                    ui.label(
                        RichText::new("批量审批")
                            .size(12.5)
                            .strong()
                            .color(colors::TEXT_PRIMARY),
                    );
                    ui.label(
                        RichText::new("应用后支持 Ctrl+Z 单步撤销")
                            .size(11.0)
                            .color(colors::TEXT_MUTED),
                    );
                });

                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if primary_pill_button(
                        ui,
                        &format!("全部采纳 ({})", queue.proposals.len()),
                        true,
                    )
                    .on_hover_text("依次应用全部待审批提案并自动适配画布（单步可撤销）")
                    .clicked()
                    {
                        actions.push(AppAction::AcceptAllProposals);
                    }
                });
            });
        });

    if ui.is_rect_visible(batch_resp.response.rect) {
        paint_top_highlight(ui.painter(), batch_resp.response.rect, radii::LG);
    }

    ui.add_space(spacing::MD);

    ScrollArea::vertical()
        .id_salt("proposal_drawer_scroll")
        .auto_shrink([false, false])
        .show(ui, |ui| {
            for (idx, proposal) in queue.proposals.iter().enumerate() {
                if idx > 0 {
                    ui.add_space(spacing::SM + 2.0);
                }
                render_proposal_card(ui, proposal, actions);
            }
            ui.add_space(spacing::LG);
        });
}
