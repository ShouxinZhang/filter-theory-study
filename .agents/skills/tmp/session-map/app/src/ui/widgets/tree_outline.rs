use std::collections::HashSet;

use egui::{
    pos2, Align, Align2, Color32, CursorIcon, FontId, Frame, Key, Layout, Margin, Painter, Pos2,
    Rect, RichText, Rounding, ScrollArea, Sense, Shape, Stroke, Ui, Vec2,
};

use crate::model::{GraphDoc, GraphNode, NodeKind};
use crate::ui::atoms::{
    ghost_pill_button, icon_button, icon_label_button, inline_text_input, pill_badge,
    search_input, section_header,
};
use crate::ui::i18n::{fmt_outline_counts, fmt_outline_link_source, strings, Locale};
use crate::ui::icons::{paint_icon, Icon};
use crate::ui::tokens::{colors, radii, spacing};
use crate::ui::views::AppAction;

const INDENT_STEP: f32 = 14.0;
const ROW_HEIGHT: f32 = 29.0;
const ACTION_BTN_SIZE: f32 = 18.0;
const ACTION_BTN_GAP: f32 = 2.0;

#[derive(Debug, Default)]
pub struct OutlineState {
    pub search: String,
    pub creating_under: Option<String>,
    pub new_topic_title: String,
    pub renaming_node: Option<String>,
    pub rename_buffer: String,
    pub moving_node: Option<String>,
}

/// 渲染 L3 左侧可无限折叠时序思维树大纲微件。
pub fn render_tree_outline(
    ui: &mut Ui,
    doc: &GraphDoc,
    selected_node: Option<&str>,
    link_source: Option<&str>,
    state: &mut OutlineState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);

    // 清理已经不存在的瞬态编辑目标
    if let Some(id) = state.creating_under.as_deref() {
        if !doc.nodes.contains_key(id) {
            state.creating_under = None;
        }
    }
    if let Some(id) = state.renaming_node.as_deref() {
        if !doc.nodes.contains_key(id) {
            state.renaming_node = None;
        }
    }
    if let Some(id) = state.moving_node.as_deref() {
        if !doc.nodes.contains_key(id) {
            state.moving_node = None;
        }
    }

    let (topic_count, prompt_count) = count_nodes(doc);

    // ── 顶部标题与节点统计 ──
    ui.horizontal(|ui| {
        section_header(ui, s.outline_title);
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            if icon_button(ui, Icon::ChevronRight, s.outline_collapse_top_tip, false).clicked() {
                actions.push(AppAction::CollapseToTopLevel);
            }
            ui.label(
                RichText::new(fmt_outline_counts(locale, topic_count, prompt_count))
                    .size(11.0)
                    .color(colors::TEXT_MUTED),
            );
        });
    });

    ui.add_space(spacing::XS);

    // ── 搜索过滤框（带左侧放大镜与一键清空） ──
    let search_w = ui.available_width().max(100.0);
    search_input(ui, &mut state.search, s.outline_search_hint, search_w);

    ui.add_space(spacing::SM);

    // ── 快捷新建分支 + 语义连线模式横幅 ──
    ui.horizontal(|ui| {
        let is_creating = state.creating_under.is_some();
        if icon_label_button(
            ui,
            Icon::Plus,
            s.outline_new_branch,
            s.outline_new_branch_tip,
            is_creating,
        )
        .clicked()
        {
            if is_creating {
                state.creating_under = None;
                state.new_topic_title.clear();
            } else {
                let target_parent = selected_node
                    .filter(|id| doc.nodes.contains_key(*id))
                    .or_else(|| {
                        doc.nodes
                            .contains_key(&doc.active_topic_id)
                            .then_some(doc.active_topic_id.as_str())
                    })
                    .unwrap_or(doc.root_id.as_str())
                    .to_string();
                state.creating_under = Some(target_parent);
                state.new_topic_title.clear();
                state.renaming_node = None;
                state.moving_node = None;
            }
        }
    });

    if let Some(src_id) = link_source {
        ui.add_space(spacing::SM);
        let src_label = doc
            .nodes
            .get(src_id)
            .map(node_short_label)
            .unwrap_or_else(|| src_id.to_string());
        Frame::none()
            .fill(colors::CROSS_LINK_BG)
            .stroke(Stroke::new(1.0, colors::with_alpha(colors::CROSS_LINK, 160)))
            .rounding(Rounding::same(radii::SM))
            .inner_margin(Margin::symmetric(8.0, 5.0))
            .show(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.spacing_mut().item_spacing.x = 5.0;
                    let (icon_rect, _) = ui.allocate_exact_size(Vec2::splat(12.0), Sense::hover());
                    if ui.is_rect_visible(icon_rect) {
                        paint_icon(ui.painter(), icon_rect, Icon::Link, colors::CROSS_LINK);
                    }
                    ui.label(
                        RichText::new(fmt_outline_link_source(
                            locale,
                            &truncate_chars(&src_label, 12),
                        ))
                        .size(11.5)
                        .color(colors::CROSS_LINK),
                    );
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if ui
                            .add(
                                egui::Button::new(
                                    RichText::new(s.outline_cancel)
                                        .size(11.0)
                                        .color(colors::TEXT_PRIMARY),
                                )
                                .fill(colors::BG_ELEVATED)
                                .rounding(Rounding::same(radii::SM)),
                            )
                            .clicked()
                        {
                            actions.push(AppAction::CancelLinkMode);
                        }
                    });
                });
            });
    }

    ui.add_space(spacing::SM);
    paint_horizontal_divider(ui);
    ui.add_space(spacing::SM);

    // ── 搜索可见集合计算 ──
    let query = state.search.trim().to_lowercase();
    let visible_set = if query.is_empty() {
        None
    } else {
        Some(compute_visible_nodes(doc, &query))
    };

    // ── 无限层级可折叠时序树 ──
    ScrollArea::vertical()
        .id_salt("tree_outline_scroll")
        .auto_shrink([false, false])
        .show(ui, |ui| {
            ui.spacing_mut().item_spacing.y = 2.0;

            if !doc.nodes.contains_key(&doc.root_id) {
                ui.add_space(spacing::MD);
                ui.label(
                    RichText::new(s.outline_empty_tree)
                        .size(12.5)
                        .color(colors::TEXT_MUTED),
                );
                return;
            }

            if let Some(ref visible) = visible_set {
                if visible.is_empty() {
                    ui.add_space(spacing::MD);
                    ui.label(
                        RichText::new(s.outline_no_matches)
                            .size(12.5)
                            .color(colors::TEXT_MUTED),
                    );
                    return;
                }
            }

            let mut visited = HashSet::new();
            render_subtree(
                ui,
                doc,
                &doc.root_id,
                0,
                None,
                selected_node,
                link_source,
                visible_set.as_ref(),
                state,
                locale,
                actions,
                &mut visited,
            );
            ui.add_space(spacing::LG);
        });
}

