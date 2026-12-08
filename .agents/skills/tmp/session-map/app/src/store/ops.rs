use std::collections::{HashSet, VecDeque};

use crate::model::{
    AgentProposal, CrossLink, GraphDoc, GraphNode, NodeKind, ProposalOp, TurnSummary,
};
use crate::store::now_bj_string;

const MAX_UNDO_CAPACITY: usize = 64;

fn next_prefixed_id<F>(prefix: &str, mut exists: F) -> String
where
    F: FnMut(&str) -> bool,
{
    let mut n: usize = 1;
    loop {
        let candidate = format!("{prefix}{n}");
        if !exists(&candidate) {
            return candidate;
        }
        n += 1;
    }
}

fn find_prompt_node_id_by_turn(doc: &GraphDoc, turn_index: usize) -> Option<String> {
    let direct_id = format!("p_{turn_index}");
    if let Some(node) = doc.nodes.get(&direct_id) {
        if node.turn_index == Some(turn_index) {
            return Some(direct_id);
        }
    }
    doc.nodes
        .iter()
        .find(|(_, node)| node.turn_index == Some(turn_index))
        .map(|(id, _)| id.clone())
}

fn is_descendant_or_self(doc: &GraphDoc, ancestor_id: &str, candidate_id: &str) -> bool {
    if ancestor_id == candidate_id {
        return true;
    }

    // 1. Walk upward from candidate via parent_id
    let mut visited_up = HashSet::new();
    let mut curr = Some(candidate_id);
    while let Some(id) = curr {
        if !visited_up.insert(id) {
            break;
        }
        if id == ancestor_id {
            return true;
        }
        curr = doc.nodes.get(id).and_then(|n| n.parent_id.as_deref());
    }

    // 2. Walk downward from ancestor via children (defensive check)
    let mut visited_down = HashSet::new();
    let mut stack = vec![ancestor_id];
    while let Some(id) = stack.pop() {
        if !visited_down.insert(id) {
            continue;
        }
        if id == candidate_id {
            return true;
        }
        if let Some(node) = doc.nodes.get(id) {
            for child in &node.children {
                stack.push(child.as_str());
            }
        }
    }

    false
}

pub fn ingest_new_turns(doc: &mut GraphDoc, turns: &[TurnSummary]) -> usize {
    let target_parent_id = if doc.nodes.contains_key(&doc.active_topic_id) {
        doc.active_topic_id.clone()
    } else {
        doc.root_id.clone()
    };

    let mut added = 0;

    for turn in turns {
        if let Some(existing_id) = find_prompt_node_id_by_turn(doc, turn.turn_index) {
            if let Some(node) = doc.nodes.get_mut(&existing_id) {
                node.byte_offset = turn.byte_offset;
                node.byte_len = turn.byte_len;
                if node.title.trim().is_empty() && !turn.first_line.is_empty() {
                    node.title = turn.first_line.clone();
                }
                if !turn.timestamp_bj.is_empty() {
                    node.timestamp_bj = turn.timestamp_bj.clone();
                }
            }
            continue;
        }

        let node_id = format!("p_{}", turn.turn_index);
        let node = GraphNode {
            id: node_id.clone(),
            kind: NodeKind::Prompt,
            title: turn.first_line.clone(),
            turn_index: Some(turn.turn_index),
            timestamp_bj: turn.timestamp_bj.clone(),
            byte_offset: turn.byte_offset,
            byte_len: turn.byte_len,
            parent_id: Some(target_parent_id.clone()),
            children: Vec::new(),
            collapsed: false,
            pos_override: None,
        };

        doc.nodes.insert(node_id.clone(), node);
        if let Some(parent) = doc.nodes.get_mut(&target_parent_id) {
            if !parent.children.iter().any(|c| c == &node_id) {
                parent.children.push(node_id);
            }
        }
        added += 1;
    }

    added
}

