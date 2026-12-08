use egui::{pos2, vec2, Align2, Color32, FontId, Painter, Rect, Rounding, Shape, Stroke, Vec2};

use crate::model::GraphNode;
use crate::ui::icons::{paint_icon, Icon};
use crate::ui::tokens::{colors, radii};

use super::viewport::{first_non_empty_line, fit_text_to_width};

/// 绘制精致顶部 1px 玻璃微高光线（自动避让左右圆角）。
fn paint_top_highlight(painter: &Painter, rect: Rect, radius: f32) {
    let inset_x = (radius * 0.85).min(rect.width() * 0.35);
    let x0 = rect.left() + inset_x;
    let x1 = rect.right() - inset_x;
    if x1 > x0 + 2.0 {
        let y = rect.top() + 1.0;
        painter.line_segment(
            [pos2(x0, y), pos2(x1, y)],
            Stroke::new(1.0, colors::TOP_HIGHLIGHT),
        );
    }
}

/// 绘制 Topic 主题圆角卡片（柔和阴影 + 顶边微高光 + 左侧分支色条与微发光图标底板 + 外圈光晕）。
#[allow(clippy::too_many_arguments)]
pub(super) fn paint_topic_card(
    painter: &Painter,
    rect: Rect,
    node: &GraphNode,
    branch_color: Color32,
    zoom: f32,
    is_selected: bool,
    is_active_topic: bool,
    is_link_highlight: bool,
    hovered: bool,
    has_children: bool,
    unnamed_fallback: &str,
) {
    paint_topic_shell(
        painter,
        rect,
        branch_color,
        zoom,
        is_selected,
        is_active_topic,
        is_link_highlight,
        hovered,
    );

    let icon_right = paint_topic_left_accents(
        painter,
        rect,
        branch_color,
        zoom,
        is_active_topic || is_selected || hovered,
    );
    let text_right = paint_topic_right_indicator(
        painter,
        rect,
        node,
        branch_color,
        zoom,
        is_active_topic,
        has_children,
    );

    // 主题标题单行文字（微偏移加粗质感）
    let text_left = icon_right + (8.0 * zoom).clamp(4.0, 12.0);
    let avail_w = (text_right - text_left).max(12.0);

    let font_size = (13.5 * zoom).clamp(9.0, 20.0);
    let font_id = FontId::proportional(font_size);
    let first_line = first_non_empty_line(&node.title, unnamed_fallback);
    let display = fit_text_to_width(painter, first_line, &font_id, avail_w);

    let galley = painter.layout_no_wrap(display, font_id, colors::TEXT_PRIMARY);
    let text_pos = pos2(text_left, rect.center().y - galley.size().y * 0.5);
    painter.galley(text_pos, galley.clone(), colors::TEXT_PRIMARY);
    painter.galley(pos2(text_pos.x + 0.35, text_pos.y), galley, colors::TEXT_PRIMARY);
}

