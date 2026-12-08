use egui::{
    pos2, Align, Color32, CursorIcon, Layout, Painter, Pos2, Rect, Rounding, Sense, Shape, Stroke,
    Ui, Vec2,
};

use crate::model::{GraphDoc, GraphNode, NodeKind};
use crate::ui::atoms::pill_badge;
use crate::ui::i18n::{strings, Locale};
use crate::ui::icons::{paint_icon, Icon};
use crate::ui::tokens::{colors, radii};
use crate::ui::views::AppAction;

use super::row::{start_creating_under, start_renaming_node, RowFlags};
use super::{OutlineState, ACTION_BTN_GAP, ACTION_BTN_SIZE};

#[allow(clippy::too_many_arguments)]
pub(super) fn render_row_right_area(
    ui: &mut Ui,
    doc: &GraphDoc,
    node: &GraphNode,
    row_rect: Rect,
    chevron_right: f32,
    flags: &RowFlags,
    link_source: Option<&str>,
    state: &mut OutlineState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) -> (bool, f32) {
    let right_edge = row_rect.right() - 6.0;
    if flags.is_renaming {
        return (false, right_edge);
    }

    if flags.row_hovered || flags.is_selected {
        return render_row_hover_actions(
            ui,
            doc,
            node,
            row_rect,
            right_edge,
            chevron_right + 28.0,
            link_source,
            state,
            locale,
            actions,
        );
    }

    if node.kind == NodeKind::Topic && flags.is_active_topic {
        let next_right = render_active_topic_badge(ui, row_rect, right_edge, chevron_right, locale);
        return (false, next_right);
    }

    (false, right_edge)
}

#[allow(clippy::too_many_arguments)]
fn render_row_hover_actions(
    ui: &mut Ui,
    doc: &GraphDoc,
    node: &GraphNode,
    row_rect: Rect,
    mut right_edge: f32,
    min_right: f32,
    link_source: Option<&str>,
    state: &mut OutlineState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) -> (bool, f32) {
    let s = strings(locale);
    let cy = row_rect.center().y;
    let mut action_clicked = false;

    // 按从右到左顺序排布 Hover-Only 快捷操作按钮：删除 / 连线 / 重命名 / +子主题 / (Prompt)查看回答
    if node.kind == NodeKind::Topic && node.id != doc.root_id {
        if let Some((clicked, next)) = paint_row_action_btn(
            ui,
            right_edge,
            cy,
            min_right,
            ("outline_del", &node.id),
            RowActionIcon::Standard(Icon::Trash),
            s.outline_delete_topic_tip,
            colors::DANGER,
            colors::with_alpha(colors::DANGER, 36),
        ) {
            right_edge = next;
            if clicked {
                action_clicked = true;
                actions.push(AppAction::DeleteTopic(node.id.clone()));
            }
        }
    }

    let (link_clicked, next_right) = render_link_action_btn(
        ui,
        node,
        right_edge,
        cy,
        min_right,
        link_source,
        locale,
        actions,
    );
    right_edge = next_right;
    action_clicked |= link_clicked;

    let (edit_clicked, next_right) =
        render_edit_and_add_btns(ui, node, right_edge, cy, min_right, state, locale);
    right_edge = next_right;
    action_clicked |= edit_clicked;

    if node.kind == NodeKind::Prompt {
        if let Some((clicked, next)) = paint_row_action_btn(
            ui,
            right_edge,
            cy,
            min_right,
            ("outline_reply", &node.id),
            RowActionIcon::Standard(Icon::Reply),
            s.outline_inspect_reply,
            colors::NODE_ACTIVE_TOPIC,
            colors::NODE_ACTIVE_TOPIC_BG,
        ) {
            right_edge = next;
            if clicked {
                action_clicked = true;
                actions.push(AppAction::InspectPromptReply(node.id.clone()));
            }
        }
    }

    (action_clicked, right_edge)
}

#[allow(clippy::too_many_arguments)]
fn render_link_action_btn(
    ui: &mut Ui,
    node: &GraphNode,
    right_edge: f32,
    cy: f32,
    min_right: f32,
    link_source: Option<&str>,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) -> (bool, f32) {
    let s = strings(locale);
    let is_link_target = link_source.is_some_and(|src| src != node.id);
    let tooltip = if is_link_target {
        s.outline_link_complete_tip
    } else {
        s.outline_link_start_tip
    };
    let (hover_fg, hover_bg) = if is_link_target {
        (colors::CROSS_LINK, colors::CROSS_LINK_BG)
    } else {
        (colors::TEXT_PRIMARY, colors::BG_PILL)
    };

    let Some((clicked, next_right)) = paint_row_action_btn(
        ui,
        right_edge,
        cy,
        min_right,
        ("outline_link", &node.id),
        RowActionIcon::Standard(Icon::Link),
        tooltip,
        hover_fg,
        hover_bg,
    ) else {
        return (false, right_edge);
    };

    if clicked {
        push_link_click_action(node, link_source, s.outline_default_link_label, actions);
    }
    (clicked, next_right)
}