pub fn create_topic(doc: &mut GraphDoc, parent_id: &str, title: &str) -> Result<String, String> {
    if !doc.nodes.contains_key(parent_id) {
        return Err(format!("父节点不存在: {parent_id}"));
    }

    let trimmed = title.trim();
    if trimmed.is_empty() {
        return Err("主题标题不能为空".to_string());
    }

    let new_id = next_prefixed_id("t_", |id| doc.nodes.contains_key(id));
    let node = GraphNode {
        id: new_id.clone(),
        kind: NodeKind::Topic,
        title: trimmed.to_string(),
        turn_index: None,
        timestamp_bj: now_bj_string(),
        byte_offset: 0,
        byte_len: 0,
        parent_id: Some(parent_id.to_string()),
        children: Vec::new(),
        collapsed: false,
        pos_override: None,
    };

    doc.nodes.insert(new_id.clone(), node);
    if let Some(parent) = doc.nodes.get_mut(parent_id) {
        parent.children.push(new_id.clone());
        parent.collapsed = false;
    }

    Ok(new_id)
}

pub fn rename_node(doc: &mut GraphDoc, node_id: &str, new_title: &str) -> Result<(), String> {
    let trimmed = new_title.trim();
    if trimmed.is_empty() {
        return Err("节点标题不能为空".to_string());
    }

    let node = doc
        .nodes
        .get_mut(node_id)
        .ok_or_else(|| format!("节点不存在: {node_id}"))?;
    node.title = trimmed.to_string();
    Ok(())
}

pub fn move_node(doc: &mut GraphDoc, node_id: &str, new_parent_id: &str) -> Result<(), String> {
    if node_id == doc.root_id {
        return Err("不能移动根节点".to_string());
    }
    if !doc.nodes.contains_key(node_id) {
        return Err(format!("待移动节点不存在: {node_id}"));
    }
    if !doc.nodes.contains_key(new_parent_id) {
        return Err(format!("目标父节点不存在: {new_parent_id}"));
    }
    if is_descendant_or_self(doc, node_id, new_parent_id) {
        return Err(format!(
            "禁止移动：目标父节点 {new_parent_id} 是 {node_id} 自身或其后代，会形成环"
        ));
    }

    let old_parent_id = doc.nodes[node_id].parent_id.clone();
    if old_parent_id.as_deref() == Some(new_parent_id) {
        if let Some(new_parent) = doc.nodes.get_mut(new_parent_id) {
            if !new_parent.children.iter().any(|c| c == node_id) {
                new_parent.children.push(node_id.to_string());
            }
        }
        return Ok(());
    }

    if let Some(old_pid) = old_parent_id {
        if let Some(old_parent) = doc.nodes.get_mut(&old_pid) {
            old_parent.children.retain(|c| c != node_id);
        }
    }

    if let Some(node) = doc.nodes.get_mut(node_id) {
        node.parent_id = Some(new_parent_id.to_string());
    }

    if let Some(new_parent) = doc.nodes.get_mut(new_parent_id) {
        if !new_parent.children.iter().any(|c| c == node_id) {
            new_parent.children.push(node_id.to_string());
        }
        new_parent.collapsed = false;
    }

    Ok(())
}

pub fn toggle_collapse(doc: &mut GraphDoc, node_id: &str) -> Result<bool, String> {
    let node = doc
        .nodes
        .get_mut(node_id)
        .ok_or_else(|| format!("节点不存在: {node_id}"))?;
    node.collapsed = !node.collapsed;
    Ok(node.collapsed)
}

/// 保持根节点展开，并将根节点下的所有直接一级 `Topic` 子节点折叠。
/// 返回是否有任意节点的 `collapsed` 状态发生变化。
pub fn collapse_to_top_level(doc: &mut GraphDoc) -> bool {
    let mut changed = false;
    let top_children = if let Some(root) = doc.nodes.get_mut(&doc.root_id) {
        if root.collapsed {
            root.collapsed = false;
            changed = true;
        }
        root.children.clone()
    } else {
        return false;
    };

    for child_id in top_children {
        if let Some(child) = doc.nodes.get_mut(&child_id) {
            if child.kind == NodeKind::Topic && !child.collapsed {
                child.collapsed = true;
                changed = true;
            }
        }
    }

    changed
}

pub fn set_active_topic(doc: &mut GraphDoc, node_id: &str) -> Result<(), String> {
    if !doc.nodes.contains_key(node_id) {
        return Err(format!("节点不存在: {node_id}"));
    }
    doc.active_topic_id = node_id.to_string();
    Ok(())
}