#[allow(clippy::too_many_arguments)]
fn paint_topic_shell(
    painter: &Painter,
    rect: Rect,
    branch_color: Color32,
    zoom: f32,
    is_selected: bool,
    is_active_topic: bool,
    is_link_highlight: bool,
    hovered: bool,
) {
    let radius = (radii::LG * zoom).clamp(6.0, 18.0);
    let rounding = Rounding::same(radius);

    // 柔和底阴影
    let shadow_offset = vec2(0.0, (3.0 * zoom).clamp(1.5, 6.0));
    painter.rect_filled(rect.translate(shadow_offset), rounding, colors::CARD_SHADOW);

    // 选中 / 活跃 / 连线态柔和外圈扩散光晕（双层低透明描边）
    let glow_accent = if is_link_highlight {
        Some(colors::CROSS_LINK)
    } else if is_selected || is_active_topic {
        Some(branch_color)
    } else {
        None
    };
    if let Some(accent) = glow_accent {
        let outer_expand = (4.2 * zoom).clamp(2.2, 6.5);
        let inner_expand = (2.0 * zoom).clamp(1.1, 3.2);
        let (outer_alpha, inner_alpha) = if is_selected || is_link_highlight {
            (0x22, 0x48)
        } else {
            (0x18, 0x34)
        };
        painter.rect_stroke(
            rect.expand(outer_expand),
            Rounding::same(radius + outer_expand * 0.6),
            Stroke::new(
                (1.6 * zoom).clamp(1.0, 2.4),
                colors::with_alpha(accent, outer_alpha),
            ),
        );
        painter.rect_stroke(
            rect.expand(inner_expand),
            Rounding::same(radius + inner_expand * 0.5),
            Stroke::new(
                (1.2 * zoom).clamp(0.9, 2.0),
                colors::with_alpha(accent, inner_alpha),
            ),
        );
    }

    // 卡片底板 + 活跃态极淡分支色染层 + 顶部 1px 微高光
    let bg = if hovered {
        colors::BG_HOVER
    } else {
        colors::NODE_TOPIC_BG
    };
    painter.rect_filled(rect, rounding, bg);
    if is_active_topic {
        painter.rect_filled(rect, rounding, colors::with_alpha(branch_color, 0x18));
    }
    paint_top_highlight(painter, rect, radius);

    // 卡片精致边框
    let (stroke_w, stroke_color) = if is_link_highlight {
        (1.8, colors::CROSS_LINK)
    } else if is_selected {
        (1.6, colors::NODE_SELECTED_BORDER)
    } else if is_active_topic {
        (1.3, colors::with_alpha(branch_color, 0xCC))
    } else if hovered {
        (1.1, colors::with_alpha(branch_color, 0x88))
    } else {
        (1.0, colors::NODE_TOPIC_BORDER)
    };
    painter.rect_stroke(rect, rounding, Stroke::new(stroke_w, stroke_color));
}

fn paint_topic_left_accents(
    painter: &Painter,
    rect: Rect,
    branch_color: Color32,
    zoom: f32,
    emphasized: bool,
) -> f32 {
    // 左侧 3px 竖向分支色条
    let bar_x = rect.left() + (6.0 * zoom).clamp(3.5, 9.0);
    let bar_w = (3.0 * zoom).clamp(2.0, 4.0);
    let bar_max_h = (rect.height() - 6.0).max(6.0);
    let bar_h = (rect.height() * 0.54).clamp(6.0, bar_max_h);
    let bar_rect =
        Rect::from_center_size(pos2(bar_x + bar_w * 0.5, rect.center().y), vec2(bar_w, bar_h));
    let bar_alpha = if emphasized { 0xFF } else { 0xCC };
    painter.rect_filled(
        bar_rect,
        Rounding::same(radii::PILL),
        colors::with_alpha(branch_color, bar_alpha),
    );

    // 微发光分支色图标底板 + Branch 矢量图标
    let icon_gap = (7.0 * zoom).clamp(4.0, 10.0);
    let icon_box_max = (rect.height() * 0.72).max(10.0);
    let icon_box_size = (21.0 * zoom).clamp(10.0, icon_box_max);
    let icon_box_rect = Rect::from_center_size(
        pos2(bar_rect.right() + icon_gap + icon_box_size * 0.5, rect.center().y),
        Vec2::splat(icon_box_size),
    );
    let icon_box_rounding = Rounding::same((radii::SM * zoom).clamp(3.0, 8.0));
    painter.rect_filled(
        icon_box_rect,
        icon_box_rounding,
        colors::with_alpha(branch_color, 0x22),
    );
    painter.rect_stroke(
        icon_box_rect,
        icon_box_rounding,
        Stroke::new(0.8, colors::with_alpha(branch_color, 0x4C)),
    );
    let icon_inner = icon_box_rect.shrink((icon_box_size * 0.20).max(1.5));
    paint_icon(painter, icon_inner, Icon::Branch, branch_color);
    icon_box_rect.right()
}