fn push_link_click_action(
    node: &GraphNode,
    link_source: Option<&str>,
    default_label: &str,
    actions: &mut Vec<AppAction>,
) {
    let Some(src_id) = link_source else {
        actions.push(AppAction::StartLinkFrom(node.id.clone()));
        return;
    };
    if src_id != node.id {
        actions.push(AppAction::CompleteLink {
            from: src_id.to_string(),
            to: node.id.clone(),
            label: default_label.to_string(),
        });
    } else {
        actions.push(AppAction::CancelLinkMode);
    }
}

fn render_edit_and_add_btns(
    ui: &mut Ui,
    node: &GraphNode,
    mut right_edge: f32,
    cy: f32,
    min_right: f32,
    state: &mut OutlineState,
    locale: Locale,
) -> (bool, f32) {
    let s = strings(locale);
    let mut clicked_any = false;

    if let Some((clicked, next)) = paint_row_action_btn(
        ui,
        right_edge,
        cy,
        min_right,
        ("outline_rename", &node.id),
        RowActionIcon::Edit,
        s.outline_rename,
        colors::TEXT_PRIMARY,
        colors::BG_PILL,
    ) {
        right_edge = next;
        if clicked {
            clicked_any = true;
            start_renaming_node(state, node);
        }
    }

    if let Some((clicked, next)) = paint_row_action_btn(
        ui,
        right_edge,
        cy,
        min_right,
        ("outline_add", &node.id),
        RowActionIcon::Standard(Icon::Plus),
        s.outline_add_child_tip,
        colors::NODE_ACTIVE_TOPIC,
        colors::NODE_ACTIVE_TOPIC_BG,
    ) {
        right_edge = next;
        if clicked {
            clicked_any = true;
            start_creating_under(state, &node.id);
        }
    }

    (clicked_any, right_edge)
}

fn render_active_topic_badge(
    ui: &mut Ui,
    row_rect: Rect,
    right_edge: f32,
    chevron_right: f32,
    locale: Locale,
) -> f32 {
    let s = strings(locale);
    let badge_w = 54.0;
    let badge_rect = Rect::from_min_max(
        pos2(right_edge - badge_w, row_rect.top() + 4.0),
        pos2(right_edge, row_rect.bottom() - 4.0),
    );
    if badge_rect.left() <= chevron_right + 24.0 {
        return right_edge;
    }

    ui.allocate_new_ui(egui::UiBuilder::new().max_rect(badge_rect), |ui| {
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            pill_badge(
                ui,
                s.outline_active_badge,
                colors::NODE_ACTIVE_TOPIC,
                colors::NODE_ACTIVE_TOPIC_BG,
            );
        });
    });
    badge_rect.left() - 6.0
}

enum RowActionIcon {
    Standard(Icon),
    Edit,
}

/// 绘制单个行右侧 Hover-Only 紧凑快捷按钮，空间不足时返回 `None`。
#[allow(clippy::too_many_arguments)]
fn paint_row_action_btn(
    ui: &mut Ui,
    right_edge: f32,
    center_y: f32,
    min_left: f32,
    id_salt: (&str, &str),
    icon: RowActionIcon,
    tooltip: &str,
    hover_fg: Color32,
    hover_bg: Color32,
) -> Option<(bool, f32)> {
    let btn_rect = Rect::from_center_size(
        pos2(right_edge - ACTION_BTN_SIZE * 0.5, center_y),
        Vec2::splat(ACTION_BTN_SIZE),
    );
    if btn_rect.left() < min_left {
        return None;
    }

    let id = ui.id().with(id_salt);
    let resp = ui
        .interact(btn_rect, id, Sense::click())
        .on_hover_text(tooltip);

    if resp.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    if ui.is_rect_visible(btn_rect) {
        let painter = ui.painter();
        if resp.hovered() {
            painter.rect_filled(btn_rect, Rounding::same(radii::SM - 2.0), hover_bg);
        }
        let fg = if resp.hovered() {
            hover_fg
        } else {
            colors::TEXT_MUTED
        };
        let glyph_rect = Rect::from_center_size(btn_rect.center(), Vec2::splat(11.5));
        match icon {
            RowActionIcon::Standard(ic) => paint_icon(painter, glyph_rect, ic, fg),
            RowActionIcon::Edit => paint_edit_icon(painter, glyph_rect, fg),
        }
    }

    Some((resp.clicked(), btn_rect.left() - ACTION_BTN_GAP))
}

/// 自绘极简 45° 铅笔矢量图标（用于行内重命名快捷按钮）。
fn paint_edit_icon(painter: &Painter, rect: Rect, color: Color32) {
    let size = rect.width().min(rect.height()).max(1.0);
    let sq = Rect::from_center_size(rect.center(), Vec2::splat(size));
    let sw = (size * 0.11).clamp(1.2, 1.8);
    let stroke = Stroke::new(sw, color);
    let pt =
        |x: f32, y: f32| -> Pos2 { pos2(sq.left() + x * sq.width(), sq.top() + y * sq.height()) };

    // 笔身轮廓（斜向铅笔 + 左下尖端）
    painter.add(Shape::closed_line(
        vec![
            pt(0.18, 0.82),
            pt(0.24, 0.58),
            pt(0.66, 0.16),
            pt(0.84, 0.34),
            pt(0.42, 0.76),
        ],
        stroke,
    ));
    // 笔帽分隔细线
    painter.line_segment([pt(0.56, 0.26), pt(0.74, 0.44)], stroke);
}