pub fn delete_topic_promote_children(doc: &mut GraphDoc, node_id: &str) -> Result<(), String> {
    if node_id == doc.root_id {
        return Err("不能删除根节点".to_string());
    }

    let (kind, raw_parent_id, promoted_children) = {
        let node = doc
            .nodes
            .get(node_id)
            .ok_or_else(|| format!("节点不存在: {node_id}"))?;
        (node.kind, node.parent_id.clone(), node.children.clone())
    };

    if kind != NodeKind::Topic {
        return Err(format!("不能删除对话轮次节点: {node_id}"));
    }

    let parent_id = raw_parent_id
        .filter(|pid| doc.nodes.contains_key(pid))
        .unwrap_or_else(|| doc.root_id.clone());

    for child_id in &promoted_children {
        if let Some(child) = doc.nodes.get_mut(child_id) {
            child.parent_id = Some(parent_id.clone());
        }
    }

    if let Some(parent) = doc.nodes.get_mut(&parent_id) {
        if let Some(pos) = parent.children.iter().position(|c| c == node_id) {
            parent.children.remove(pos);
            for (offset, child_id) in promoted_children.iter().enumerate() {
                if !parent.children.iter().any(|c| c == child_id) {
                    parent.children.insert(pos + offset, child_id.clone());
                }
            }
        } else {
            for child_id in &promoted_children {
                if !parent.children.iter().any(|c| c == child_id) {
                    parent.children.push(child_id.clone());
                }
            }
        }
    }

    doc.nodes.remove(node_id);
    doc.links
        .retain(|link| link.from != node_id && link.to != node_id);

    if doc.active_topic_id == node_id {
        doc.active_topic_id = parent_id;
    }

    Ok(())
}

pub fn add_cross_link(
    doc: &mut GraphDoc,
    from: &str,
    to: &str,
    label: &str,
) -> Result<String, String> {
    if from == to {
        return Err("不能建立指向自身的跨枝连线".to_string());
    }
    if !doc.nodes.contains_key(from) {
        return Err(format!("连线源节点不存在: {from}"));
    }
    if !doc.nodes.contains_key(to) {
        return Err(format!("连线目标节点不存在: {to}"));
    }
    if doc.links.iter().any(|l| l.from == from && l.to == to) {
        return Err(format!("已存在重复连线: {from} -> {to}"));
    }

    let link_id = next_prefixed_id("e_", |id| doc.links.iter().any(|l| l.id == id));
    doc.links.push(CrossLink {
        id: link_id.clone(),
        from: from.to_string(),
        to: to.to_string(),
        label: label.trim().to_string(),
        visible: true,
        note_path: None,
    });

    Ok(link_id)
}

pub fn remove_cross_link(doc: &mut GraphDoc, link_id: &str) -> bool {
    let before = doc.links.len();
    doc.links.retain(|l| l.id != link_id);
    doc.links.len() < before
}

pub fn set_link_note_path(
    doc: &mut GraphDoc,
    link_id: &str,
    note_path: Option<String>,
) -> bool {
    let Some(link) = doc.links.iter_mut().find(|l| l.id == link_id) else {
        return false;
    };
    if link.note_path == note_path {
        return false;
    }
    link.note_path = note_path;
    true
}

pub fn apply_proposal(doc: &mut GraphDoc, proposal: &AgentProposal) -> Result<(), String> {
    let mut draft = doc.clone();

    match &proposal.op {
        ProposalOp::CreateTopicAndGroup {
            parent_id,
            title,
            node_ids,
        } => {
            let new_topic_id = create_topic(&mut draft, parent_id, title)?;
            for nid in node_ids {
                move_node(&mut draft, nid, &new_topic_id)?;
            }
            if parent_id == &draft.root_id {
                if let Some(topic) = draft.nodes.get_mut(&new_topic_id) {
                    topic.collapsed = true;
                }
            }
        }
        ProposalOp::MoveNodes {
            target_parent_id,
            node_ids,
        } => {
            for nid in node_ids {
                move_node(&mut draft, nid, target_parent_id)?;
            }
        }
        ProposalOp::AddLink { from, to, label } => {
            add_cross_link(&mut draft, from, to, label)?;
        }
        ProposalOp::RenameTopic { node_id, new_title } => {
            rename_node(&mut draft, node_id, new_title)?;
        }
    }

    *doc = draft;
    Ok(())
}

#[derive(Debug, Default)]
pub struct UndoStack {
    undo_stack: VecDeque<GraphDoc>,
    redo_stack: VecDeque<GraphDoc>,
}

impl UndoStack {
    pub fn push(&mut self, snapshot: GraphDoc) {
        if self.undo_stack.len() >= MAX_UNDO_CAPACITY {
            self.undo_stack.pop_front();
        }
        self.undo_stack.push_back(snapshot);
        self.redo_stack.clear();
    }