fn paint_topic_right_indicator(
    painter: &Painter,
    rect: Rect,
    node: &GraphNode,
    branch_color: Color32,
    zoom: f32,
    is_active_topic: bool,
    has_children: bool,
) -> f32 {
    let collapse_clearance = if has_children {
        (13.0 * zoom).clamp(8.0, 18.0)
    } else {
        (8.0 * zoom).clamp(5.0, 12.0)
    };
    let text_right = rect.right() - collapse_clearance;

    if is_active_topic {
        let outer_r = (5.4 * zoom).clamp(2.8, 7.6);
        let inner_r = (2.6 * zoom).clamp(1.5, 4.0);
        let dot_center = pos2(text_right - outer_r, rect.center().y);
        painter.circle_filled(dot_center, outer_r, colors::with_alpha(branch_color, 0x36));
        painter.circle_filled(dot_center, inner_r, branch_color);
        return dot_center.x - outer_r - (6.0 * zoom).clamp(3.0, 8.0);
    }

    if has_children && !node.collapsed {
        let count_text = node.children.len().to_string();
        let count_font = FontId::monospace((10.0 * zoom).clamp(7.5, 13.5));
        let count_galley = painter.layout_no_wrap(count_text, count_font, colors::TEXT_MUTED);
        let pill_pad_x = (4.5 * zoom).clamp(2.5, 7.0);
        let pill_w = count_galley.size().x + pill_pad_x * 2.0;
        let pill_max_h = (rect.height() * 0.62).max(10.0);
        let pill_h = (count_galley.size().y + 3.0 * zoom).clamp(10.0, pill_max_h);
        let count_rect = Rect::from_center_size(
            pos2(text_right - pill_w * 0.5, rect.center().y),
            vec2(pill_w, pill_h),
        );
        painter.rect_filled(
            count_rect,
            Rounding::same(radii::PILL),
            colors::with_alpha(branch_color, 0x16),
        );
        painter.galley(
            pos2(
                count_rect.center().x - count_galley.size().x * 0.5,
                count_rect.center().y - count_galley.size().y * 0.5,
            ),
            count_galley,
            colors::TEXT_MUTED,
        );
        return count_rect.left() - (6.0 * zoom).clamp(3.0, 8.0);
    }

    text_right
}

/// 绘制 Prompt 紧凑单行暗卡片（柔和阴影 + 顶边微高光 + 分支色 p{N} 徽标 + 克制 Reply 角标）。
#[allow(clippy::too_many_arguments)]
pub(super) fn paint_prompt_card(
    painter: &Painter,
    rect: Rect,
    node: &GraphNode,
    branch_color: Color32,
    zoom: f32,
    is_selected: bool,
    is_link_highlight: bool,
    hovered: bool,
    reply_btn_rect: Option<Rect>,
    reply_hovered: bool,
    empty_fallback: &str,
) {
    paint_prompt_shell(
        painter,
        rect,
        branch_color,
        zoom,
        is_selected,
        is_link_highlight,
        hovered,
    );

    let pad_x = (10.0 * zoom).clamp(5.0, 16.0);
    let gap = (8.0 * zoom).clamp(4.0, 12.0);
    let badge_right = paint_prompt_index_badge(painter, rect, node, branch_color, zoom, pad_x);
    let text_right = paint_prompt_reply_button(
        painter,
        rect,
        branch_color,
        zoom,
        hovered,
        reply_btn_rect,
        reply_hovered,
        pad_x,
        gap,
    );

    // 中间单行人类输入首行文字（安全字符截断，绝不显示 Agent 长回复）
    let text_left = badge_right + gap;
    let avail_w = (text_right - text_left).max(10.0);
    let text_font = FontId::proportional((12.5 * zoom).clamp(8.5, 19.0));
    let first_line = first_non_empty_line(&node.title, empty_fallback);
    let display = fit_text_to_width(painter, first_line, &text_font, avail_w);
    let galley = painter.layout_no_wrap(display, text_font, colors::TEXT_PRIMARY);
    painter.galley(
        pos2(text_left, rect.center().y - galley.size().y * 0.5),
        galley,
        colors::TEXT_PRIMARY,
    );
}

