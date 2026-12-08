//! 纯几何树形自动布局与跨枝三次贝塞尔连线计算引擎。
//!
//! 零 `egui` 依赖，全部为确定性纯数学计算，可独立单元测试。

use std::collections::{BTreeMap, HashMap, HashSet};

use crate::model::{CrossLink, GraphDoc, GraphNode, NodeKind};

/// 节点与布局几何常量
const TOPIC_SIZE: [f32; 2] = [220.0, 44.0];
const PROMPT_SIZE: [f32; 2] = [280.0, 48.0];

/// 横向思维导图间距常量
const H_COL_GAP: f32 = 92.0;
const H_SIBLING_GAP: f32 = 18.0;
const H_ROOT_GAP: f32 = 36.0;

/// 纵向层次树间距常量
const V_ROW_GAP: f32 = 76.0;
const V_SIBLING_GAP: f32 = 24.0;
const V_ROOT_GAP: f32 = 48.0;

/// 贝塞尔曲线切线与跨枝弧度参数
const H_BEZIER_MIN_TANGENT: f32 = 32.0;
const V_BEZIER_MIN_TANGENT: f32 = 28.0;
const CROSS_ARC_RATIO: f32 = 0.22;
const CROSS_ARC_MIN: f32 = 36.0;
const CROSS_ARC_MAX: f32 = 140.0;
const CROSS_PARALLEL_STEP: f32 = 22.0;
const SELF_LOOP_OFFSET_X: f32 = 48.0;
const SELF_LOOP_OFFSET_Y: f32 = 56.0;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum LayoutMode {
    #[default]
    HorizontalMindMap,
    VerticalTree,
}

#[derive(Debug, Clone)]
pub struct NodePlacement {
    pub node_id: String,
    pub pos: [f32; 2], // 节点左上角逻辑坐标
    pub size: [f32; 2],
    pub depth: usize,
    pub hidden_descendants: usize, // 当该节点 collapsed=true 时，其下被折叠的后代节点总数
}

#[derive(Debug, Clone)]
pub struct TreeEdge {
    pub from: String,
    pub to: String,
    pub p0: [f32; 2],
    pub c1: [f32; 2],
    pub c2: [f32; 2],
    pub p3: [f32; 2],
}

#[derive(Debug, Clone)]
pub struct CrossEdgeCurve {
    pub link_id: String,
    pub from: String,
    pub to: String,
    pub label: String,
    pub has_note: bool,
    pub p0: [f32; 2],
    pub c1: [f32; 2],
    pub c2: [f32; 2],
    pub p3: [f32; 2],
    pub mid: [f32; 2], // 贝塞尔 t=0.5 处的标签锚点坐标
}

#[derive(Debug, Clone, Default)]
pub struct GraphLayout {
    pub placements: BTreeMap<String, NodePlacement>,
    pub tree_edges: Vec<TreeEdge>,
    pub cross_edges: Vec<CrossEdgeCurve>,
    pub bounds_min: [f32; 2],
    pub bounds_max: [f32; 2],
}

/// 内部可见树节点元数据，用于两阶段（度量和定位）自动布局。
struct VisibleTree {
    node_id: String,
    size: [f32; 2],
    depth: usize,
    hidden_descendants: usize,
    children: Vec<VisibleTree>,
    /// 横向模式下为子树垂直跨度（高度）；纵向模式下为子树水平跨度（宽度）。
    span: f32,
}

/// 根据节点类型返回逻辑尺寸。
#[inline]
fn node_size(node: &GraphNode) -> [f32; 2] {
    match node.kind {
        NodeKind::Topic => TOPIC_SIZE,
        NodeKind::Prompt => PROMPT_SIZE,
    }
}

/// 计算每一深度层的主轴起点（横向模式为列 X 坐标，纵向模式为行 Y 坐标）。
fn compute_depth_offsets(depth_max_primary: &[f32], mode: LayoutMode) -> Vec<f32> {
    let primary_gap = match mode {
        LayoutMode::HorizontalMindMap => H_COL_GAP,
        LayoutMode::VerticalTree => V_ROW_GAP,
    };
    let mut depth_offsets = Vec::with_capacity(depth_max_primary.len());
    let mut cursor = 0.0_f32;
    for max_dim in depth_max_primary {
        depth_offsets.push(cursor);
        cursor += *max_dim + primary_gap;
    }
    depth_offsets
}