    pub fn undo(&mut self, current: GraphDoc) -> Option<GraphDoc> {
        let prev = self.undo_stack.pop_back()?;
        if self.redo_stack.len() >= MAX_UNDO_CAPACITY {
            self.redo_stack.pop_front();
        }
        self.redo_stack.push_back(current);
        Some(prev)
    }

    pub fn redo(&mut self, current: GraphDoc) -> Option<GraphDoc> {
        let next = self.redo_stack.pop_back()?;
        if self.undo_stack.len() >= MAX_UNDO_CAPACITY {
            self.undo_stack.pop_front();
        }
        self.undo_stack.push_back(current);
        Some(next)
    }

    pub fn can_undo(&self) -> bool {
        !self.undo_stack.is_empty()
    }

    pub fn can_redo(&self) -> bool {
        !self.redo_stack.is_empty()
    }
}

#[cfg(test)]
mod tests {
    use std::path::PathBuf;

    use super::*;
    use crate::model::{HarnessKind, SessionInfo};
    use crate::store::GraphStore;

    fn sample_doc() -> GraphDoc {
        let session = SessionInfo {
            session_id: "sess-ops-test".to_string(),
            harness: HarnessKind::Antigravity,
            title: "Ops Test".to_string(),
            source_path: PathBuf::from("/tmp/fake.jsonl"),
            map_dir: PathBuf::from("/tmp/fake_map"),
        };
        GraphStore::new_empty_doc(&session)
    }

    fn turn(idx: usize, line: &str, len: u64) -> TurnSummary {
        TurnSummary {
            turn_index: idx,
            first_line: line.to_string(),
            timestamp_bj: "2026-12-07 18:00:00".to_string(),
            byte_offset: (idx as u64) * 1000,
            byte_len: len,
        }
    }

    #[test]
    fn test_create_rename_and_collapse_topic() {
        let mut doc = sample_doc();
        toggle_collapse(&mut doc, "t_root").expect("折叠根节点");
        assert!(doc.nodes["t_root"].collapsed);

        let t1 = create_topic(&mut doc, "t_root", "收敛性分析").expect("创建主题");
        assert_eq!(t1, "t_1");
        assert!(!doc.nodes["t_root"].collapsed, "新建子节点应自动展开父节点");
        assert_eq!(doc.nodes["t_root"].children, vec!["t_1"]);

        rename_node(&mut doc, &t1, "收敛界证明").expect("重命名主题");
        assert_eq!(doc.nodes[&t1].title, "收敛界证明");
        assert!(rename_node(&mut doc, &t1, "   ").is_err());

        let collapsed = toggle_collapse(&mut doc, &t1).expect("切换折叠");
        assert!(collapsed);
        let collapsed_again = toggle_collapse(&mut doc, &t1).expect("再次切换折叠");
        assert!(!collapsed_again);
    }

    #[test]
    fn test_move_node_cycle_prevention() {
        let mut doc = sample_doc();
        let t1 = create_topic(&mut doc, "t_root", "分支A").unwrap();
        let t2 = create_topic(&mut doc, &t1, "子分支A1").unwrap();
        let t3 = create_topic(&mut doc, &t2, "孙分支A1a").unwrap();

        // Forbid moving root
        assert!(move_node(&mut doc, "t_root", &t1).is_err());
        // Forbid moving into self
        assert!(move_node(&mut doc, &t1, &t1).is_err());
        // Forbid moving into direct child or deeper descendant
        assert!(move_node(&mut doc, &t1, &t2).is_err());
        assert!(move_node(&mut doc, &t1, &t3).is_err());

        // Valid move: promote t3 directly under t_root
        move_node(&mut doc, &t3, "t_root").expect("合法移动成功");
        assert_eq!(doc.nodes[&t3].parent_id.as_deref(), Some("t_root"));
        assert!(!doc.nodes[&t2].children.contains(&t3));
        assert!(doc.nodes["t_root"].children.contains(&t3));
    }

