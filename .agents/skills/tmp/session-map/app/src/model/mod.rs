use std::collections::BTreeMap;
use std::path::PathBuf;

use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum HarnessKind {
    Antigravity,
    Codex,
    ClaudeCode,
    Unknown,
}

impl HarnessKind {
    pub fn label(self) -> &'static str {
        match self {
            Self::Antigravity => "Antigravity",
            Self::Codex => "Codex",
            Self::ClaudeCode => "Claude Code",
            Self::Unknown => "Unknown",
        }
    }

    pub fn from_str_loose(s: &str) -> Self {
        let lower = s.trim().to_ascii_lowercase();
        match lower.as_str() {
            "antigravity" | "agy" | "gemini" => Self::Antigravity,
            "codex" | "openai-codex" => Self::Codex,
            "claude" | "claude-code" | "claude_code" | "claudecode" => Self::ClaudeCode,
            _ => Self::Unknown,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SessionInfo {
    pub session_id: String,
    pub harness: HarnessKind,
    pub title: String,
    pub source_path: PathBuf,
    pub map_dir: PathBuf,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TurnSummary {
    pub turn_index: usize,
    pub first_line: String,
    pub timestamp_bj: String,
    pub byte_offset: u64,
    pub byte_len: u64,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum WorkStepKind {
    Read,
    Edit,
    Write,
    Command,
    Subagent,
    SubagentMessage,
    Other,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct WorkStep {
    pub kind: WorkStepKind,
    pub verb: String,
    pub target: String,
    pub line_hint: Option<String>,
    pub diff_stats: Option<(usize, usize)>,
    pub link_url: Option<String>,
    pub detail: Option<String>,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct ReplySegment {
    pub work_steps: Vec<WorkStep>,
    pub duration_secs: Option<u64>,
    pub response: String,
}

/// 轮次 Worked 时长的计时来源。
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum TimingSource {
    /// Antigravity 本地会话库 metadata（毫秒级）。
    AgyDb,
    /// 公开 transcript 日志时间戳（秒级）。
    #[default]
    PublicLog,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TurnDetail {
    pub turn_index: usize,
    pub user_prompt: String,
    pub agent_response: String,
    pub tool_call_count: usize,
    pub timestamp_bj: String,
    #[serde(default)]
    pub work_steps: Vec<WorkStep>,
    #[serde(default)]
    pub duration_secs: Option<u64>,
    #[serde(default)]
    pub segments: Vec<ReplySegment>,
    #[serde(default)]
    pub timing_source: TimingSource,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum NodeKind {
    Topic,
    Prompt,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GraphNode {
    pub id: String,
    pub kind: NodeKind,
    pub title: String,
    pub turn_index: Option<usize>,
    pub timestamp_bj: String,
    pub byte_offset: u64,
    pub byte_len: u64,
    pub parent_id: Option<String>,
    pub children: Vec<String>,
    pub collapsed: bool,
    pub pos_override: Option<[f32; 2]>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CrossLink {
    pub id: String,
    pub from: String,
    pub to: String,
    pub label: String,
    pub visible: bool,
    #[serde(default)]
    pub note_path: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GraphDoc {
    pub schema_version: u32,
    pub session_id: String,
    pub harness: HarnessKind,
    pub source_path: String,
    pub root_id: String,
    pub active_topic_id: String,
    pub show_cross_links: bool,
    pub nodes: BTreeMap<String, GraphNode>,
    pub links: Vec<CrossLink>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case")]
pub enum ProposalOp {
    CreateTopicAndGroup {
        parent_id: String,
        title: String,
        node_ids: Vec<String>,
    },
    MoveNodes {
        target_parent_id: String,
        node_ids: Vec<String>,
    },
    AddLink {
        from: String,
        to: String,
        label: String,
    },
    RenameTopic {
        node_id: String,
        new_title: String,
    },
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AgentProposal {
    pub id: String,
    pub summary: String,
    pub created_at: String,
    pub op: ProposalOp,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct ProposalQueue {
    pub proposals: Vec<AgentProposal>,
}
