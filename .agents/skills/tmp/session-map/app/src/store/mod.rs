pub mod ops;
pub mod ui_state;
pub mod watcher;

use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

use chrono::{Duration, Utc};

use crate::model::{GraphDoc, GraphNode, NodeKind, ProposalQueue, SessionInfo};

pub use ops::{
    add_cross_link, apply_proposal, collapse_to_top_level, create_topic,
    delete_topic_promote_children, ingest_new_turns, move_node, remove_cross_link, rename_node,
    set_active_topic, set_link_note_path, toggle_collapse, UndoStack,
};
pub use ui_state::{
    find_workspace_root, resolve_state_path, ButtonShape, CanvasViewState, ThemeConfig, UiState,
    UiStateStore,
};
pub use watcher::{SessionWatcher, WatchEvent};

const GRAPH_FILE_NAME: &str = "graph.json";
const GRAPH_TMP_NAME: &str = "graph.json.tmp";
const PROPOSALS_FILE_NAME: &str = "agent-proposals.json";
const PROPOSALS_TMP_NAME: &str = "agent-proposals.json.tmp";
const ROOT_NODE_ID: &str = "t_root";
const ROOT_NODE_TITLE: &str = "会话主线";

pub(crate) fn now_bj_string() -> String {
    (Utc::now() + Duration::hours(8))
        .format("%Y-%m-%d %H:%M:%S")
        .to_string()
}

pub struct GraphStore;

impl GraphStore {
    pub fn new_empty_doc(session: &SessionInfo) -> GraphDoc {
        let root_id = ROOT_NODE_ID.to_string();
        let root_node = GraphNode {
            id: root_id.clone(),
            kind: NodeKind::Topic,
            title: ROOT_NODE_TITLE.to_string(),
            turn_index: None,
            timestamp_bj: now_bj_string(),
            byte_offset: 0,
            byte_len: 0,
            parent_id: None,
            children: Vec::new(),
            collapsed: false,
            pos_override: None,
        };

        let mut nodes = BTreeMap::new();
        nodes.insert(root_id.clone(), root_node);

        GraphDoc {
            schema_version: 1,
            session_id: session.session_id.clone(),
            harness: session.harness,
            source_path: session.source_path.to_string_lossy().to_string(),
            root_id: root_id.clone(),
            active_topic_id: root_id,
            show_cross_links: true,
            nodes,
            links: Vec::new(),
        }
    }

    pub fn load_or_init(session: &SessionInfo) -> Result<GraphDoc, String> {
        let path = session.map_dir.join(GRAPH_FILE_NAME);
        if !path.exists() {
            return Ok(Self::new_empty_doc(session));
        }

        let raw = fs::read_to_string(&path)
            .map_err(|e| format!("读取图谱文件失败 ({}): {e}", path.display()))?;
        serde_json::from_str::<GraphDoc>(&raw)
            .map_err(|e| format!("解析图谱 JSON 失败 ({}): {e}", path.display()))
    }

    pub fn save_atomic(map_dir: &Path, doc: &GraphDoc) -> Result<(), String> {
        fs::create_dir_all(map_dir)
            .map_err(|e| format!("创建图谱目录失败 ({}): {e}", map_dir.display()))?;

        let serialized = serde_json::to_string_pretty(doc)
            .map_err(|e| format!("序列化图谱 JSON 失败: {e}"))?;

        let tmp_path = map_dir.join(GRAPH_TMP_NAME);
        let final_path = map_dir.join(GRAPH_FILE_NAME);

        fs::write(&tmp_path, serialized)
            .map_err(|e| format!("写入临时图谱文件失败 ({}): {e}", tmp_path.display()))?;
        fs::rename(&tmp_path, &final_path).map_err(|e| {
            format!(
                "原子替换图谱文件失败 ({} -> {}): {e}",
                tmp_path.display(),
                final_path.display()
            )
        })
    }

    pub fn load_proposals(map_dir: &Path) -> ProposalQueue {
        let path = map_dir.join(PROPOSALS_FILE_NAME);
        fs::read_to_string(&path)
            .ok()
            .and_then(|raw| serde_json::from_str::<ProposalQueue>(&raw).ok())
            .unwrap_or_default()
    }