    #[test]
    fn test_delete_topic_promotes_children_and_cleans_links() {
        let mut doc = sample_doc();
        let t1 = create_topic(&mut doc, "t_root", "临时主题").unwrap();
        set_active_topic(&mut doc, &t1).unwrap();
        ingest_new_turns(&mut doc, &[turn(1, "第一问", 200), turn(2, "第二问", 300)]);
        let t2 = create_topic(&mut doc, &t1, "嵌套子主题").unwrap();

        add_cross_link(&mut doc, &t1, "p_2", "待清理连线").unwrap();
        add_cross_link(&mut doc, "p_1", &t2, "保留连线").unwrap();

        // Forbid deleting root or prompt
        assert!(delete_topic_promote_children(&mut doc, "t_root").is_err());
        assert!(delete_topic_promote_children(&mut doc, "p_1").is_err());

        delete_topic_promote_children(&mut doc, &t1).expect("删除主题并无损提升子节点");
        assert!(!doc.nodes.contains_key(&t1));
        assert_eq!(doc.active_topic_id, "t_root");
        assert_eq!(doc.nodes["t_root"].children, vec!["p_1", "p_2", "t_2"]);
        assert_eq!(doc.nodes["p_1"].parent_id.as_deref(), Some("t_root"));
        assert_eq!(doc.nodes["p_2"].parent_id.as_deref(), Some("t_root"));
        assert_eq!(doc.nodes["t_2"].parent_id.as_deref(), Some("t_root"));

        // Only link referencing deleted t1 is removed
        assert_eq!(doc.links.len(), 1);
        assert_eq!(doc.links[0].label, "保留连线");
    }

    #[test]
    fn test_ingest_new_turns_dedup_and_fallback() {
        let mut doc = sample_doc();
        let added = ingest_new_turns(
            &mut doc,
            &[turn(1, "初始问题", 100), turn(2, "第二轮", 200)],
        );
        assert_eq!(added, 2);
        assert_eq!(doc.nodes["t_root"].children, vec!["p_1", "p_2"]);

        // Re-ingesting turn 2 updates byte_len in place while preserving existing non-empty title
        // (so user-renamed prompt titles are never overwritten).
        rename_node(&mut doc, "p_2", "用户自定义标题").expect("重命名 Prompt 节点");
        let added_again = ingest_new_turns(
            &mut doc,
            &[turn(2, "第二轮（已更新）", 450), turn(3, "第三轮", 300)],
        );
        assert_eq!(added_again, 1);
        assert_eq!(doc.nodes["p_2"].byte_len, 450);
        assert_eq!(doc.nodes["p_2"].title, "用户自定义标题");

        // When an existing prompt node has an empty title, re-ingest fills it from first_line
        doc.nodes.get_mut("p_1").unwrap().title = "   ".to_string();
        let added_fill = ingest_new_turns(&mut doc, &[turn(1, "补全的标题", 180)]);
        assert_eq!(added_fill, 0);
        assert_eq!(doc.nodes["p_1"].title, "补全的标题");

        // Prompt node can also be set as active_topic_id (first-class node)
        set_active_topic(&mut doc, "p_2").expect("Prompt 节点可作为激活父节点");
        let added_under_prompt = ingest_new_turns(&mut doc, &[turn(4, "挂在p2下的追问", 120)]);
        assert_eq!(added_under_prompt, 1);
        assert_eq!(doc.nodes["p_4"].parent_id.as_deref(), Some("p_2"));

        // Invalid active_topic_id falls back to root_id
        doc.active_topic_id = "non_existent".to_string();
        let added_fallback = ingest_new_turns(&mut doc, &[turn(5, "回退到根节点", 150)]);
        assert_eq!(added_fallback, 1);
        assert_eq!(doc.nodes["p_5"].parent_id.as_deref(), Some("t_root"));
    }

