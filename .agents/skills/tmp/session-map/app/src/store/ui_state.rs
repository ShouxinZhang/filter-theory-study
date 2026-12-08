use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};

use crate::layout::LayoutMode;

const STATE_FILE_NAME: &str = ".prompt-graph-state.json";
const FALLBACK_STATE_FILE_NAME: &str = "prompt-graph-state.json";
const MAX_CANVAS_VIEWS: usize = 32;
const DEFAULT_WINDOW_SIZE: [f32; 2] = [1440.0, 900.0];

fn default_window_size() -> [f32; 2] {
    DEFAULT_WINDOW_SIZE
}

fn default_layout_mode() -> String {
    "horizontal".to_string()
}

fn default_true() -> bool {
    true
}

fn default_zoom() -> f32 {
    1.0
}

/// 向上查找包含 `.agents/.tmp/session` 的仓库根目录；若未命中则返回当前工作目录。
pub fn find_workspace_root() -> Option<PathBuf> {
    let cwd = std::env::current_dir().ok()?;
    cwd.ancestors()
        .find(|d| d.join(".agents").join(".tmp").join("session").is_dir())
        .map(Path::to_path_buf)
        .or(Some(cwd))
}

/// 解析本地 UI 状态缓存文件路径。
///
/// 优先落盘到仓库内 `<workspace_root>/.agents/.tmp/session/.prompt-graph-state.json`，
/// 绝不在 `~/.local/share` 新建任何目录；若不在含 `.agents/.tmp/session` 的工作区内，
/// 则回退到系统临时目录 `temp_dir/prompt-graph-state.json`。
pub fn resolve_state_path(workspace_root: Option<&Path>) -> Option<PathBuf> {
    if let Some(root) = workspace_root {
        let session_dir = root.join(".agents").join(".tmp").join("session");
        if session_dir.is_dir() {
            return Some(session_dir.join(STATE_FILE_NAME));
        }
    }
    Some(std::env::temp_dir().join(FALLBACK_STATE_FILE_NAME))
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct CanvasViewState {
    #[serde(default)]
    pub pan: [f32; 2],
    #[serde(default = "default_zoom")]
    pub zoom: f32,
}

impl Default for CanvasViewState {
    fn default() -> Self {
        Self {
            pan: [0.0, 0.0],
            zoom: default_zoom(),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct UiState {
    #[serde(default = "default_window_size")]
    pub window_size: [f32; 2],
    #[serde(default)]
    pub window_pos: Option<[f32; 2]>,
    #[serde(default)]
    pub maximized: bool,
    #[serde(default)]
    pub last_session_id: Option<String>,
    #[serde(default = "default_layout_mode")]
    pub layout_mode: String,
    #[serde(default = "default_true")]
    pub show_outline: bool,
    #[serde(default = "default_true")]
    pub show_graph: bool,
    #[serde(default)]
    pub show_proposals: bool,
    #[serde(default)]
    pub inspected_node_id: Option<String>,
    #[serde(default)]
    pub open_file_path: Option<String>,
    #[serde(default)]
    pub open_file_line_range: Option<(usize, usize)>,
    #[serde(default)]
    pub md_raw_mode: bool,
    #[serde(default)]
    pub file_viewer_raw_mode: bool,
    #[serde(default)]
    pub locale: crate::ui::i18n::Locale,
    #[serde(default)]
    pub canvas_views: BTreeMap<String, CanvasViewState>,
    #[serde(default)]
    pub initialized_collapse_sessions: BTreeSet<String>,
}

impl Default for UiState {
    fn default() -> Self {
        Self {
            window_size: default_window_size(),
            window_pos: None,
            maximized: false,
            last_session_id: None,
            layout_mode: default_layout_mode(),
            show_outline: true,
            show_graph: true,
            show_proposals: false,
            inspected_node_id: None,
            open_file_path: None,
            open_file_line_range: None,
            md_raw_mode: false,
            file_viewer_raw_mode: false,
            locale: crate::ui::i18n::Locale::default(),
            canvas_views: BTreeMap::new(),
            initialized_collapse_sessions: BTreeSet::new(),
        }
    }
}

impl UiState {
    pub fn to_layout_mode(&self) -> LayoutMode {
        match self.layout_mode.as_str() {
            "vertical" => LayoutMode::VerticalTree,
            _ => LayoutMode::HorizontalMindMap,
        }
    }

    pub fn set_layout_mode(&mut self, mode: LayoutMode) {
        self.layout_mode = match mode {
            LayoutMode::HorizontalMindMap => "horizontal".to_string(),
            LayoutMode::VerticalTree => "vertical".to_string(),
        };
    }

    /// 写入或更新某会话的画布视图状态，并限制缓存总数不超过 32 条。
    /// 若实际值发生变化返回 `true`。
    pub fn upsert_canvas_view(&mut self, session_id: &str, view: CanvasViewState) -> bool {
        if !view.pan[0].is_finite() || !view.pan[1].is_finite() || !view.zoom.is_finite() {
            return false;
        }
        if let Some(existing) = self.canvas_views.get(session_id) {
            let same_pan = (existing.pan[0] - view.pan[0]).abs() < 0.5
                && (existing.pan[1] - view.pan[1]).abs() < 0.5;
            let same_zoom = (existing.zoom - view.zoom).abs() < 0.001;
            if same_pan && same_zoom {
                return false;
            }
        }
        self.canvas_views.insert(session_id.to_string(), view);
        self.trim_canvas_views(Some(session_id));
        true
    }

    fn trim_canvas_views(&mut self, keep_key: Option<&str>) {
        while self.canvas_views.len() > MAX_CANVAS_VIEWS {
            let evict_key = self
                .canvas_views
                .keys()
                .find(|k| Some(k.as_str()) != keep_key)
                .cloned();
            if let Some(key) = evict_key {
                self.canvas_views.remove(&key);
            } else {
                break;
            }
        }
    }
}

pub struct UiStateStore;

impl UiStateStore {
    pub fn load(workspace_root: Option<&Path>) -> UiState {
        let Some(path) = resolve_state_path(workspace_root) else {
            return UiState::default();
        };
        let Ok(raw) = fs::read_to_string(&path) else {
            return UiState::default();
        };
        let mut state = serde_json::from_str::<UiState>(&raw).unwrap_or_default();
        state.trim_canvas_views(None);
        state
    }

    pub fn save_atomic(workspace_root: Option<&Path>, state: &UiState) -> Result<(), String> {
        let path = resolve_state_path(workspace_root)
            .ok_or_else(|| "无法解析 UI 状态缓存路径".to_string())?;
        let serialized = serde_json::to_string_pretty(state)
            .map_err(|e| format!("序列化 UI 状态失败: {e}"))?;

        let tmp_name = format!(
            "{}.tmp",
            path.file_name()
                .and_then(|n| n.to_str())
                .unwrap_or(STATE_FILE_NAME)
        );
        let tmp_path = path.with_file_name(tmp_name);

        fs::write(&tmp_path, serialized)
            .map_err(|e| format!("写入临时 UI 状态文件失败 ({}): {e}", tmp_path.display()))?;
        fs::rename(&tmp_path, &path).map_err(|e| {
            format!(
                "原子替换 UI 状态文件失败 ({} -> {}): {e}",
                tmp_path.display(),
                path.display()
            )
        })
    }
}

#[cfg(test)]
mod tests {
    use std::time::{SystemTime, UNIX_EPOCH};

    use super::*;

    fn make_temp_workspace(tag: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        let dir = std::env::temp_dir().join(format!(
            "prompt_graph_ui_state_test_{tag}_{}_{nanos}",
            std::process::id()
        ));
        fs::create_dir_all(dir.join(".agents").join(".tmp").join("session"))
            .expect("创建模拟工作区目录");
        dir
    }

    #[test]
    fn test_resolve_state_path_inside_repo() {
        let ws = make_temp_workspace("resolve");
        let resolved = resolve_state_path(Some(&ws)).expect("应返回路径");
        assert_eq!(
            resolved,
            ws.join(".agents")
                .join(".tmp")
                .join("session")
                .join(".prompt-graph-state.json")
        );

        let fallback = resolve_state_path(None).expect("无工作区时回退到临时目录");
        assert_eq!(fallback, std::env::temp_dir().join("prompt-graph-state.json"));

        let _ = fs::remove_dir_all(&ws);
    }

    #[test]
    fn test_atomic_save_and_load_roundtrip() {
        let ws = make_temp_workspace("roundtrip");
        let mut state = UiState {
            window_size: [1600.0, 960.0],
            window_pos: Some([120.0, 80.0]),
            maximized: true,
            last_session_id: Some("sess-42".to_string()),
            show_outline: false,
            md_raw_mode: true,
            file_viewer_raw_mode: true,
            ..UiState::default()
        };
        state.set_layout_mode(LayoutMode::VerticalTree);
        state.upsert_canvas_view(
            "sess-42",
            CanvasViewState {
                pan: [240.0, -90.0],
                zoom: 1.25,
            },
        );
        state
            .initialized_collapse_sessions
            .insert("sess-42".to_string());

        UiStateStore::save_atomic(Some(&ws), &state).expect("原子保存成功");
        let path = resolve_state_path(Some(&ws)).unwrap();
        assert!(path.exists());
        assert!(!path.with_file_name(".prompt-graph-state.json.tmp").exists());

        let loaded = UiStateStore::load(Some(&ws));
        assert_eq!(loaded, state);
        assert_eq!(loaded.to_layout_mode(), LayoutMode::VerticalTree);

        let _ = fs::remove_dir_all(&ws);
    }

    #[test]
    fn test_corrupt_json_falls_back_to_default() {
        let ws = make_temp_workspace("corrupt");
        let path = resolve_state_path(Some(&ws)).unwrap();
        fs::write(&path, "{ invalid json !!!").expect("写入损坏 JSON");

        let loaded = UiStateStore::load(Some(&ws));
        assert_eq!(loaded, UiState::default());

        let _ = fs::remove_dir_all(&ws);
    }

    #[test]
    fn test_canvas_views_cap_at_32() {
        let mut state = UiState::default();
        for i in 0..40 {
            state.upsert_canvas_view(
                &format!("sess-{i:02}"),
                CanvasViewState {
                    pan: [i as f32, 0.0],
                    zoom: 1.0,
                },
            );
        }
        assert_eq!(state.canvas_views.len(), MAX_CANVAS_VIEWS);
        assert!(state.canvas_views.contains_key("sess-39"));
    }

    #[test]
    fn test_locale_persistence_and_default_fallback() {
        use crate::ui::i18n::Locale;

        let ws = make_temp_workspace("locale");
        let path = resolve_state_path(Some(&ws)).unwrap();

        // 1. 旧版 JSON 缺省 locale 字段时应回退至 ZhCn
        fs::write(&path, r#"{"show_outline": true}"#).expect("写入旧版 JSON");
        let legacy_loaded = UiStateStore::load(Some(&ws));
        assert_eq!(legacy_loaded.locale, Locale::ZhCn);

        // 2. 切换为 EnUs 并原子落盘，重新加载应保持 EnUs
        let mut state = UiState::default();
        assert_eq!(state.locale, Locale::ZhCn);
        state.locale = Locale::EnUs;

        UiStateStore::save_atomic(Some(&ws), &state).expect("保存 locale=en-us");
        let loaded = UiStateStore::load(Some(&ws));
        assert_eq!(loaded.locale, Locale::EnUs);

        let _ = fs::remove_dir_all(&ws);
    }

    #[test]
    fn test_show_graph_persistence_and_legacy_default() {
        let ws = make_temp_workspace("show_graph");
        let path = resolve_state_path(Some(&ws)).unwrap();

        // 1. 旧版 JSON 缺省 show_graph 字段时应回退至 true
        fs::write(&path, r#"{"show_outline": false}"#).expect("写入旧版 JSON");
        let legacy_loaded = UiStateStore::load(Some(&ws));
        assert!(legacy_loaded.show_graph);
        assert!(!legacy_loaded.show_outline);

        // 2. 折叠 Graph 并原子落盘，重新加载应保持 false
        let state = UiState {
            show_graph: false,
            ..UiState::default()
        };
        UiStateStore::save_atomic(Some(&ws), &state).expect("保存 show_graph=false");
        let loaded = UiStateStore::load(Some(&ws));
        assert!(!loaded.show_graph);

        let _ = fs::remove_dir_all(&ws);
    }
}
