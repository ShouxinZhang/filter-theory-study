use std::path::{Path, PathBuf};

use crate::model::{GraphDoc, HarnessKind, ProposalQueue, SessionInfo};
use crate::store::GraphStore;

pub(crate) fn session_from_external_path(path: &Path) -> SessionInfo {
    let s = path.to_string_lossy();
    let harness = if s.contains("antigravity") || s.contains("transcript") {
        HarnessKind::Antigravity
    } else if s.contains(".codex") || s.contains("rollout-") {
        HarnessKind::Codex
    } else if s.contains(".claude") {
        HarnessKind::ClaudeCode
    } else {
        HarnessKind::Unknown
    };
    let stem = path
        .file_stem()
        .and_then(|n| n.to_str())
        .unwrap_or("external")
        .to_string();
    SessionInfo {
        session_id: stem.clone(),
        harness,
        title: stem.clone(),
        source_path: path.to_path_buf(),
        map_dir: std::env::temp_dir()
            .join("prompt-graph-external")
            .join(stem),
    }
}

/// 当工作区尚未发现任何已同步会话时的纯净空态（零演示业务数据硬编码）。
pub(crate) fn empty_initial_state() -> (GraphDoc, ProposalQueue) {
    let doc = GraphStore::new_empty_doc(&SessionInfo {
        session_id: String::new(),
        harness: HarnessKind::Unknown,
        title: String::new(),
        source_path: PathBuf::new(),
        map_dir: PathBuf::new(),
    });
    (doc, ProposalQueue::default())
}