fn paint_prompt_shell(
    painter: &Painter,
    rect: Rect,
    branch_color: Color32,
    zoom: f32,
    is_selected: bool,
    is_link_highlight: bool,
    hovered: bool,
) {
    let radius = (radii::MD * zoom).clamp(4.0, 14.0);
    let rounding = Rounding::same(radius);

    // 柔和底阴影
    let shadow_offset = vec2(0.0, (2.6 * zoom).clamp(1.2, 5.2));
    painter.rect_filled(rect.translate(shadow_offset), rounding, colors::CARD_SHADOW);

    // 选中 / 连线态柔和外圈光晕
    if is_link_highlight || is_selected {
        let accent = if is_link_highlight {
            colors::CROSS_LINK
        } else {
            branch_color
        };
        let outer_expand = (3.4 * zoom).clamp(1.8, 5.4);
        let inner_expand = (1.6 * zoom).clamp(0.9, 2.6);
        painter.rect_stroke(
            rect.expand(outer_expand),
            Rounding::same(radius + outer_expand * 0.5),
            Stroke::new((1.4 * zoom).clamp(0.9, 2.2), colors::with_alpha(accent, 0x20)),
        );
        painter.rect_stroke(
            rect.expand(inner_expand),
            Rounding::same(radius + inner_expand * 0.4),
            Stroke::new((1.1 * zoom).clamp(0.8, 1.8), colors::with_alpha(accent, 0x42)),
        );
    }

    // 卡片主体底色 + 1px 顶部微高光边 + 精致边框
    let bg = if hovered {
        colors::BG_HOVER
    } else {
        colors::NODE_PROMPT_BG
    };
    painter.rect_filled(rect, rounding, bg);
    paint_top_highlight(painter, rect, radius);

    let (stroke_w, stroke_color) = if is_link_highlight {
        (1.8, colors::CROSS_LINK)
    } else if is_selected {
        (1.6, colors::NODE_SELECTED_BORDER)
    } else if hovered {
        (1.1, colors::with_alpha(branch_color, 0x78))
    } else {
        (1.0, colors::NODE_PROMPT_BORDER)
    };
    painter.rect_stroke(rect, rounding, Stroke::new(stroke_w, stroke_color));
}

fn paint_prompt_index_badge(
    painter: &Painter,
    rect: Rect,
    node: &GraphNode,
    branch_color: Color32,
    zoom: f32,
    pad_x: f32,
) -> f32 {
    let badge_label = match node.turn_index {
        Some(n) => format!("p{}", n + 1),
        None => "p?".to_string(),
    };
    let badge_text_color = colors::with_alpha(branch_color, 0xE6);
    let badge_font = FontId::monospace((11.0 * zoom).clamp(8.0, 17.0));
    let badge_galley = painter.layout_no_wrap(badge_label, badge_font, badge_text_color);
    let badge_pad_x = (6.0 * zoom).clamp(3.0, 9.0);
    let max_badge_h = (rect.height() * 0.78).max(10.0);
    let badge_h = (badge_galley.size().y + 4.5 * zoom).clamp(10.0, max_badge_h);
    let badge_w = badge_galley.size().x + badge_pad_x * 2.0;
    let badge_rect = Rect::from_min_size(
        pos2(rect.left() + pad_x, rect.center().y - badge_h * 0.5),
        vec2(badge_w, badge_h),
    );
    let badge_rounding = Rounding::same((radii::SM * zoom).clamp(3.0, 8.0));
    painter.rect_filled(badge_rect, badge_rounding, colors::BG_PILL);
    painter.rect_filled(
        badge_rect,
        badge_rounding,
        colors::with_alpha(branch_color, 0x1A),
    );
    painter.rect_stroke(
        badge_rect,
        badge_rounding,
        Stroke::new(1.0, colors::with_alpha(branch_color, 0x4E)),
    );
    painter.galley(
        pos2(
            badge_rect.center().x - badge_galley.size().x * 0.5,
            badge_rect.center().y - badge_galley.size().y * 0.5,
        ),
        badge_galley,
        badge_text_color,
    );
    badge_rect.right()
}