/// 第二阶段：依据子树跨度自顶向下放置全部可见根节点，返回节点坐标表与可见父子对。
fn place_visible_roots(
    doc: &GraphDoc,
    visible_roots: &[VisibleTree],
    mode: LayoutMode,
    depth_offsets: &[f32],
) -> (BTreeMap<String, NodePlacement>, Vec<(String, String)>) {
    let mut placements = BTreeMap::new();
    let mut visible_pairs = Vec::new();
    let root_gap = match mode {
        LayoutMode::HorizontalMindMap => H_ROOT_GAP,
        LayoutMode::VerticalTree => V_ROOT_GAP,
    };
    let mut secondary_cursor = 0.0_f32;
    for (idx, root_tree) in visible_roots.iter().enumerate() {
        if idx > 0 {
            secondary_cursor += root_gap;
        }
        place_visible_tree(
            doc,
            root_tree,
            mode,
            secondary_cursor,
            depth_offsets,
            &mut placements,
            &mut visible_pairs,
        );
        secondary_cursor += root_tree.span;
    }
    (placements, visible_pairs)
}

/// 计算整张图谱的自动布局、平滑三次贝塞尔树边、跨枝语义连线与包围盒。
pub fn compute_layout(doc: &GraphDoc, mode: LayoutMode) -> GraphLayout {
    if doc.nodes.is_empty() {
        return GraphLayout::default();
    }

    let roots = collect_roots(doc);
    let mut visited = HashSet::with_capacity(doc.nodes.len());
    let mut depth_max_primary: Vec<f32> = Vec::new();
    let mut visible_roots: Vec<VisibleTree> = Vec::with_capacity(roots.len());

    for root_id in roots {
        if visited.contains(&root_id) {
            continue;
        }
        if let Some(tree) = build_visible_tree(
            doc,
            &root_id,
            0,
            mode,
            &mut visited,
            &mut depth_max_primary,
        ) {
            visible_roots.push(tree);
        }
    }

    let depth_offsets = compute_depth_offsets(&depth_max_primary, mode);
    let (placements, visible_pairs) =
        place_visible_roots(doc, &visible_roots, mode, &depth_offsets);

    let tree_edges: Vec<TreeEdge> = visible_pairs
        .into_iter()
        .filter_map(|(from_id, to_id)| {
            let parent = placements.get(&from_id)?;
            let child = placements.get(&to_id)?;
            Some(build_tree_edge(parent, child, mode))
        })
        .collect();

    let cross_edges = if doc.show_cross_links {
        build_cross_edges(&doc.links, &placements)
    } else {
        Vec::new()
    };

    let (bounds_min, bounds_max) = compute_bounds(&placements, &cross_edges);

    GraphLayout {
        placements,
        tree_edges,
        cross_edges,
        bounds_min,
        bounds_max,
    }
}

fn is_root_node(doc: &GraphDoc, node: &GraphNode) -> bool {
    node.parent_id
        .as_ref()
        .is_none_or(|pid| !doc.nodes.contains_key(pid))
}

/// 确定性地收集所有根节点 ID（优先 `doc.root_id`，其次 `parent_id` 为 `None` 或父节点不存在的节点）。
/// 若整图存在无根环路，则按字典序选取第一个节点兜底，避免节点丢失。
fn collect_roots(doc: &GraphDoc) -> Vec<String> {
    let mut all_ids: Vec<&String> = doc.nodes.keys().collect();
    all_ids.sort();

    let mut roots: Vec<String> = Vec::new();
    let mut seen: HashSet<String> = HashSet::new();

    let candidates = std::iter::once(&doc.root_id)
        .filter(|id| !id.is_empty())
        .chain(all_ids.iter().copied());

    for id in candidates {
        if doc.nodes.get(id).is_some_and(|n| is_root_node(doc, n)) && seen.insert(id.clone()) {
            roots.push(id.clone());
        }
    }

    if roots.is_empty() {
        if let Some(first_id) = all_ids.first() {
            roots.push((*first_id).clone());
        }
    }

    roots
}

