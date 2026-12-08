use egui::{pos2, Align, Frame, Layout, Margin, Painter, Rect, RichText, Rounding, ScrollArea, Stroke, Ui};

use crate::model::ProposalQueue;
use crate::ui::atoms::{icon_button, pill_badge, primary_pill_button};
use crate::ui::i18n::{fmt_accept_all, fmt_pending_proposals, strings, Locale};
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
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    render_proposal_header(ui, queue.proposals.len(), locale, actions);
    ui.add_space(spacing::XS);
    ui.separator();
    ui.add_space(spacing::SM);

    if queue.proposals.is_empty() {
        render_proposal_empty_state(ui, locale);
        return;
    }

    render_proposal_batch_banner(ui, queue.proposals.len(), locale, actions);
    ui.add_space(spacing::MD);

    ScrollArea::vertical()
        .id_salt("proposal_drawer_scroll")
        .auto_shrink([false, false])
        .show(ui, |ui| {
            for (idx, proposal) in queue.proposals.iter().enumerate() {
                if idx > 0 {
                    ui.add_space(spacing::SM + 2.0);
                }
                render_proposal_card(ui, proposal, locale, actions);
            }
            ui.add_space(spacing::LG);
        });
}

fn render_proposal_header(
    ui: &mut Ui,
    count: usize,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::SM;

        icon_view(ui, Icon::Sparkles, 16.0, colors::PROPOSAL_ACCENT);
        ui.label(
            RichText::new(s.proposal_drawer_title)
                .size(15.0)
                .strong()
                .color(colors::TEXT_PRIMARY),
        );

        if count > 0 {
            pill_badge(
                ui,
                &fmt_pending_proposals(locale, count),
                colors::PROPOSAL_ACCENT,
                colors::PROPOSAL_BG,
            );
        }

        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            if icon_button(ui, Icon::Close, s.proposal_close_tip, false).clicked() {
                actions.push(AppAction::ToggleProposalDrawer);
            }
        });
    });
}

fn render_proposal_empty_state(ui: &mut Ui, locale: Locale) {
    let s = strings(locale);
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
                    RichText::new(s.proposal_empty_title)
                        .size(14.0)
                        .strong()
                        .color(colors::TEXT_PRIMARY),
                );
                ui.add_space(spacing::XS);
                ui.add(
                    egui::Label::new(
                        RichText::new(s.proposal_empty_desc)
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
}

fn render_proposal_batch_banner(
    ui: &mut Ui,
    count: usize,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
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
                        RichText::new(s.proposal_batch_title)
                            .size(12.5)
                            .strong()
                            .color(colors::TEXT_PRIMARY),
                    );
                    ui.label(
                        RichText::new(s.proposal_batch_desc)
                            .size(11.0)
                            .color(colors::TEXT_MUTED),
                    );
                });

                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if primary_pill_button(ui, &fmt_accept_all(locale, count), true)
                        .on_hover_text(s.proposal_accept_all_tip)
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
}