#[allow(clippy::too_many_arguments)]
fn render_subtree(
    ui: &mut Ui,
    doc: &GraphDoc,
    node_id: &str,
    depth: usize,
    branch_idx: Option<usize>,
    selected_node: Option<&str>,
    link_source: Option<&str>,
    visible_set: Option<&HashSet<String>>,
    state: &mut OutlineState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
    visited: &mut HashSet<String>,
) {
    if !visited.insert(node_id.to_string()) {
        return;
    }

    if let Some(visible) = visible_set {
        if !visible.contains(node_id) {
            return;
        }
    }

    let Some(node) = doc.nodes.get(node_id) else {
        return;
    };

    render_node_row(
        ui,
        doc,
        node,
        depth,
        branch_idx,
        selected_node,
        link_source,
        state,
        locale,
        actions,
    );

    // 若正在此节点下新建子主题，紧跟展示内联输入框
    if state.creating_under.as_deref() == Some(node_id) {
        render_inline_create_box(ui, node_id, depth + 1, state, locale, actions);
    }

    // 若正在移动此节点，紧跟展示可选目标父节点列表
    if state.moving_node.as_deref() == Some(node_id) {
        render_inline_move_picker(ui, doc, node_id, depth + 1, state, locale, actions);
    }

    // 搜索过滤时自动展开命中子树；否则遵循节点 collapsed 状态
    let force_expand = visible_set.is_some() || state.creating_under.as_deref() == Some(node_id);
    if !node.collapsed || force_expand {
        for (child_pos, child_id) in node.children.iter().enumerate() {
            // 与画布一致：root_id 的直接子节点按顺序分配一级分支色 0, 1, 2...
            let child_branch = if depth == 0 {
                Some(child_pos)
            } else {
                branch_idx
            };
            render_subtree(
                ui,
                doc,
                child_id,
                depth + 1,
                child_branch,
                selected_node,
                link_source,
                visible_set,
                state,
                locale,
                actions,
                visited,
            );
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn render_node_row(
    ui: &mut Ui,
    doc: &GraphDoc,
    node: &GraphNode,
    depth: usize,
    branch_idx: Option<usize>,
    selected_node: Option<&str>,
    link_source: Option<&str>,
    state: &mut OutlineState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    let is_selected = selected_node == Some(node.id.as_str());
    let is_active_topic = node.id == doc.active_topic_id;
    let is_link_source = link_source == Some(node.id.as_str());
    let is_renaming = state.renaming_node.as_deref() == Some(node.id.as_str());
    let has_children = !node.children.is_empty();
    let branch_accent = branch_idx.map(colors::branch_color);

    let row_width = ui.available_width().max(120.0);
    let (row_rect, row_resp) =
        ui.allocate_exact_size(Vec2::new(row_width, ROW_HEIGHT), Sense::click());

    let pointer_in_row = ui
        .ctx()
        .pointer_hover_pos()
        .is_some_and(|p| row_rect.contains(p));
    let row_hovered = row_resp.hovered() || pointer_in_row;

    if row_hovered && !is_renaming {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    // ── 绘制行背景、缩进引导线与左侧状态亮条 ──
    if ui.is_rect_visible(row_rect) {
        let painter = ui.painter();

        // 行底色：连线起点 > 选中 > 当前活跃主题极淡底色 > 悬停
        let bg = if is_link_source {
            colors::CROSS_LINK_BG
        } else if is_selected {
            colors::BG_ACTIVE_ROW
        } else if is_active_topic {
            colors::with_alpha(colors::NODE_ACTIVE_TOPIC, 18)
        } else if row_hovered {
            colors::BG_HOVER
        } else {
            Color32::TRANSPARENT
        };

        if bg != Color32::TRANSPARENT {
            painter.rect_filled(row_rect, Rounding::same(radii::SM), bg);
        }

        // 选中行顶部极淡内高光
        if is_selected && !is_link_source {
            painter.line_segment(
                [
                    pos2(row_rect.left() + radii::SM, row_rect.top() + 0.5),
                    pos2(row_rect.right() - radii::SM, row_rect.top() + 0.5),
                ],
                Stroke::new(1.0, colors::TOP_HIGHLIGHT),
            );
        }

        // 树形缩进引导竖线（depth >= 1，精准对齐各级折叠箭头中心）
        if depth >= 1 {
            let guide_stroke = Stroke::new(1.0, colors::INDENT_GUIDE);
            for level in 0..depth {
                let gx = row_rect.left() + 13.0 + level as f32 * INDENT_STEP;
                painter.line_segment(
                    [
                        pos2(gx, row_rect.top() - 1.0),
                        pos2(gx, row_rect.bottom() + 1.0),
                    ],
                    guide_stroke,
                );
            }
        }

        // 左侧状态竖条与连线描边
        if is_link_source {
            painter.rect_stroke(
                row_rect,
                Rounding::same(radii::SM),
                Stroke::new(1.0, colors::CROSS_LINK),
            );
        } else if is_active_topic {
            // 当前活跃主题 2.5px 竖向亮条
            let bar_rect = Rect::from_min_max(
                pos2(row_rect.left() + 1.0, row_rect.top() + 4.0),
                pos2(row_rect.left() + 3.5, row_rect.bottom() - 4.0),
            );
            painter.rect_filled(bar_rect, Rounding::same(1.5), colors::NODE_ACTIVE_TOPIC);
        } else if is_selected {
            let bar_color = branch_accent.unwrap_or(colors::NODE_SELECTED_BORDER);
            let bar_rect = Rect::from_min_max(
                pos2(row_rect.left() + 1.0, row_rect.top() + 5.0),
                pos2(row_rect.left() + 3.0, row_rect.bottom() - 5.0),
            );
            painter.rect_filled(bar_rect, Rounding::same(1.5), bar_color);
        }
    }

    // ── 计算折叠箭头槽位 ──
    let indent_x = row_rect.left() + 6.0 + depth as f32 * INDENT_STEP;
    let chevron_rect = Rect::from_center_size(
        pos2(indent_x + 7.0, row_rect.center().y),
        Vec2::splat(16.0),
    );

    let mut chevron_clicked = false;
    if has_children {
        let chevron_id = ui.id().with(("outline_chevron", &node.id));
        let chevron_resp = ui.interact(chevron_rect, chevron_id, Sense::click());
        if chevron_resp.hovered() {
            ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
        }
        chevron_clicked = chevron_resp.clicked();
        if chevron_clicked {
            actions.push(AppAction::ToggleCollapse(node.id.clone()));
        }
        if ui.is_rect_visible(chevron_rect) {
            let icon = if node.collapsed {
                Icon::ChevronRight
            } else {
                Icon::ChevronDown
            };
            let color = if chevron_resp.hovered() {
                colors::TEXT_PRIMARY
            } else {
                colors::TEXT_MUTED
            };
            let icon_draw = Rect::from_center_size(chevron_rect.center(), Vec2::splat(10.5));
            paint_icon(ui.painter(), icon_draw, icon, color);
        }
    }

    // ── 右侧区域：静息态仅显示活跃主题“接收中”徽章；Hover/Selected 浮现快捷操作按钮 ──
    let mut action_clicked = false;
    let mut right_edge = row_rect.right() - 6.0;
    let min_right_for_actions = chevron_rect.right() + 28.0;

    if !is_renaming {
        if row_hovered || is_selected {
            // 按从右到左顺序排布 Hover-Only 快捷操作按钮：删除 / 连线 / 重命名 / +子主题 / (Prompt)查看回答
            let can_delete = node.kind == NodeKind::Topic && node.id != doc.root_id;
            if can_delete {
                if let Some((clicked, new_right)) = paint_row_action_btn(
                    ui,
                    right_edge,
                    row_rect.center().y,
                    min_right_for_actions,
                    ("outline_del", &node.id),
                    RowActionIcon::Standard(Icon::Trash),
                    s.outline_delete_topic_tip,
                    colors::DANGER,
                    colors::with_alpha(colors::DANGER, 36),
                ) {
                    right_edge = new_right;
                    if clicked {
                        action_clicked = true;
                        actions.push(AppAction::DeleteTopic(node.id.clone()));
                    }
                }
            }

            let is_link_target = link_source.is_some_and(|src| src != node.id);
            let link_tooltip = if is_link_target {
                s.outline_link_complete_tip
            } else {
                s.outline_link_start_tip
            };
            let (link_hover_fg, link_hover_bg) = if is_link_target {
                (colors::CROSS_LINK, colors::CROSS_LINK_BG)
            } else {
                (colors::TEXT_PRIMARY, colors::BG_PILL)
            };
            if let Some((clicked, new_right)) = paint_row_action_btn(
                ui,
                right_edge,
                row_rect.center().y,
                min_right_for_actions,
                ("outline_link", &node.id),
                RowActionIcon::Standard(Icon::Link),
                link_tooltip,
                link_hover_fg,
                link_hover_bg,
            ) {
                right_edge = new_right;
                if clicked {
                    action_clicked = true;
                    if let Some(src_id) = link_source {
                        if src_id != node.id {
                            actions.push(AppAction::CompleteLink {
                                from: src_id.to_string(),
                                to: node.id.clone(),
                                label: s.outline_default_link_label.to_string(),
                            });
                        } else {
                            actions.push(AppAction::CancelLinkMode);
                        }
                    } else {
                        actions.push(AppAction::StartLinkFrom(node.id.clone()));
                    }
                }
            }

            if let Some((clicked, new_right)) = paint_row_action_btn(
                ui,
                right_edge,
                row_rect.center().y,
                min_right_for_actions,
                ("outline_rename", &node.id),
                RowActionIcon::Edit,
                s.outline_rename,
                colors::TEXT_PRIMARY,
                colors::BG_PILL,
            ) {
                right_edge = new_right;
                if clicked {
                    action_clicked = true;
                    state.renaming_node = Some(node.id.clone());
                    state.rename_buffer = node.title.clone();
                    state.creating_under = None;
                    state.moving_node = None;
                }
            }

            if let Some((clicked, new_right)) = paint_row_action_btn(
                ui,
                right_edge,
                row_rect.center().y,
                min_right_for_actions,
                ("outline_add", &node.id),
                RowActionIcon::Standard(Icon::Plus),
                s.outline_add_child_tip,
                colors::NODE_ACTIVE_TOPIC,
                colors::NODE_ACTIVE_TOPIC_BG,
            ) {
                right_edge = new_right;
                if clicked {
                    action_clicked = true;
                    state.creating_under = Some(node.id.clone());
                    state.new_topic_title.clear();
                    state.renaming_node = None;
                    state.moving_node = None;
                }
            }

            if node.kind == NodeKind::Prompt {
                if let Some((clicked, new_right)) = paint_row_action_btn(
                    ui,
                    right_edge,
                    row_rect.center().y,
                    min_right_for_actions,
                    ("outline_reply", &node.id),
                    RowActionIcon::Standard(Icon::Reply),
                    s.outline_inspect_reply,
                    colors::NODE_ACTIVE_TOPIC,
                    colors::NODE_ACTIVE_TOPIC_BG,
                ) {
                    right_edge = new_right;
                    if clicked {
                        action_clicked = true;
                        actions.push(AppAction::InspectPromptReply(node.id.clone()));
                    }
                }
            }
        } else if node.kind == NodeKind::Topic && is_active_topic {
            let badge_w = 54.0;
            let badge_rect = Rect::from_min_max(
                pos2(right_edge - badge_w, row_rect.top() + 4.0),
                pos2(right_edge, row_rect.bottom() - 4.0),
            );
            if badge_rect.left() > chevron_rect.right() + 24.0 {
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
                right_edge = badge_rect.left() - 6.0;
            }
        }
    }

    // ── 节点主体内容（内联重命名 or 节点展示） ──
    let content_left = chevron_rect.right() + 4.0;
    let content_rect = Rect::from_min_max(
        pos2(content_left, row_rect.top()),
        pos2(right_edge.max(content_left + 12.0), row_rect.bottom()),
    );

    if is_renaming {
        let mut commit = false;
        let mut cancel = false;
        ui.allocate_new_ui(egui::UiBuilder::new().max_rect(content_rect), |ui| {
            ui.with_layout(Layout::left_to_right(Align::Center), |ui| {
                let edit_w = (content_rect.width() - 4.0).max(50.0);
                let resp =
                    inline_text_input(ui, &mut state.rename_buffer, s.outline_rename_hint, edit_w);
                if ui.input(|i| i.key_pressed(Key::Enter)) {
                    commit = true;
                } else if ui.input(|i| i.key_pressed(Key::Escape)) {
                    cancel = true;
                } else if resp.lost_focus() && !state.rename_buffer.trim().is_empty() {
                    commit = true;
                }
            });
        });

        if commit {
            let trimmed = state.rename_buffer.trim().to_string();
            if !trimmed.is_empty() {
                actions.push(AppAction::RenameNode {
                    node_id: node.id.clone(),
                    new_title: trimmed,
                });
            }
            state.renaming_node = None;
            state.rename_buffer.clear();
        } else if cancel {
            state.renaming_node = None;
            state.rename_buffer.clear();
        }
    } else if ui.is_rect_visible(content_rect) {
        let painter = ui.painter();
        match node.kind {
            NodeKind::Topic => {
                let text_left = if let Some(b_color) = branch_accent {
                    // 一级及以下分支主题：6px 直径分支色实心圆点（与画布视觉联动）
                    let dot_center = pos2(content_rect.left() + 6.0, content_rect.center().y);
                    if is_active_topic || is_selected {
                        painter.circle_filled(
                            dot_center,
                            5.0,
                            colors::with_alpha(b_color, 46),
                        );
                    }
                    painter.circle_filled(dot_center, 3.0, b_color);
                    dot_center.x + 9.0
                } else {
                    // 根节点使用思维树图标
                    let icon_rect = Rect::from_center_size(
                        pos2(content_rect.left() + 7.0, content_rect.center().y),
                        Vec2::splat(13.0),
                    );
                    let icon_color = if is_active_topic {
                        colors::NODE_ACTIVE_TOPIC
                    } else if is_selected {
                        colors::TEXT_PRIMARY
                    } else {
                        colors::TEXT_SECONDARY
                    };
                    paint_icon(painter, icon_rect, Icon::Tree, icon_color);
                    icon_rect.right() + 6.0
                };

                let avail_text_w = (content_rect.right() - text_left).max(16.0);
                let display_title = fit_text_to_width(
                    painter,
                    first_line_clean(&node.title),
                    FontId::proportional(13.0),
                    avail_text_w,
                );
                let text_color = if is_selected || is_active_topic {
                    colors::TEXT_PRIMARY
                } else {
                    colors::PILL_INACTIVE_FG
                };
                painter.text(
                    pos2(text_left, content_rect.center().y),
                    Align2::LEFT_CENTER,
                    display_title,
                    FontId::proportional(13.0),
                    text_color,
                );
            }
            NodeKind::Prompt => {
                let tag = match node.turn_index {
                    Some(idx) => format!("p{}", idx + 1),
                    None => "p?".to_string(),
                };
                let mono_font = FontId::monospace(11.5);
                let tag_color = if is_selected {
                    branch_accent.unwrap_or(colors::NODE_ACTIVE_TOPIC)
                } else if row_hovered {
                    colors::TEXT_SECONDARY
                } else {
                    colors::TEXT_MUTED
                };
                let tag_galley = painter.layout_no_wrap(tag, mono_font, tag_color);
                let tag_w = tag_galley.size().x;
                painter.galley(
                    pos2(
                        content_rect.left(),
                        content_rect.center().y - tag_galley.size().y * 0.5,
                    ),
                    tag_galley,
                    tag_color,
                );

                // Prompt 节点仅展示人类输入首行文字，绝不展示 Agent 回复
                let text_left = content_rect.left() + tag_w + 6.0;
                let avail_text_w = (content_rect.right() - text_left).max(16.0);
                let prompt_line = first_line_clean(&node.title);
                let display_text = if prompt_line.is_empty() {
                    s.outline_empty_prompt.to_string()
                } else {
                    fit_text_to_width(
                        painter,
                        prompt_line,
                        FontId::proportional(12.5),
                        avail_text_w,
                    )
                };
                let text_color = if is_selected {
                    colors::TEXT_PRIMARY
                } else {
                    colors::TEXT_SECONDARY
                };
                painter.text(
                    pos2(text_left, content_rect.center().y),
                    Align2::LEFT_CENTER,
                    display_text,
                    FontId::proportional(12.5),
                    text_color,
                );
            }
        }
    }

    // ── 整行左键点击 / 双击重命名（避开折叠箭头和右侧快捷按钮） ──
    if !chevron_clicked && !action_clicked && !is_renaming {
        if row_resp.double_clicked() {
            state.renaming_node = Some(node.id.clone());
            state.rename_buffer = node.title.clone();
            state.creating_under = None;
            state.moving_node = None;
        } else if row_resp.clicked() {
            actions.push(AppAction::SelectNode(node.id.clone()));
        }
    }

    // ── 右键上下文菜单 ──
    row_resp.context_menu(|ui| {
        ui.set_min_width(196.0);

        if ui.button(s.outline_add_child_tip).clicked() {
            state.creating_under = Some(node.id.clone());
            state.new_topic_title.clear();
            state.renaming_node = None;
            state.moving_node = None;
            ui.close_menu();
        }

        let active_label = if is_active_topic {
            s.outline_ctx_is_active
        } else {
            s.outline_ctx_set_active
        };
        if ui
            .add_enabled(!is_active_topic, egui::Button::new(active_label))
            .clicked()
        {
            actions.push(AppAction::SetActiveTopic(node.id.clone()));
            ui.close_menu();
        }

        if ui.button(s.outline_link_start_tip).clicked() {
            actions.push(AppAction::StartLinkFrom(node.id.clone()));
            ui.close_menu();
        }

        if let Some(src_id) = link_source {
            if src_id != node.id && ui.button(s.outline_link_complete_tip).clicked() {
                actions.push(AppAction::CompleteLink {
                    from: src_id.to_string(),
                    to: node.id.clone(),
                    label: s.outline_default_link_label.to_string(),
                });
                ui.close_menu();
            }
        }

        ui.separator();

        if ui.button(s.outline_rename).clicked() {
            state.renaming_node = Some(node.id.clone());
            state.rename_buffer = node.title.clone();
            state.creating_under = None;
            state.moving_node = None;
            ui.close_menu();
        }

        if node.id != doc.root_id && ui.button(s.outline_ctx_move_to).clicked() {
            state.moving_node = Some(node.id.clone());
            state.creating_under = None;
            state.renaming_node = None;
            ui.close_menu();
        }

        if node.kind == NodeKind::Prompt {
            ui.separator();
            if ui.button(s.outline_inspect_reply).clicked() {
                actions.push(AppAction::InspectPromptReply(node.id.clone()));
                ui.close_menu();
            }
        }

        if node.kind == NodeKind::Topic && node.id != doc.root_id {
            ui.separator();
            if ui
                .button(RichText::new(s.outline_delete_topic_tip).color(colors::DANGER))
                .clicked()
            {
                actions.push(AppAction::DeleteTopic(node.id.clone()));
                ui.close_menu();
            }
        }
    });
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
    let pt = |x: f32, y: f32| -> Pos2 { pos2(sq.left() + x * sq.width(), sq.top() + y * sq.height()) };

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

/// 在目标父节点下方内联渲染“新建子主题”输入卡片。
fn render_inline_create_box(
    ui: &mut Ui,
    parent_id: &str,
    depth: usize,
    state: &mut OutlineState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    let indent = (depth as f32 * INDENT_STEP).min(96.0);
    let mut submit = false;
    let mut cancel = false;

    ui.horizontal(|ui| {
        ui.add_space(indent);
        let frame_resp = Frame::none()
            .fill(colors::BG_ELEVATED)
            .stroke(Stroke::new(
                1.0,
                colors::with_alpha(colors::NODE_ACTIVE_TOPIC, 150),
            ))
            .rounding(Rounding::same(radii::MD))
            .inner_margin(Margin::symmetric(8.0, 7.0))
            .show(ui, |ui| {
                let box_w = (ui.available_width() - 8.0).max(120.0);
                ui.set_width(box_w);
                ui.vertical(|ui| {
                    ui.spacing_mut().item_spacing.y = 6.0;
                    let _resp = inline_text_input(
                        ui,
                        &mut state.new_topic_title,
                        s.outline_new_topic_hint,
                        box_w,
                    );
                    if ui.input(|i| i.key_pressed(Key::Enter)) {
                        submit = true;
                    } else if ui.input(|i| i.key_pressed(Key::Escape)) {
                        cancel = true;
                    }
                    ui.horizontal(|ui| {
                        let can_submit = !state.new_topic_title.trim().is_empty();
                        if ui
                            .add_enabled(
                                can_submit,
                                egui::Button::new(
                                    RichText::new(s.outline_create).size(11.5).color(if can_submit {
                                        colors::PILL_ACTIVE_FG
                                    } else {
                                        colors::TEXT_MUTED
                                    }),
                                )
                                .fill(if can_submit {
                                    colors::PILL_ACTIVE_BG
                                } else {
                                    colors::BG_PILL
                                })
                                .rounding(Rounding::same(radii::PILL)),
                            )
                            .clicked()
                        {
                            submit = true;
                        }
                        if ghost_pill_button(ui, s.outline_cancel, false).clicked() {
                            cancel = true;
                        }
                    });
                });
            });

        let r = frame_resp.response.rect;
        if ui.is_rect_visible(r) {
            ui.painter().line_segment(
                [
                    pos2(r.left() + radii::MD, r.top() + 1.0),
                    pos2(r.right() - radii::MD, r.top() + 1.0),
                ],
                Stroke::new(1.0, colors::TOP_HIGHLIGHT),
            );
        }
    });

    if submit {
        let title = state.new_topic_title.trim().to_string();
        if !title.is_empty() {
            actions.push(AppAction::CreateChildTopic {
                parent_id: parent_id.to_string(),
                title,
            });
            state.creating_under = None;
            state.new_topic_title.clear();
        }
    } else if cancel {
        state.creating_under = None;
        state.new_topic_title.clear();
    }
}

/// 在目标节点下方内联渲染“移动到其他节点...”候选父节点选择器。
fn render_inline_move_picker(
    ui: &mut Ui,
    doc: &GraphDoc,
    moving_id: &str,
    depth: usize,
    state: &mut OutlineState,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    let indent = (depth as f32 * INDENT_STEP).min(72.0);
    let current_parent = doc
        .nodes
        .get(moving_id)
        .and_then(|n| n.parent_id.as_deref());

    // 收集按树前序排列的合法目标节点（排除自身与所有后代）
    let mut candidates: Vec<(String, usize)> = Vec::new();
    let mut visited = HashSet::new();
    collect_move_candidates(doc, &doc.root_id, 0, moving_id, &mut visited, &mut candidates);

    let mut chosen_parent: Option<String> = None;
    let mut close_picker = false;

    ui.horizontal(|ui| {
        ui.add_space(indent);
        Frame::none()
            .fill(colors::BG_ELEVATED)
            .stroke(Stroke::new(1.0, colors::NODE_TOPIC_BORDER))
            .rounding(Rounding::same(radii::MD))
            .inner_margin(Margin::symmetric(8.0, 6.0))
            .show(ui, |ui| {
                let box_w = (ui.available_width() - 8.0).max(140.0);
                ui.set_width(box_w);
                ui.vertical(|ui| {
                    ui.spacing_mut().item_spacing.y = 4.0;
                    ui.horizontal(|ui| {
                        ui.label(
                            RichText::new(s.outline_move_picker_title)
                                .size(11.5)
                                .strong()
                                .color(colors::TEXT_SECONDARY),
                        );
                        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                            if icon_button(ui, Icon::Close, s.outline_move_cancel_tip, false)
                                .clicked()
                            {
                                close_picker = true;
                            }
                        });
                    });

                    ScrollArea::vertical()
                        .id_salt(("move_picker_scroll", moving_id))
                        .max_height(150.0)
                        .auto_shrink([false, true])
                        .show(ui, |ui| {
                            ui.spacing_mut().item_spacing.y = 2.0;
                            for (cand_id, cand_depth) in &candidates {
                                let Some(cand_node) = doc.nodes.get(cand_id) else {
                                    continue;
                                };
                                let is_current = current_parent == Some(cand_id.as_str());
                                let prefix = "  ".repeat((*cand_depth).min(6));
                                let label = format!(
                                    "{prefix}{}{}",
                                    truncate_chars(&node_short_label(cand_node), 20),
                                    if is_current {
                                        s.outline_move_current_suffix
                                    } else {
                                        ""
                                    }
                                );
                                let btn = egui::Button::new(
                                    RichText::new(label).size(12.0).color(if is_current {
                                        colors::TEXT_MUTED
                                    } else {
                                        colors::TEXT_PRIMARY
                                    }),
                                )
                                .fill(colors::BG_SURFACE)
                                .rounding(Rounding::same(radii::SM))
                                .min_size(Vec2::new((box_w - 8.0).max(80.0), 22.0));

                                if ui.add_enabled(!is_current, btn).clicked() {
                                    chosen_parent = Some(cand_id.clone());
                                }
                            }
                        });
                });
            });
    });

    if let Some(new_parent_id) = chosen_parent {
        actions.push(AppAction::MoveNode {
            node_id: moving_id.to_string(),
            new_parent_id,
        });
        state.moving_node = None;
    } else if close_picker || ui.input(|i| i.key_pressed(Key::Escape)) {
        state.moving_node = None;
    }
}

fn collect_move_candidates(
    doc: &GraphDoc,
    node_id: &str,
    depth: usize,
    moving_id: &str,
    visited: &mut HashSet<String>,
    out: &mut Vec<(String, usize)>,
) {
    // 跳过自身及其整个子树，防止成环
    if node_id == moving_id || !visited.insert(node_id.to_string()) {
        return;
    }
    let Some(node) = doc.nodes.get(node_id) else {
        return;
    };
    out.push((node_id.to_string(), depth));
    for child in &node.children {
        collect_move_candidates(doc, child, depth + 1, moving_id, visited, out);
    }
}

fn compute_visible_nodes(doc: &GraphDoc, query_lower: &str) -> HashSet<String> {
    let mut visible = HashSet::new();
    let mut visited = HashSet::new();
    if doc.nodes.contains_key(&doc.root_id) {
        mark_matching_subtree(doc, &doc.root_id, query_lower, &mut visited, &mut visible);
    }
    visible
}

fn mark_matching_subtree(
    doc: &GraphDoc,
    node_id: &str,
    query_lower: &str,
    visited: &mut HashSet<String>,
    visible: &mut HashSet<String>,
) -> bool {
    if !visited.insert(node_id.to_string()) {
        return false;
    }
    let Some(node) = doc.nodes.get(node_id) else {
        return false;
    };

    let self_match = node.title.to_lowercase().contains(query_lower)
        || node
            .turn_index
            .is_some_and(|idx| format!("p{}", idx + 1).contains(query_lower));

    let mut child_match = false;
    for child in &node.children {
        if mark_matching_subtree(doc, child, query_lower, visited, visible) {
            child_match = true;
        }
    }

    if self_match || child_match {
        visible.insert(node_id.to_string());
        true
    } else {
        false
    }
}

fn count_nodes(doc: &GraphDoc) -> (usize, usize) {
    let mut topics = 0;
    let mut prompts = 0;
    for node in doc.nodes.values() {
        match node.kind {
            NodeKind::Topic => topics += 1,
            NodeKind::Prompt => prompts += 1,
        }
    }
    (topics, prompts)
}

fn first_line_clean(s: &str) -> &str {
    s.lines().next().unwrap_or("").trim()
}

fn node_short_label(node: &GraphNode) -> String {
    match node.kind {
        NodeKind::Topic => first_line_clean(&node.title).to_string(),
        NodeKind::Prompt => {
            let prefix = node
                .turn_index
                .map(|i| format!("p{} ", i + 1))
                .unwrap_or_default();
            format!("{prefix}{}", first_line_clean(&node.title))
        }
    }
}

/// UTF-8 安全字符截断，超长时追加省略号 `…`。
fn truncate_chars(s: &str, max_chars: usize) -> String {
    let mut chars = s.chars();
    let collected: String = chars.by_ref().take(max_chars).collect();
    if chars.next().is_some() {
        format!("{collected}…")
    } else {
        collected
    }
}

/// 按可用像素宽度安全截断单行文字（基于字符边界，绝不按字节切片）。
fn fit_text_to_width(painter: &Painter, text: &str, font: FontId, max_width: f32) -> String {
    let full = painter.layout_no_wrap(text.to_string(), font.clone(), colors::TEXT_PRIMARY);
    if full.size().x <= max_width {
        return text.to_string();
    }

    let chars: Vec<char> = text.chars().collect();
    let mut lo = 0usize;
    let mut hi = chars.len();
    while lo < hi {
        let mid = (lo + hi).div_ceil(2);
        let candidate: String = chars[..mid].iter().collect::<String>() + "…";
        let w = painter
            .layout_no_wrap(candidate, font.clone(), colors::TEXT_PRIMARY)
            .size()
            .x;
        if w <= max_width {
            lo = mid;
        } else {
            hi = mid - 1;
        }
    }

    if lo == 0 {
        "…".to_string()
    } else {
        chars[..lo].iter().collect::<String>() + "…"
    }
}

fn paint_horizontal_divider(ui: &mut Ui) {
    let (rect, _) = ui.allocate_exact_size(Vec2::new(ui.available_width(), 1.0), Sense::hover());
    if ui.is_rect_visible(rect) {
        ui.painter().line_segment(
            [rect.left_center(), rect.right_center()],
            Stroke::new(1.0, colors::DIVIDER),
        );
    }
}