/// 第一阶段：构建可见子树，统计折叠隐藏后代总数、每层主轴最大尺寸以及子树副轴跨度。
fn build_visible_tree(
    doc: &GraphDoc,
    node_id: &str,
    depth: usize,
    mode: LayoutMode,
    visited: &mut HashSet<String>,
    depth_max_primary: &mut Vec<f32>,
) -> Option<VisibleTree> {
    let node = doc.nodes.get(node_id)?;
    if !visited.insert(node_id.to_string()) {
        return None;
    }

    let size = node_size(node);
    let primary_dim = match mode {
        LayoutMode::HorizontalMindMap => size[0],
        LayoutMode::VerticalTree => size[1],
    };
    let secondary_dim = match mode {
        LayoutMode::HorizontalMindMap => size[1],
        LayoutMode::VerticalTree => size[0],
    };

    if depth >= depth_max_primary.len() {
        depth_max_primary.resize(depth + 1, 0.0);
    }
    if primary_dim > depth_max_primary[depth] {
        depth_max_primary[depth] = primary_dim;
    }

    if node.collapsed {
        let mut hidden_visited = visited.clone();
        let hidden_descendants = count_descendants(doc, node_id, &mut hidden_visited);
        return Some(VisibleTree {
            node_id: node_id.to_string(),
            size,
            depth,
            hidden_descendants,
            children: Vec::new(),
            span: secondary_dim,
        });
    }

    let sibling_gap = match mode {
        LayoutMode::HorizontalMindMap => H_SIBLING_GAP,
        LayoutMode::VerticalTree => V_SIBLING_GAP,
    };

    let mut children = Vec::new();
    for child_id in &node.children {
        if let Some(child_tree) = build_visible_tree(
            doc,
            child_id,
            depth + 1,
            mode,
            visited,
            depth_max_primary,
        ) {
            children.push(child_tree);
        }
    }

    let span = if children.is_empty() {
        secondary_dim
    } else {
        let children_span: f32 = children.iter().map(|c| c.span).sum::<f32>()
            + sibling_gap * (children.len().saturating_sub(1) as f32);
        secondary_dim.max(children_span)
    };

    Some(VisibleTree {
        node_id: node_id.to_string(),
        size,
        depth,
        hidden_descendants: 0,
        children,
        span,
    })
}

/// 递归统计某节点下方全部有效且不重复的后代节点总数（防环）。
fn count_descendants(
    doc: &GraphDoc,
    node_id: &str,
    visited: &mut HashSet<String>,
) -> usize {
    let Some(node) = doc.nodes.get(node_id) else {
        return 0;
    };
    let mut total = 0usize;
    for child_id in &node.children {
        if !doc.nodes.contains_key(child_id) {
            continue;
        }
        if visited.insert(child_id.clone()) {
            total += 1 + count_descendants(doc, child_id, visited);
        }
    }
    total
}