    #[test]
    fn test_apply_all_four_agent_proposals() {
        let mut doc = sample_doc();
        ingest_new_turns(
            &mut doc,
            &[
                turn(1, "定义正则化目标", 100),
                turn(2, "构造耦合测度", 120),
                turn(3, "补充反例", 140),
            ],
        );

        // 1. CreateTopicAndGroup
        let p1 = AgentProposal {
            id: "ap_1".to_string(),
            summary: "归类 p1, p2".to_string(),
            created_at: "2026-12-07 18:05:00".to_string(),
            op: ProposalOp::CreateTopicAndGroup {
                parent_id: "t_root".to_string(),
                title: "OT 推导".to_string(),
                node_ids: vec!["p_1".to_string(), "p_2".to_string()],
            },
        };
        apply_proposal(&mut doc, &p1).expect("采纳 CreateTopicAndGroup");
        assert!(doc.nodes.contains_key("t_1"));
        assert_eq!(doc.nodes["t_1"].children, vec!["p_1", "p_2"]);

        // 2. MoveNodes
        let p2 = AgentProposal {
            id: "ap_2".to_string(),
            summary: "移动 p3 到 t_1".to_string(),
            created_at: "2026-12-07 18:06:00".to_string(),
            op: ProposalOp::MoveNodes {
                target_parent_id: "t_1".to_string(),
                node_ids: vec!["p_3".to_string()],
            },
        };
        apply_proposal(&mut doc, &p2).expect("采纳 MoveNodes");
        assert_eq!(doc.nodes["p_3"].parent_id.as_deref(), Some("t_1"));

        // 3. AddLink
        let p3 = AgentProposal {
            id: "ap_3".to_string(),
            summary: "添加反例连线".to_string(),
            created_at: "2026-12-07 18:07:00".to_string(),
            op: ProposalOp::AddLink {
                from: "p_3".to_string(),
                to: "p_1".to_string(),
                label: "反例".to_string(),
            },
        };
        apply_proposal(&mut doc, &p3).expect("采纳 AddLink");
        assert_eq!(doc.links.len(), 1);
        assert_eq!(doc.links[0].label, "反例");

        // 4. RenameTopic
        let p4 = AgentProposal {
            id: "ap_4".to_string(),
            summary: "精炼主题名".to_string(),
            created_at: "2026-12-07 18:08:00".to_string(),
            op: ProposalOp::RenameTopic {
                node_id: "t_1".to_string(),
                new_title: "熵正则化 OT 推导".to_string(),
            },
        };
        apply_proposal(&mut doc, &p4).expect("采纳 RenameTopic");
        assert_eq!(doc.nodes["t_1"].title, "熵正则化 OT 推导");
    }

    #[test]
    fn test_undo_redo_roundtrip_and_capacity_limit() {
        let mut doc = sample_doc();
        let mut stack = UndoStack::default();
        assert!(!stack.can_undo());
        assert!(!stack.can_redo());

        stack.push(doc.clone());
        let t1 = create_topic(&mut doc, "t_root", "第一步").unwrap();
        stack.push(doc.clone());
        rename_node(&mut doc, &t1, "第二步").unwrap();

        assert!(stack.can_undo());
        assert!(!stack.can_redo());

        doc = stack.undo(doc).expect("第一次 undo");
        assert_eq!(doc.nodes[&t1].title, "第一步");
        assert!(stack.can_redo());

        doc = stack.undo(doc).expect("第二次 undo");
        assert!(!doc.nodes.contains_key(&t1));
        assert!(!stack.can_undo());

        doc = stack.redo(doc).expect("第一次 redo");
        assert_eq!(doc.nodes[&t1].title, "第一步");

        // Pushing a new snapshot clears redo stack
        stack.push(doc.clone());
        assert!(!stack.can_redo());

        // Verify capacity cap of 64
        let mut capped = UndoStack::default();
        for i in 0..80 {
            let mut snap = sample_doc();
            snap.nodes.get_mut("t_root").unwrap().title = format!("v{i}");
            capped.push(snap);
        }
        let mut popped = 0;
        let mut cur = sample_doc();
        while capped.can_undo() {
            cur = capped.undo(cur).expect("can_undo 为真时应返回快照");
            popped += 1;
        }
        assert_eq!(popped, MAX_UNDO_CAPACITY);
        assert_eq!(cur.nodes["t_root"].title, "v16");
    }

    #[test]
    fn test_apply_proposal_is_transactional_on_error() {
        let mut doc = sample_doc();
        ingest_new_turns(&mut doc, &[turn(1, "第一轮", 100)]);

        let bad_proposal = AgentProposal {
            id: "ap_bad".to_string(),
            summary: "包含不存在节点的非法提案".to_string(),
            created_at: "2026-12-07 18:09:00".to_string(),
            op: ProposalOp::CreateTopicAndGroup {
                parent_id: "t_root".to_string(),
                title: "不应落盘的主题".to_string(),
                node_ids: vec!["p_1".to_string(), "p_999".to_string()],
            },
        };

        assert!(apply_proposal(&mut doc, &bad_proposal).is_err());
        assert!(!doc.nodes.contains_key("t_1"), "失败提案不得留下半成品主题");
        assert_eq!(doc.nodes["p_1"].parent_id.as_deref(), Some("t_root"));
    }