#[allow(clippy::too_many_arguments)]
fn paint_prompt_reply_button(
    painter: &Painter,
    rect: Rect,
    branch_color: Color32,
    zoom: f32,
    hovered: bool,
    reply_btn_rect: Option<Rect>,
    reply_hovered: bool,
    pad_x: f32,
    gap: f32,
) -> f32 {
    let Some(btn_rect) = reply_btn_rect else {
        return rect.right() - pad_x;
    };
    let btn_rounding = Rounding::same((radii::SM * zoom).clamp(3.0, 8.0));
    if reply_hovered {
        painter.rect_filled(btn_rect, btn_rounding, colors::BG_ELEVATED);
        painter.rect_filled(
            btn_rect,
            btn_rounding,
            colors::with_alpha(branch_color, 0x26),
        );
        painter.rect_stroke(btn_rect, btn_rounding, Stroke::new(1.0, branch_color));
        paint_icon(
            painter,
            btn_rect.shrink(btn_rect.width() * 0.22),
            Icon::Reply,
            branch_color,
        );
    } else {
        let quiet_bg = if hovered {
            colors::with_alpha(colors::BG_PILL, 0x90)
        } else {
            colors::with_alpha(colors::BG_PILL, 0x48)
        };
        let quiet_stroke = if hovered {
            colors::with_alpha(colors::DIVIDER, 0xD0)
        } else {
            colors::with_alpha(colors::DIVIDER, 0x70)
        };
        let quiet_icon = if hovered {
            colors::TEXT_SECONDARY
        } else {
            colors::with_alpha(colors::TEXT_MUTED, 0xA8)
        };
        painter.rect_filled(btn_rect, btn_rounding, quiet_bg);
        painter.rect_stroke(btn_rect, btn_rounding, Stroke::new(1.0, quiet_stroke));
        paint_icon(
            painter,
            btn_rect.shrink(btn_rect.width() * 0.22),
            Icon::Reply,
            quiet_icon,
        );
    }
    btn_rect.left() - gap
}

/// 绘制节点边缘折叠/展开角标（展开态实心 `▾`，折叠态 `+N` 隐藏后代数）。
pub(super) fn paint_collapse_badge(
    painter: &Painter,
    rect: Rect,
    collapsed: bool,
    hidden_count: usize,
    branch_color: Color32,
    zoom: f32,
    hovered: bool,
) {
    let rounding = Rounding::same(radii::PILL);
    painter.rect_filled(rect, rounding, colors::BG_ELEVATED);
    if collapsed {
        painter.rect_filled(rect, rounding, colors::with_alpha(branch_color, 0x26));
    }

    let border = if hovered {
        colors::NODE_SELECTED_BORDER
    } else if collapsed {
        branch_color
    } else {
        colors::NODE_TOPIC_BORDER
    };
    painter.rect_stroke(rect, rounding, Stroke::new(1.0, border));

    if collapsed {
        let label = format!("+{hidden_count}");
        let font = FontId::monospace((10.5 * zoom).clamp(8.5, 15.0));
        painter.text(
            rect.center(),
            Align2::CENTER_CENTER,
            label,
            font,
            colors::TEXT_PRIMARY,
        );
    } else {
        // 矢量绘制实心 `▾` 下三角，规避跨字体缺字
        let c = rect.center();
        let half_w = (3.4 * zoom).clamp(2.5, 5.5);
        let half_h = (2.4 * zoom).clamp(1.8, 4.0);
        let tri = vec![
            pos2(c.x - half_w, c.y - half_h * 0.7),
            pos2(c.x + half_w, c.y - half_h * 0.7),
            pos2(c.x, c.y + half_h),
        ];
        let color = if hovered {
            colors::TEXT_PRIMARY
        } else {
            colors::TEXT_SECONDARY
        };
        painter.add(Shape::convex_polygon(tri, color, Stroke::NONE));
    }
}