/// 第二阶段：为可见子树分配逻辑坐标，返回该节点在副轴方向的中心坐标（用于父节点居中对齐）。
fn place_visible_tree(
    doc: &GraphDoc,
    tree: &VisibleTree,
    mode: LayoutMode,
    secondary_start: f32,
    depth_offsets: &[f32],
    placements: &mut BTreeMap<String, NodePlacement>,
    visible_pairs: &mut Vec<(String, String)>,
) -> f32 {
    let primary_coord = depth_offsets.get(tree.depth).copied().unwrap_or(0.0);
    let secondary_dim = match mode {
        LayoutMode::HorizontalMindMap => tree.size[1],
        LayoutMode::VerticalTree => tree.size[0],
    };
    let sibling_gap = match mode {
        LayoutMode::HorizontalMindMap => H_SIBLING_GAP,
        LayoutMode::VerticalTree => V_SIBLING_GAP,
    };

    let auto_secondary_coord = if tree.children.is_empty() {
        secondary_start + (tree.span - secondary_dim) * 0.5
    } else {
        let children_total: f32 = tree.children.iter().map(|c| c.span).sum::<f32>()
            + sibling_gap * (tree.children.len().saturating_sub(1) as f32);
        let mut child_cursor = secondary_start + ((tree.span - children_total) * 0.5).max(0.0);

        let mut first_center = 0.0_f32;
        let mut last_center = 0.0_f32;

        for (idx, child) in tree.children.iter().enumerate() {
            visible_pairs.push((tree.node_id.clone(), child.node_id.clone()));
            let center = place_visible_tree(
                doc,
                child,
                mode,
                child_cursor,
                depth_offsets,
                placements,
                visible_pairs,
            );
            if idx == 0 {
                first_center = center;
            }
            last_center = center;
            child_cursor += child.span + sibling_gap;
        }

        let desired = (first_center + last_center) * 0.5 - secondary_dim * 0.5;
        let max_coord = (secondary_start + tree.span - secondary_dim).max(secondary_start);
        desired.clamp(secondary_start, max_coord)
    };

    let auto_pos = match mode {
        LayoutMode::HorizontalMindMap => [primary_coord, auto_secondary_coord],
        LayoutMode::VerticalTree => [auto_secondary_coord, primary_coord],
    };

    // 若存在手动拖拽覆盖坐标，直接使用覆盖坐标
    let final_pos = doc
        .nodes
        .get(&tree.node_id)
        .and_then(|n| n.pos_override)
        .unwrap_or(auto_pos);

    placements.insert(
        tree.node_id.clone(),
        NodePlacement {
            node_id: tree.node_id.clone(),
            pos: final_pos,
            size: tree.size,
            depth: tree.depth,
            hidden_descendants: tree.hidden_descendants,
        },
    );

    // 返回自动布局下的副轴中心，确保父节点对齐不受单个子节点手动拖拽破坏
    auto_secondary_coord + secondary_dim * 0.5
}

/// 构建平滑三次贝塞尔树边：
/// - 横向模式：父右中 -> 子左中（水平切线）
/// - 纵向模式：父底中 -> 子顶中（垂直切线）
fn build_tree_edge(parent: &NodePlacement, child: &NodePlacement, mode: LayoutMode) -> TreeEdge {
    let (p0, c1, c2, p3) = match mode {
        LayoutMode::HorizontalMindMap => {
            let p0 = [parent.pos[0] + parent.size[0], parent.pos[1] + parent.size[1] * 0.5];
            let p3 = [child.pos[0], child.pos[1] + child.size[1] * 0.5];
            let dx = ((p3[0] - p0[0]).abs() * 0.5).max(H_BEZIER_MIN_TANGENT);
            let c1 = [p0[0] + dx, p0[1]];
            let c2 = [p3[0] - dx, p3[1]];
            (p0, c1, c2, p3)
        }
        LayoutMode::VerticalTree => {
            let p0 = [parent.pos[0] + parent.size[0] * 0.5, parent.pos[1] + parent.size[1]];
            let p3 = [child.pos[0] + child.size[0] * 0.5, child.pos[1]];
            let dy = ((p3[1] - p0[1]).abs() * 0.5).max(V_BEZIER_MIN_TANGENT);
            let c1 = [p0[0], p0[1] + dy];
            let c2 = [p3[0], p3[1] - dy];
            (p0, c1, c2, p3)
        }
    };

    TreeEdge {
        from: parent.node_id.clone(),
        to: child.node_id.clone(),
        p0,
        c1,
        c2,
        p3,
    }
}