    #[test]
    fn test_cross_link_add_dedup_and_remove() {
        let mut doc = sample_doc();
        let t1 = create_topic(&mut doc, "t_root", "支线1").unwrap();
        let t2 = create_topic(&mut doc, "t_root", "支线2").unwrap();

        // Forbid self-loop
        assert!(add_cross_link(&mut doc, &t1, &t1, "自环").is_err());

        let e1 = add_cross_link(&mut doc, &t1, &t2, "引理依赖").expect("新增连线");
        assert_eq!(e1, "e_1");

        // Forbid duplicate (from, to)
        assert!(add_cross_link(&mut doc, &t1, &t2, "重复").is_err());
        // Reverse direction is distinct and allowed
        let e2 = add_cross_link(&mut doc, &t2, &t1, "反向验证").expect("反向连线允许");
        assert_eq!(e2, "e_2");

        assert!(remove_cross_link(&mut doc, &e1));
        assert!(!remove_cross_link(&mut doc, &e1));
        assert_eq!(doc.links.len(), 1);
        assert_eq!(doc.links[0].id, e2);
    }

    #[test]
    fn test_collapse_to_top_level() {
        let mut doc = sample_doc();
        let t1 = create_topic(&mut doc, "t_root", "一级主题A").unwrap();
        let t2 = create_topic(&mut doc, "t_root", "一级主题B").unwrap();
        let t1_sub = create_topic(&mut doc, &t1, "二级子主题").unwrap();
        ingest_new_turns(&mut doc, &[turn(1, "挂在根下的轮次", 100)]);

        // 折叠根节点，保持一级主题展开
        doc.nodes.get_mut("t_root").unwrap().collapsed = true;
        assert!(!doc.nodes[&t1].collapsed);
        assert!(!doc.nodes[&t2].collapsed);

        let changed = collapse_to_top_level(&mut doc);
        assert!(changed);
        assert!(!doc.nodes["t_root"].collapsed, "根节点必须保持展开");
        assert!(doc.nodes[&t1].collapsed, "一级主题A应被折叠");
        assert!(doc.nodes[&t2].collapsed, "一级主题B应被折叠");
        assert!(!doc.nodes[&t1_sub].collapsed, "非一级子主题不应被改动");
        assert!(!doc.nodes["p_1"].collapsed, "根下 Prompt 节点不应被折叠");

        // 再次调用应幂等返回 false
        assert!(!collapse_to_top_level(&mut doc));
    }

    #[test]
    fn test_cross_link_legacy_json_compat_without_note_path() {
        let legacy_json = r#"{
            "id": "e_1",
            "from": "p_1",
            "to": "p_2",
            "label": "引理依赖",
            "visible": true
        }"#;
        let link: CrossLink =
            serde_json::from_str(legacy_json).expect("旧版无 note_path 的 CrossLink 应能反序列化");
        assert_eq!(link.id, "e_1");
        assert_eq!(link.from, "p_1");
        assert_eq!(link.to, "p_2");
        assert_eq!(link.label, "引理依赖");
        assert!(link.visible);
        assert_eq!(link.note_path, None);
    }

    #[test]
    fn test_set_link_note_path() {
        let mut doc = sample_doc();
        let t1 = create_topic(&mut doc, "t_root", "支线A").unwrap();
        let t2 = create_topic(&mut doc, "t_root", "支线B").unwrap();
        let link_id = add_cross_link(&mut doc, &t1, &t2, "联系").unwrap();
        assert_eq!(doc.links[0].note_path, None);

        // 设置路径返回 true
        assert!(set_link_note_path(
            &mut doc,
            &link_id,
            Some("links/e_1.md".to_string())
        ));
        assert_eq!(doc.links[0].note_path.as_deref(), Some("links/e_1.md"));

        // 幂等重复设置返回 false
        assert!(!set_link_note_path(
            &mut doc,
            &link_id,
            Some("links/e_1.md".to_string())
        ));

        // 清空路径返回 true
        assert!(set_link_note_path(&mut doc, &link_id, None));
        assert_eq!(doc.links[0].note_path, None);

        // 不存在的 link_id 返回 false
        assert!(!set_link_note_path(
            &mut doc,
            "e_nonexistent",
            Some("links/x.md".to_string())
        ));
    }
}
