use egui::{pos2, Align, Color32, Frame, Layout, Margin, Rect, RichText, Rounding, Stroke, Ui};

use crate::model::{AgentProposal, ProposalOp};
use crate::ui::atoms::{ghost_pill_button, pill_badge, primary_pill_button};
use crate::ui::i18n::{
    fmt_proposal_add_link_detail, fmt_proposal_create_topic_detail, fmt_proposal_move_nodes_detail,
    fmt_proposal_node_count, fmt_proposal_rename_detail, strings, Locale,
};
use crate::ui::tokens::{colors, radii, spacing};
use crate::ui::views::AppAction;

struct ProposalVisuals {
    accent_color: Color32,
    badge_label: &'static str,
    badge_fg: Color32,
    badge_bg: Color32,
    affected_count: usize,
    detail_line: String,
}

/// 渲染单条 Agent 归纳提案审批卡片。
pub fn render_proposal_card(
    ui: &mut Ui,
    proposal: &AgentProposal,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let visuals = resolve_proposal_visuals(proposal, locale);

    let card_resp = Frame::none()
        .fill(colors::BG_ELEVATED)
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(Rounding::same(radii::LG))
        .inner_margin(Margin {
            left: spacing::MD + 6.0,
            right: spacing::MD,
            top: spacing::MD,
            bottom: spacing::SM + 2.0,
        })
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            render_card_header(ui, proposal, &visuals, locale);
            ui.add_space(spacing::SM);
            render_card_body(ui, proposal, &visuals.detail_line);
            ui.add_space(spacing::SM + 2.0);
            render_card_actions(ui, &proposal.id, locale, actions);
        });

    paint_card_decorations(ui, card_resp.response.rect, visuals.accent_color);
}

fn resolve_proposal_visuals(proposal: &AgentProposal, locale: Locale) -> ProposalVisuals {
    let s = strings(locale);
    match &proposal.op {
        ProposalOp::CreateTopicAndGroup {
            parent_id,
            title,
            node_ids,
        } => ProposalVisuals {
            accent_color: colors::PROPOSAL_ACCENT,
            badge_label: s.proposal_badge_create_topic,
            badge_fg: colors::PROPOSAL_ACCENT,
            badge_bg: colors::PROPOSAL_BG,
            affected_count: node_ids.len(),
            detail_line: fmt_proposal_create_topic_detail(locale, parent_id, title, node_ids.len()),
        },
        ProposalOp::MoveNodes {
            target_parent_id,
            node_ids,
        } => ProposalVisuals {
            accent_color: colors::NODE_ACTIVE_TOPIC,
            badge_label: s.proposal_badge_move_nodes,
            badge_fg: colors::NODE_ACTIVE_TOPIC,
            badge_bg: colors::NODE_ACTIVE_TOPIC_BG,
            affected_count: node_ids.len(),
            detail_line: fmt_proposal_move_nodes_detail(locale, node_ids.len(), target_parent_id),
        },
        ProposalOp::AddLink { from, to, label } => ProposalVisuals {
            accent_color: colors::CROSS_LINK,
            badge_label: s.proposal_badge_add_link,
            badge_fg: colors::CROSS_LINK,
            badge_bg: colors::CROSS_LINK_BG,
            affected_count: 2,
            detail_line: fmt_proposal_add_link_detail(locale, from, to, label),
        },
        ProposalOp::RenameTopic { node_id, new_title } => ProposalVisuals {
            accent_color: colors::NODE_ACTIVE_TOPIC,
            badge_label: s.proposal_badge_rename,
            badge_fg: colors::NODE_ACTIVE_TOPIC,
            badge_bg: colors::NODE_ACTIVE_TOPIC_BG,
            affected_count: 1,
            detail_line: fmt_proposal_rename_detail(locale, node_id, new_title),
        },
    }
}

fn render_card_header(
    ui: &mut Ui,
    proposal: &AgentProposal,
    visuals: &ProposalVisuals,
    locale: Locale,
) {
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::XS + 2.0;
        pill_badge(ui, visuals.badge_label, visuals.badge_fg, visuals.badge_bg);
        ui.label(
            RichText::new(fmt_proposal_node_count(locale, visuals.affected_count))
                .size(11.5)
                .color(colors::TEXT_MUTED),
        );
        if !proposal.created_at.trim().is_empty() {
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                ui.label(
                    RichText::new(proposal.created_at.trim())
                        .size(11.0)
                        .color(colors::TEXT_MUTED),
                );
            });
        }
    });
}

fn render_card_body(ui: &mut Ui, proposal: &AgentProposal, detail_line: &str) {
    let summary_trimmed = proposal.summary.trim();
    let summary_text = if summary_trimmed.is_empty() {
        detail_line
    } else {
        summary_trimmed
    };
    ui.add(
        egui::Label::new(
            RichText::new(summary_text)
                .size(13.5)
                .strong()
                .color(colors::TEXT_PRIMARY),
        )
        .wrap(),
    );

    if summary_trimmed.is_empty() {
        return;
    }

    ui.add_space(spacing::XS + 2.0);
    Frame::none()
        .fill(colors::BG_CANVAS)
        .stroke(Stroke::new(1.0, colors::with_alpha(colors::DIVIDER, 160)))
        .rounding(Rounding::same(radii::SM))
        .inner_margin(Margin::symmetric(spacing::SM, spacing::XS + 1.0))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.add(
                egui::Label::new(
                    RichText::new(detail_line)
                        .size(11.5)
                        .color(colors::TEXT_SECONDARY),
                )
                .wrap(),
            );
        });
}

fn render_card_actions(
    ui: &mut Ui,
    proposal_id: &str,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    let sep_rect = ui.allocate_space(egui::vec2(ui.available_width(), 1.0)).1;
    if ui.is_rect_visible(sep_rect) {
        ui.painter().line_segment(
            [sep_rect.left_center(), sep_rect.right_center()],
            Stroke::new(1.0, colors::with_alpha(colors::DIVIDER, 180)),
        );
    }

    ui.add_space(spacing::SM);

    ui.horizontal(|ui| {
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            ui.spacing_mut().item_spacing.x = spacing::SM;

            if primary_pill_button(ui, s.proposal_accept, true)
                .on_hover_text(s.proposal_accept_tip)
                .clicked()
            {
                actions.push(AppAction::AcceptProposal(proposal_id.to_string()));
            }
            if ghost_pill_button(ui, s.proposal_reject, false)
                .on_hover_text(s.proposal_reject_tip)
                .clicked()
            {
                actions.push(AppAction::RejectProposal(proposal_id.to_string()));
            }
        });
    });
}

fn paint_card_decorations(ui: &Ui, rect: Rect, accent_color: Color32) {
    if !ui.is_rect_visible(rect) {
        return;
    }
    let painter = ui.painter();

    // 1px 顶部微高光
    let hl_x0 = rect.left() + radii::LG;
    let hl_x1 = rect.right() - radii::LG;
    if hl_x1 > hl_x0 {
        painter.line_segment(
            [pos2(hl_x0, rect.top() + 1.0), pos2(hl_x1, rect.top() + 1.0)],
            Stroke::new(1.0, colors::TOP_HIGHLIGHT),
        );
    }

    // 左侧 3px 语义色条
    let bar_rect = Rect::from_min_max(
        pos2(rect.left() + 4.0, rect.top() + 9.0),
        pos2(rect.left() + 7.0, rect.bottom() - 9.0),
    );
    if bar_rect.height() > 2.0 {
        painter.rect_filled(bar_rect, Rounding::same(1.5), accent_color);
    }
}