/// 构建带法向弧度偏移的跨枝语义连线及精确 `t=0.5` 中点标签锚点。
fn build_cross_edges(
    links: &[CrossLink],
    placements: &BTreeMap<String, NodePlacement>,
) -> Vec<CrossEdgeCurve> {
    let mut curves = Vec::new();
    // 统计无序节点对上已出现的平行连线数量，避免多条连线重叠
    let mut pair_counts: HashMap<(String, String), usize> = HashMap::new();

    for link in links {
        if !link.visible {
            continue;
        }
        let (Some(src), Some(dst)) = (placements.get(&link.from), placements.get(&link.to)) else {
            continue;
        };

        let pair_key = if link.from <= link.to {
            (link.from.clone(), link.to.clone())
        } else {
            (link.to.clone(), link.from.clone())
        };
        let parallel_idx = {
            let count = pair_counts.entry(pair_key).or_insert(0);
            let idx = *count;
            *count += 1;
            idx
        };

        let (p0, c1, c2, p3) = if link.from == link.to {
            // 自环：在节点顶部形成平滑小拱弧
            let top_mid = [src.pos[0] + src.size[0] * 0.5, src.pos[1]];
            let extra = (parallel_idx as f32) * CROSS_PARALLEL_STEP;
            let p0 = [top_mid[0] - 18.0, top_mid[1]];
            let p3 = [top_mid[0] + 18.0, top_mid[1]];
            let c1 = [p0[0] - SELF_LOOP_OFFSET_X, p0[1] - SELF_LOOP_OFFSET_Y - extra];
            let c2 = [p3[0] + SELF_LOOP_OFFSET_X, p3[1] - SELF_LOOP_OFFSET_Y - extra];
            (p0, c1, c2, p3)
        } else {
            let (p0, p3) = pick_cross_anchors(src, dst);
            let vx = p3[0] - p0[0];
            let vy = p3[1] - p0[1];
            let dist = vx.hypot(vy).max(1.0);

            // 单位法向量（垂直于弦方向）
            let nx = -vy / dist;
            let ny = vx / dist;

            // 同对节点有多条连线时交替左右并递增弧度，避免视觉重叠
            let sign = if parallel_idx % 2 == 0 { 1.0_f32 } else { -1.0_f32 };
            let tier = (parallel_idx / 2) as f32;
            let base_arc = (dist * CROSS_ARC_RATIO).clamp(CROSS_ARC_MIN, CROSS_ARC_MAX);
            let arc = sign * (base_arc + tier * CROSS_PARALLEL_STEP);

            let c1 = [p0[0] + vx * 0.28 + nx * arc, p0[1] + vy * 0.28 + ny * arc];
            let c2 = [p0[0] + vx * 0.72 + nx * arc, p0[1] + vy * 0.72 + ny * arc];
            (p0, c1, c2, p3)
        };

        let mid = cubic_bezier_midpoint(p0, c1, c2, p3);

        curves.push(CrossEdgeCurve {
            link_id: link.id.clone(),
            from: link.from.clone(),
            to: link.to.clone(),
            label: link.label.clone(),
            has_note: link.note_path.is_some(),
            p0,
            c1,
            c2,
            p3,
            mid,
        });
    }

    curves
}

/// 根据两个节点中心的相对方位选择干净的边缘锚点（避免曲线穿过节点文字区域）。
fn pick_cross_anchors(src: &NodePlacement, dst: &NodePlacement) -> ([f32; 2], [f32; 2]) {
    let sc = [src.pos[0] + src.size[0] * 0.5, src.pos[1] + src.size[1] * 0.5];
    let dc = [dst.pos[0] + dst.size[0] * 0.5, dst.pos[1] + dst.size[1] * 0.5];
    let (dx, dy) = (dc[0] - sc[0], dc[1] - sc[1]);

    if dx.abs() >= dy.abs() {
        if dx >= 0.0 {
            ([src.pos[0] + src.size[0], sc[1]], [dst.pos[0], dc[1]])
        } else {
            ([src.pos[0], sc[1]], [dst.pos[0] + dst.size[0], dc[1]])
        }
    } else if dy >= 0.0 {
        ([sc[0], src.pos[1] + src.size[1]], [dc[0], dst.pos[1]])
    } else {
        ([sc[0], src.pos[1]], [dc[0], dst.pos[1] + dst.size[1]])
    }
}

/// 三次贝塞尔曲线在 `t = 0.5` 处的精确中点：
/// `B(0.5) = 0.125 * p0 + 0.375 * c1 + 0.375 * c2 + 0.125 * p3`。
#[inline]
fn cubic_bezier_midpoint(p0: [f32; 2], c1: [f32; 2], c2: [f32; 2], p3: [f32; 2]) -> [f32; 2] {
    [
        0.125 * p0[0] + 0.375 * c1[0] + 0.375 * c2[0] + 0.125 * p3[0],
        0.125 * p0[1] + 0.375 * c1[1] + 0.375 * c2[1] + 0.125 * p3[1],
    ]
}

