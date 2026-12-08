use std::collections::HashSet;

use egui::{FontId, Painter, Sense, Stroke, Ui, Vec2};

use crate::model::{GraphDoc, GraphNode, NodeKind};
use crate::ui::tokens::colors;

pub(super) fn compute_visible_nodes(doc: &GraphDoc, query_lower: &str) -> HashSet<String> {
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

pub(super) fn count_nodes(doc: &GraphDoc) -> (usize, usize) {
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

pub(super) fn first_line_clean(s: &str) -> &str {
    s.lines().next().unwrap_or("").trim()
}

pub(super) fn node_short_label(node: &GraphNode) -> String {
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
pub(super) fn truncate_chars(s: &str, max_chars: usize) -> String {
    let mut chars = s.chars();
    let collected: String = chars.by_ref().take(max_chars).collect();
    if chars.next().is_some() {
        format!("{collected}…")
    } else {
        collected
    }
}

/// 按可用像素宽度安全截断单行文字（基于字符边界，绝不按字节切片）。
pub(super) fn fit_text_to_width(
    painter: &Painter,
    text: &str,
    font: FontId,
    max_width: f32,
) -> String {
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

pub(super) fn paint_horizontal_divider(ui: &mut Ui) {
    let (rect, _) = ui.allocate_exact_size(Vec2::new(ui.available_width(), 1.0), Sense::hover());
    if ui.is_rect_visible(rect) {
        ui.painter().line_segment(
            [rect.left_center(), rect.right_center()],
            Stroke::new(1.0, colors::DIVIDER),
        );
    }
}