    pub fn save_proposals(map_dir: &Path, queue: &ProposalQueue) -> Result<(), String> {
        fs::create_dir_all(map_dir)
            .map_err(|e| format!("创建提案目录失败 ({}): {e}", map_dir.display()))?;

        let serialized = serde_json::to_string_pretty(queue)
            .map_err(|e| format!("序列化提案 JSON 失败: {e}"))?;

        let tmp_path = map_dir.join(PROPOSALS_TMP_NAME);
        let final_path = map_dir.join(PROPOSALS_FILE_NAME);

        fs::write(&tmp_path, serialized)
            .map_err(|e| format!("写入临时提案文件失败 ({}): {e}", tmp_path.display()))?;
        fs::rename(&tmp_path, &final_path).map_err(|e| {
            format!(
                "原子替换提案文件失败 ({} -> {}): {e}",
                tmp_path.display(),
                final_path.display()
            )
        })
    }
}

#[cfg(test)]
mod tests {
    use std::path::PathBuf;
    use std::time::{SystemTime, UNIX_EPOCH};

    use super::*;
    use crate::model::{AgentProposal, HarnessKind, ProposalOp, TurnSummary};

    fn make_temp_dir(tag: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        let dir = std::env::temp_dir().join(format!(
            "prompt_graph_store_test_{tag}_{}_{nanos}",
            std::process::id()
        ));
        let _ = fs::create_dir_all(&dir);
        dir
    }

    fn make_session(map_dir: PathBuf) -> SessionInfo {
        SessionInfo {
            session_id: "sess-test-001".to_string(),
            harness: HarnessKind::Antigravity,
            title: "测试会话".to_string(),
            source_path: map_dir.join("transcript_full.jsonl"),
            map_dir,
        }
    }

    #[test]
    fn test_atomic_save_and_reload() {
        let dir = make_temp_dir("atomic_save");
        let session = make_session(dir.clone());

        let mut doc = GraphStore::load_or_init(&session).expect("应初始化空图谱");
        assert_eq!(doc.root_id, "t_root");
        assert_eq!(doc.active_topic_id, "t_root");
        assert!(doc.show_cross_links);
        assert_eq!(doc.nodes["t_root"].title, "会话主线");

        let t1 = create_topic(&mut doc, "t_root", "核心推导").expect("新建主题成功");
        set_active_topic(&mut doc, &t1).expect("设置激活主题成功");
        ingest_new_turns(
            &mut doc,
            &[TurnSummary {
                turn_index: 1,
                first_line: "推导熵正则化界".to_string(),
                timestamp_bj: "2026-12-07 18:00:00".to_string(),
                byte_offset: 0,
                byte_len: 512,
            }],
        );
        add_cross_link(&mut doc, "p_1", "t_root", "回溯主线").expect("添加连线成功");

        GraphStore::save_atomic(&session.map_dir, &doc).expect("原子保存成功");
        assert!(!session.map_dir.join(GRAPH_TMP_NAME).exists());
        assert!(session.map_dir.join(GRAPH_FILE_NAME).exists());

        let reloaded = GraphStore::load_or_init(&session).expect("重新加载成功");
        assert_eq!(reloaded.session_id, doc.session_id);
        assert_eq!(reloaded.active_topic_id, t1);
        assert_eq!(reloaded.nodes.len(), 3);
        assert_eq!(reloaded.nodes["p_1"].title, "推导熵正则化界");
        assert_eq!(reloaded.links.len(), 1);
        assert_eq!(reloaded.links[0].label, "回溯主线");

        // Proposals save & load roundtrip + corrupt fallback
        let queue = ProposalQueue {
            proposals: vec![AgentProposal {
                id: "prop_1".to_string(),
                summary: "建议重命名".to_string(),
                created_at: "2026-12-07 18:01:00".to_string(),
                op: ProposalOp::RenameTopic {
                    node_id: t1.clone(),
                    new_title: "熵界证明".to_string(),
                },
            }],
        };
        GraphStore::save_proposals(&session.map_dir, &queue).expect("保存提案成功");
        let loaded_q = GraphStore::load_proposals(&session.map_dir);
        assert_eq!(loaded_q.proposals.len(), 1);
        assert_eq!(loaded_q.proposals[0].id, "prop_1");

        let _ = fs::remove_dir_all(&dir);
    }
}