/// 计算全部可见节点与跨枝连线中点的逻辑坐标包围盒。
fn compute_bounds(
    placements: &BTreeMap<String, NodePlacement>,
    cross_edges: &[CrossEdgeCurve],
) -> ([f32; 2], [f32; 2]) {
    if placements.is_empty() {
        return ([0.0, 0.0], [0.0, 0.0]);
    }

    let mut min_x = f32::INFINITY;
    let mut min_y = f32::INFINITY;
    let mut max_x = f32::NEG_INFINITY;
    let mut max_y = f32::NEG_INFINITY;

    for p in placements.values() {
        min_x = min_x.min(p.pos[0]);
        min_y = min_y.min(p.pos[1]);
        max_x = max_x.max(p.pos[0] + p.size[0]);
        max_y = max_y.max(p.pos[1] + p.size[1]);
    }

    for edge in cross_edges {
        min_x = min_x.min(edge.mid[0]);
        min_y = min_y.min(edge.mid[1]);
        max_x = max_x.max(edge.mid[0]);
        max_y = max_y.max(edge.mid[1]);
    }

    ([min_x, min_y], [max_x, max_y])
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::model::HarnessKind;

    fn make_doc(show_cross_links: bool) -> GraphDoc {
        GraphDoc {
            schema_version: 1,
            session_id: "test-session".to_string(),
            harness: HarnessKind::Antigravity,
            source_path: String::new(),
            root_id: "root".to_string(),
            active_topic_id: "root".to_string(),
            show_cross_links,
            nodes: BTreeMap::new(),
            links: Vec::new(),
        }
    }

    fn add_node(
        doc: &mut GraphDoc,
        id: &str,
        kind: NodeKind,
        parent_id: Option<&str>,
        collapsed: bool,
        pos_override: Option<[f32; 2]>,
    ) {
        let node = GraphNode {
            id: id.to_string(),
            kind,
            title: id.to_string(),
            turn_index: matches!(kind, NodeKind::Prompt).then_some(1),
            timestamp_bj: "2026-12-07 17:50:00".to_string(),
            byte_offset: 0,
            byte_len: 0,
            parent_id: parent_id.map(str::to_string),
            children: Vec::new(),
            collapsed,
            pos_override,
        };
        doc.nodes.insert(id.to_string(), node);
        if let Some(pid) = parent_id {
            if let Some(parent) = doc.nodes.get_mut(pid) {
                parent.children.push(id.to_string());
            }
        }
    }

    fn build_sample_multi_branch_doc(show_cross_links: bool) -> GraphDoc {
        let mut doc = make_doc(show_cross_links);
        add_node(&mut doc, "root", NodeKind::Topic, None, false, None);
        add_node(&mut doc, "t1", NodeKind::Topic, Some("root"), false, None);
        add_node(&mut doc, "t2", NodeKind::Topic, Some("root"), false, None);
        add_node(&mut doc, "p1", NodeKind::Prompt, Some("root"), false, None);

        add_node(&mut doc, "p11", NodeKind::Prompt, Some("t1"), false, None);
        add_node(&mut doc, "p12", NodeKind::Prompt, Some("t1"), false, None);
        add_node(&mut doc, "t13", NodeKind::Topic, Some("t1"), false, None);
        add_node(&mut doc, "p131", NodeKind::Prompt, Some("t13"), false, None);

        add_node(&mut doc, "p21", NodeKind::Prompt, Some("t2"), false, None);
        add_node(&mut doc, "p22", NodeKind::Prompt, Some("t2"), false, None);

        doc.links.push(CrossLink {
            id: "e1".to_string(),
            from: "p11".to_string(),
            to: "p22".to_string(),
            label: "引理依赖".to_string(),
            visible: true,
            note_path: None,
        });
        doc.links.push(CrossLink {
            id: "e2".to_string(),
            from: "p12".to_string(),
            to: "p21".to_string(),
            label: "隐藏边".to_string(),
            visible: false,
            note_path: None,
        });
        doc
    }

    fn assert_no_overlap(layout: &GraphLayout) {
        let items: Vec<&NodePlacement> = layout.placements.values().collect();
        for i in 0..items.len() {
            for j in (i + 1)..items.len() {
                let a = items[i];
                let b = items[j];
                let overlap_x =
                    a.pos[0] < b.pos[0] + b.size[0] && b.pos[0] < a.pos[0] + a.size[0];
                let overlap_y =
                    a.pos[1] < b.pos[1] + b.size[1] && b.pos[1] < a.pos[1] + a.size[1];
                assert!(
                    !(overlap_x && overlap_y),
                    "节点重叠: {} ({:?}, {:?}) 与 {} ({:?}, {:?})",
                    a.node_id,
                    a.pos,
                    a.size,
                    b.node_id,
                    b.pos,
                    b.size
                );
            }
        }
    }

    #[test]
    fn test_empty_graph_layout() {
        let doc = make_doc(true);
        let layout = compute_layout(&doc, LayoutMode::HorizontalMindMap);
        assert!(layout.placements.is_empty());
        assert!(layout.tree_edges.is_empty());
        assert!(layout.cross_edges.is_empty());
        assert_eq!(layout.bounds_min, [0.0, 0.0]);
        assert_eq!(layout.bounds_max, [0.0, 0.0]);
    }

    #[test]
    fn test_horizontal_mindmap_no_overlap_and_bezier() {
        let doc = build_sample_multi_branch_doc(true);
        let layout = compute_layout(&doc, LayoutMode::HorizontalMindMap);

        assert_eq!(layout.placements.len(), doc.nodes.len());
        assert_eq!(layout.tree_edges.len(), doc.nodes.len() - 1);
        assert_no_overlap(&layout);

        // 校验节点尺寸契约
        assert_eq!(layout.placements["root"].size, [220.0, 44.0]);
        assert_eq!(layout.placements["p1"].size, [280.0, 48.0]);

        // 校验列间距：depth 1 的 X 至少等于 depth 0 最大宽 (220) + 92
        assert!((layout.placements["t1"].pos[0] - (220.0 + 92.0)).abs() < 1e-3);
        assert!((layout.placements["p1"].pos[0] - (220.0 + 92.0)).abs() < 1e-3);
        // depth 1 包含 Prompt(280)，故 depth 2 的 X 应为 312 + 280 + 92 = 684
        assert!((layout.placements["p11"].pos[0] - (312.0 + 280.0 + 92.0)).abs() < 1e-3);

        // 校验横向树边起止点与水平切线
        let edge = layout
            .tree_edges
            .iter()
            .find(|e| e.from == "root" && e.to == "t1")
            .expect("缺少 root -> t1 树边");
        let root_p = &layout.placements["root"];
        let t1_p = &layout.placements["t1"];
        assert!((edge.p0[0] - (root_p.pos[0] + root_p.size[0])).abs() < 1e-3);
        assert!((edge.p0[1] - (root_p.pos[1] + root_p.size[1] * 0.5)).abs() < 1e-3);
        assert!((edge.p3[0] - t1_p.pos[0]).abs() < 1e-3);
        assert!((edge.p3[1] - (t1_p.pos[1] + t1_p.size[1] * 0.5)).abs() < 1e-3);
        assert!((edge.c1[1] - edge.p0[1]).abs() < 1e-3);
        assert!((edge.c2[1] - edge.p3[1]).abs() < 1e-3);
    }

    #[test]
    fn test_vertical_tree_no_overlap_and_bezier() {
        let doc = build_sample_multi_branch_doc(true);
        let layout = compute_layout(&doc, LayoutMode::VerticalTree);

        assert_eq!(layout.placements.len(), doc.nodes.len());
        assert_eq!(layout.tree_edges.len(), doc.nodes.len() - 1);
        assert_no_overlap(&layout);

        // depth 0 为 Topic(高 44)，行间距 76 -> depth 1 的 Y 应为 120
        assert!((layout.placements["t1"].pos[1] - (44.0 + 76.0)).abs() < 1e-3);
        // depth 1 含 Prompt(高 48)，行间距 76 -> depth 2 的 Y 应为 120 + 48 + 76 = 244
        assert!((layout.placements["p11"].pos[1] - (120.0 + 48.0 + 76.0)).abs() < 1e-3);

        // 校验纵向树边起止点与垂直切线
        let edge = layout
            .tree_edges
            .iter()
            .find(|e| e.from == "root" && e.to == "t2")
            .expect("缺少 root -> t2 树边");
        let root_p = &layout.placements["root"];
        let t2_p = &layout.placements["t2"];
        assert!((edge.p0[0] - (root_p.pos[0] + root_p.size[0] * 0.5)).abs() < 1e-3);
        assert!((edge.p0[1] - (root_p.pos[1] + root_p.size[1])).abs() < 1e-3);
        assert!((edge.p3[0] - (t2_p.pos[0] + t2_p.size[0] * 0.5)).abs() < 1e-3);
        assert!((edge.p3[1] - t2_p.pos[1]).abs() < 1e-3);
        assert!((edge.c1[0] - edge.p0[0]).abs() < 1e-3);
        assert!((edge.c2[0] - edge.p3[0]).abs() < 1e-3);
    }

    #[test]
    fn test_collapsed_subtree_hidden_descendants_count() {
        let mut doc = build_sample_multi_branch_doc(true);
        // 折叠 t1，其下方有 p11, p12, t13, p131 共 4 个后代节点
        doc.nodes.get_mut("t1").unwrap().collapsed = true;

        let layout = compute_layout(&doc, LayoutMode::HorizontalMindMap);
        assert_no_overlap(&layout);

        let t1 = &layout.placements["t1"];
        assert_eq!(t1.hidden_descendants, 4);
        assert!(!layout.placements.contains_key("p11"));
        assert!(!layout.placements.contains_key("p12"));
        assert!(!layout.placements.contains_key("t13"));
        assert!(!layout.placements.contains_key("p131"));

        // 跨枝连线 e1 的起点 p11 已被折叠隐藏，因此 cross_edges 应为空
        assert!(layout.cross_edges.is_empty());
        // 未折叠节点 hidden_descendants 应为 0
        assert_eq!(layout.placements["t2"].hidden_descendants, 0);
    }

    #[test]
    fn test_cross_links_hidden_when_disabled_and_valid_midpoint_when_enabled() {
        let doc_hidden = build_sample_multi_branch_doc(false);
        let layout_hidden = compute_layout(&doc_hidden, LayoutMode::HorizontalMindMap);
        assert!(layout_hidden.cross_edges.is_empty());

        let doc_shown = build_sample_multi_branch_doc(true);
        let layout_shown = compute_layout(&doc_shown, LayoutMode::HorizontalMindMap);
        // e1 可见，e2 的 link.visible=false 被过滤
        assert_eq!(layout_shown.cross_edges.len(), 1);
        let curve = &layout_shown.cross_edges[0];
        assert_eq!(curve.link_id, "e1");
        assert_eq!(curve.label, "引理依赖");

        // 精确校验 t=0.5 中点公式
        let expected_mid = [
            0.125 * curve.p0[0] + 0.375 * curve.c1[0] + 0.375 * curve.c2[0] + 0.125 * curve.p3[0],
            0.125 * curve.p0[1] + 0.375 * curve.c1[1] + 0.375 * curve.c2[1] + 0.125 * curve.p3[1],
        ];
        assert!((curve.mid[0] - expected_mid[0]).abs() < 1e-3);
        assert!((curve.mid[1] - expected_mid[1]).abs() < 1e-3);

        // 确认曲线中点相对直线弦中点存在法向偏移（不与直线重合）
        let chord_mid = [
            (curve.p0[0] + curve.p3[0]) * 0.5,
            (curve.p0[1] + curve.p3[1]) * 0.5,
        ];
        let deviation = (curve.mid[0] - chord_mid[0]).hypot(curve.mid[1] - chord_mid[1]);
        assert!(deviation >= 20.0, "跨枝贝塞尔弧度偏移不足: {deviation}");
    }

    #[test]
    fn test_pos_override_respected_and_edges_follow() {
        let mut doc = make_doc(false);
        add_node(&mut doc, "root", NodeKind::Topic, None, false, None);
        add_node(
            &mut doc,
            "p_dragged",
            NodeKind::Prompt,
            Some("root"),
            false,
            Some([640.0, 220.0]),
        );

        let layout = compute_layout(&doc, LayoutMode::HorizontalMindMap);
        let dragged = &layout.placements["p_dragged"];
        assert_eq!(dragged.pos, [640.0, 220.0]);

        let edge = &layout.tree_edges[0];
        assert!((edge.p3[0] - 640.0).abs() < 1e-3);
        assert!((edge.p3[1] - (220.0 + 48.0 * 0.5)).abs() < 1e-3);
        assert!(layout.bounds_max[0] >= 640.0 + 280.0);
        assert!(layout.bounds_max[1] >= 220.0 + 48.0);
    }
}
