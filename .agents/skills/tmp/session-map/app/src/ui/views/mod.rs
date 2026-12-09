pub mod activity_bar;
pub mod detail_drawer;
mod detail_drawer_worked;
pub mod file_viewer_drawer;
pub mod proposal_drawer;
pub mod settings_modal;
pub mod top_bar;

use std::path::PathBuf;

use crate::layout::LayoutMode;
use crate::store::ThemeConfig;
use crate::ui::i18n::Locale;

/// 全局单向数据流用户意图（由 L3/L4 发出，由 L5 `app.rs` 统一调度）。
#[derive(Debug, Clone)]
pub enum AppAction {
    SwitchSession(usize),
    RefreshSessions,
    OpenExternalTranscript,
    SelectNode(String),
    ToggleCollapse(String),
    CollapseToTopLevel,
    SetActiveTopic(String),
    CreateChildTopic { parent_id: String, title: String },
    RenameNode { node_id: String, new_title: String },
    MoveNode { node_id: String, new_parent_id: String },
    DeleteTopic(String),
    InspectPromptReply(String),
    CloseDetailDrawer,
    OpenLocalLink {
        url: String,
        base_dir: Option<PathBuf>,
    },
    CloseFileViewer,
    FileViewerBack,
    StartLinkFrom(String),
    CancelLinkMode,
    CompleteLink { from: String, to: String, label: String },
    RemoveCrossLink(String),
    OpenLinkNote(String),
    ToggleShowCrossLinks,
    SetLayoutMode(LayoutMode),
    FitCanvas,
    ResetPositions,
    SetNodePositionOverride { node_id: String, pos: [f32; 2] },
    ToggleOutline,
    ToggleGraph,
    ToggleProposalDrawer,
    ToggleSettings,
    SetLocale(Locale),
    UpdateTheme(ThemeConfig),
    AcceptProposal(String),
    AcceptAllProposals,
    RejectProposal(String),
    Undo,
    Redo,
    ContentZoomIn,
    ContentZoomOut,
    ContentZoomReset,
}
