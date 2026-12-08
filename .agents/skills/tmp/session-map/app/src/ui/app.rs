use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

use eframe::egui::{self, Frame, Key, Margin, Modifiers, Stroke};

use crate::ingest::{discover_sessions, load_turn_detail, parse_turns_incremental};
use crate::layout::{compute_layout, GraphLayout, LayoutMode};
use crate::model::{
    AgentProposal, GraphDoc, HarnessKind, NodeKind, ProposalOp, ProposalQueue, SessionInfo,
    TurnDetail, TurnSummary,
};
use crate::store::{
    add_cross_link, apply_proposal, collapse_to_top_level, create_topic,
    delete_topic_promote_children, find_workspace_root, ingest_new_turns, move_node,
    remove_cross_link, rename_node, set_active_topic, toggle_collapse, CanvasViewState, GraphStore,
    SessionWatcher, UiState, UiStateStore, UndoStack, WatchEvent,
};
use crate::ui::i18n::{fmt_live_hot_sync, fmt_live_offline, strings};
use crate::ui::tokens::{apply_theme, colors, configure_fonts, spacing};
use crate::ui::views::{
    detail_drawer::render_detail_drawer,
    file_viewer_drawer::{
        load_local_file, parse_local_link, render_file_viewer_drawer, FileViewerState,
    },
    proposal_drawer::render_proposal_drawer,
    settings_modal::render_settings_modal,
    top_bar::render_top_bar,
    AppAction,
};
use crate::ui::widgets::{
    render_graph_canvas, render_tree_outline, CanvasState, MarkdownCache, OutlineState,
};

pub struct PromptGraphApp {
    workspace_root: Option<PathBuf>,
    sessions: Vec<SessionInfo>,
    active_session_idx: usize,
    doc: GraphDoc,
    layout: GraphLayout,
    layout_mode: LayoutMode,
    undo_stack: UndoStack,
    proposals: ProposalQueue,
    watcher: Option<SessionWatcher>,
    selected_node: Option<String>,
    link_source: Option<String>,
    inspected_detail: Option<(String, Result<TurnDetail, String>)>,
    file_viewer: Option<FileViewerState>,
    show_outline: bool,
    show_proposals: bool,
    show_settings: bool,
    outline_state: OutlineState,
    canvas_state: CanvasState,
    md_cache: MarkdownCache,
    ui_state: UiState,
    ui_state_dirty: bool,
    last_state_save: Instant,
    live_status: String,
    is_demo: bool,
}

impl PromptGraphApp {
    pub fn new(cc: &eframe::CreationContext<'_>) -> Self {
        Self::new_with_session(cc, None)
    }

    pub fn new_with_session(
        cc: &eframe::CreationContext<'_>,
        initial_session: Option<&str>,
    ) -> Self {
        configure_fonts(&cc.egui_ctx);
        apply_theme(&cc.egui_ctx);
        let workspace_root = find_workspace_root();
        let ui_state = UiStateStore::load(workspace_root.as_deref());
        let layout_mode = ui_state.to_layout_mode();
        let show_outline = ui_state.show_outline;
        let mut md_cache = MarkdownCache::default();
        md_cache.raw_mode = ui_state.md_raw_mode;

        let sessions = discover_sessions(workspace_root.as_deref());
        let (doc, proposals) = build_demo_state();
        let layout = compute_layout(&doc, layout_mode);
        let initial_live_status = strings(ui_state.locale).top_bar_demo_status.to_string();
        let mut app = Self {
            workspace_root, sessions, active_session_idx: 0, doc, layout,
            layout_mode, undo_stack: UndoStack::default(),
            proposals, watcher: None, selected_node: None, link_source: None,
            inspected_detail: None, file_viewer: None, show_outline, show_proposals: false,
            show_settings: false,
            outline_state: OutlineState::default(), canvas_state: CanvasState::default(),
            md_cache, ui_state, ui_state_dirty: false, last_state_save: Instant::now(),
            live_status: initial_live_status, is_demo: true,
        };
        if !app.sessions.is_empty() {
            let cli_session = initial_session.map(str::trim).filter(|q| !q.is_empty());
            let target_idx = cli_session
                .and_then(|q| {
                    app.sessions
                        .iter()
                        .position(|s| s.session_id == q || s.session_id.starts_with(q))
                })
                .or_else(|| {
                    if cli_session.is_none() {
                        app.ui_state.last_session_id.as_deref().and_then(|last_id| {
                            app.sessions.iter().position(|s| s.session_id == last_id)
                        })
                    } else {
                        None
                    }
                })
                .unwrap_or(0);
            app.open_session(target_idx);
        }
        app
    }

    fn open_session(&mut self, idx: usize) {
        let Some(session) = self.sessions.get(idx).cloned() else { return };
        self.active_session_idx = idx;
        self.is_demo = false;
        self.doc = GraphStore::load_or_init(&session)
            .unwrap_or_else(|_| GraphStore::new_empty_doc(&session));
        match parse_turns_incremental(&session.source_path, session.harness, 0, 0) {
            Ok((turns, offset)) => {
                let total = turns.len();
                ingest_new_turns(&mut self.doc, &turns);
                let _ = GraphStore::save_atomic(&session.map_dir, &self.doc);
                self.watcher = Some(SessionWatcher::start(session.clone(), offset, total));
                self.live_status = format!("Live · p{total}");
            }
            Err(err) => {
                self.watcher = Some(SessionWatcher::start(session.clone(), 0, 0));
                self.live_status = fmt_live_offline(self.ui_state.locale, &err.to_string());
            }
        }
        if !self
            .ui_state
            .initialized_collapse_sessions
            .contains(&session.session_id)
        {
            if collapse_to_top_level(&mut self.doc) {
                let _ = GraphStore::save_atomic(&session.map_dir, &self.doc);
            }
            self.ui_state
                .initialized_collapse_sessions
                .insert(session.session_id.clone());
            self.ui_state_dirty = true;
        }
        if self.ui_state.last_session_id.as_deref() != Some(session.session_id.as_str()) {
            self.ui_state.last_session_id = Some(session.session_id.clone());
            self.ui_state_dirty = true;
        }
        self.proposals = GraphStore::load_proposals(&session.map_dir);
        self.undo_stack = UndoStack::default();
        self.selected_node = Some(self.doc.root_id.clone());
        self.link_source = None;
        self.inspected_detail = None;
        if let Some(view) = self.ui_state.canvas_views.get(&session.session_id) {
            if view.pan[0].is_finite()
                && view.pan[1].is_finite()
                && view.zoom.is_finite()
                && view.zoom > 0.0
            {
                self.canvas_state.pan = view.pan;
                self.canvas_state.zoom = view.zoom.clamp(0.35, 2.20);
                self.canvas_state.needs_fit = false;
            } else {
                self.canvas_state.needs_fit = true;
            }
        } else {
            self.canvas_state.needs_fit = true;
        }
        self.recompute_layout();
    }

    fn active_map_dir(&self) -> Option<&Path> {
        (!self.is_demo).then(|| self.sessions.get(self.active_session_idx).map(|s| s.map_dir.as_path()))?
    }

    fn save_doc(&self) {
        if let Some(dir) = self.active_map_dir() { let _ = GraphStore::save_atomic(dir, &self.doc); }
    }

    fn save_proposals(&self) {
        if let Some(dir) = self.active_map_dir() { let _ = GraphStore::save_proposals(dir, &self.proposals); }
    }

    fn recompute_layout(&mut self) {
        self.layout = compute_layout(&self.doc, self.layout_mode);
    }

    fn mutate_with_undo(&mut self, f: impl FnOnce(&mut GraphDoc) -> bool) {
        let snap = self.doc.clone();
        if f(&mut self.doc) {
            self.undo_stack.push(snap);
            self.save_doc();
            self.recompute_layout();
        }
    }

    fn poll_watcher(&mut self) {
        let mut events = Vec::new();
        if let Some(w) = &self.watcher {
            while let Some(ev) = w.try_recv() { events.push(ev); }
        }
        for ev in events {
            match ev {
                WatchEvent::NewTurns(turns) => {
                    let added = ingest_new_turns(&mut self.doc, &turns);
                    self.save_doc();
                    self.recompute_layout();
                    let n = self.doc.nodes.values().filter(|x| x.kind == NodeKind::Prompt).count();
                    if added > 0 {
                        self.live_status = fmt_live_hot_sync(self.ui_state.locale, added, n);
                    }
                }
                WatchEvent::ProposalsUpdated(q) => self.proposals = q,
                WatchEvent::Status(msg) => self.live_status = msg,
            }
        }
    }

    fn handle_shortcuts(&self, ctx: &egui::Context, actions: &mut Vec<AppAction>) {
        if ctx.input(|i| i.key_pressed(Key::Escape)) {
            if self.show_settings { actions.push(AppAction::ToggleSettings); }
            else if self.file_viewer.is_some() { actions.push(AppAction::CloseFileViewer); }
            else if self.link_source.is_some() { actions.push(AppAction::CancelLinkMode); }
            else if self.inspected_detail.is_some() { actions.push(AppAction::CloseDetailDrawer); }
            else if self.show_proposals { actions.push(AppAction::ToggleProposalDrawer); }
            return;
        }
        if ctx.wants_keyboard_input() { return; }
        ctx.input(|i| {
            let redo = (i.modifiers.matches_logically(Modifiers::COMMAND | Modifiers::SHIFT) && i.key_pressed(Key::Z))
                || (i.modifiers.matches_logically(Modifiers::COMMAND) && i.key_pressed(Key::Y));
            if redo && self.undo_stack.can_redo() { actions.push(AppAction::Redo); }
            else if i.modifiers.matches_logically(Modifiers::COMMAND) && i.key_pressed(Key::Z) && self.undo_stack.can_undo() {
                actions.push(AppAction::Undo);
            }
        });
    }

    fn dispatch_action(&mut self, action: AppAction) {
        match action {
            AppAction::SwitchSession(idx) => self.open_session(idx),
            AppAction::RefreshSessions => {
                let cur = self.sessions.get(self.active_session_idx).map(|s| s.session_id.clone());
                self.sessions = discover_sessions(self.workspace_root.as_deref());
                if !self.sessions.is_empty() {
                    let idx = cur.and_then(|id| self.sessions.iter().position(|s| s.session_id == id)).unwrap_or(0);
                    self.open_session(idx);
                }
            }
            AppAction::OpenExternalTranscript => if let Some(path) = rfd::FileDialog::new().add_filter("JSONL", &["jsonl"]).pick_file() {
                let idx = self.sessions.iter().position(|s| s.source_path == path).unwrap_or_else(|| {
                    self.sessions.insert(0, session_from_external_path(&path)); 0
                });
                self.open_session(idx);
            },
            AppAction::SelectNode(id) => self.selected_node = Some(id),
            AppAction::ToggleCollapse(id) => if toggle_collapse(&mut self.doc, &id).is_ok() { self.save_doc(); self.recompute_layout(); },
            AppAction::CollapseToTopLevel => {
                self.mutate_with_undo(collapse_to_top_level);
                self.canvas_state.needs_fit = true;
            }
            AppAction::SetActiveTopic(id) => if set_active_topic(&mut self.doc, &id).is_ok() { self.save_doc(); },
            AppAction::CreateChildTopic { parent_id, title } => self.mutate_with_undo(|d| create_topic(d, &parent_id, &title).is_ok()),
            AppAction::RenameNode { node_id, new_title } => self.mutate_with_undo(|d| rename_node(d, &node_id, &new_title).is_ok()),
            AppAction::MoveNode { node_id, new_parent_id } => self.mutate_with_undo(|d| move_node(d, &node_id, &new_parent_id).is_ok()),
            AppAction::DeleteTopic(id) => self.mutate_with_undo(|d| delete_topic_promote_children(d, &id).is_ok()),
            AppAction::InspectPromptReply(id) => if let Some(node) = self.doc.nodes.get(&id) {
                let idx = node.turn_index.unwrap_or(0);
                let detail = if self.is_demo {
                    Ok(TurnDetail { turn_index: idx, user_prompt: node.title.clone(), agent_response: strings(self.ui_state.locale).detail_demo_reply.into(), tool_call_count: 2, timestamp_bj: node.timestamp_bj.clone() })
                } else {
                    load_turn_detail(Path::new(&self.doc.source_path), self.doc.harness, node.byte_offset, node.byte_len, idx)
                };
                self.show_proposals = false;
                self.inspected_detail = Some((id, detail));
            },
            AppAction::CloseDetailDrawer => self.inspected_detail = None,
            AppAction::OpenLocalLink { url, base_dir } => {
                if let Some((path, line_range)) =
                    parse_local_link(&url, base_dir.as_deref(), self.workspace_root.as_deref())
                {
                    let entry = load_local_file(&path, line_range);
                    if let Some(viewer) = &mut self.file_viewer {
                        viewer.push_entry(entry);
                    } else {
                        let mut viewer = FileViewerState::new(entry);
                        viewer.raw_mode = self.ui_state.file_viewer_raw_mode;
                        self.file_viewer = Some(viewer);
                    }
                }
            }
            AppAction::FileViewerBack => {
                if let Some(viewer) = &mut self.file_viewer {
                    viewer.go_back();
                }
            }
            AppAction::CloseFileViewer => self.file_viewer = None,
            AppAction::StartLinkFrom(id) => self.link_source = Some(id),
            AppAction::CancelLinkMode => self.link_source = None,
            AppAction::CompleteLink { from, to, label } => { self.link_source = None; self.mutate_with_undo(|d| add_cross_link(d, &from, &to, &label).is_ok()); }
            AppAction::RemoveCrossLink(id) => self.mutate_with_undo(|d| remove_cross_link(d, &id)),
            AppAction::ToggleShowCrossLinks => { self.doc.show_cross_links = !self.doc.show_cross_links; self.save_doc(); self.recompute_layout(); }
            AppAction::SetLayoutMode(m) => {
                self.layout_mode = m;
                self.ui_state.set_layout_mode(m);
                self.ui_state_dirty = true;
                self.recompute_layout();
                self.canvas_state.needs_fit = true;
            }
            AppAction::FitCanvas => self.canvas_state.needs_fit = true,
            AppAction::ResetPositions => { self.mutate_with_undo(|d| { d.nodes.values_mut().for_each(|n| n.pos_override = None); true }); self.canvas_state.needs_fit = true; }
            AppAction::SetNodePositionOverride { node_id, pos } => {
                let changed = self.doc.nodes.get(&node_id).is_some_and(|n| n.pos_override != Some(pos));
                if changed {
                    self.mutate_with_undo(|d| {
                        if let Some(n) = d.nodes.get_mut(&node_id) {
                            n.pos_override = Some(pos);
                            true
                        } else {
                            false
                        }
                    });
                }
            }
            AppAction::ToggleOutline => {
                self.show_outline = !self.show_outline;
                self.ui_state.show_outline = self.show_outline;
                self.ui_state_dirty = true;
            }
            AppAction::ToggleProposalDrawer => { self.show_proposals = !self.show_proposals; if self.show_proposals { self.inspected_detail = None; } }
            AppAction::ToggleSettings => self.show_settings = !self.show_settings,
            AppAction::SetLocale(loc) => {
                if self.ui_state.locale != loc {
                    self.ui_state.locale = loc;
                    if self.is_demo {
                        self.live_status = strings(loc).top_bar_demo_status.to_string();
                    }
                    self.ui_state_dirty = true;
                    let _ = UiStateStore::save_atomic(self.workspace_root.as_deref(), &self.ui_state);
                }
            }
            AppAction::AcceptProposal(id) => if let Some(pos) = self.proposals.proposals.iter().position(|p| p.id == id) {
                let prop = self.proposals.proposals[pos].clone();
                let snap = self.doc.clone();
                if apply_proposal(&mut self.doc, &prop).is_ok() {
                    self.undo_stack.push(snap); self.proposals.proposals.remove(pos);
                    self.save_doc(); self.save_proposals(); self.recompute_layout();
                }
            },
            AppAction::AcceptAllProposals => if !self.proposals.proposals.is_empty() {
                let snap = self.doc.clone();
                let mut remaining = Vec::new();
                let mut applied = 0usize;
                for prop in self.proposals.proposals.drain(..) {
                    if apply_proposal(&mut self.doc, &prop).is_ok() {
                        applied += 1;
                    } else {
                        remaining.push(prop);
                    }
                }
                self.proposals.proposals = remaining;
                if applied > 0 {
                    self.undo_stack.push(snap);
                    self.save_doc();
                    self.save_proposals();
                    self.recompute_layout();
                    self.canvas_state.needs_fit = true;
                }
            },
            AppAction::RejectProposal(id) => { self.proposals.proposals.retain(|p| p.id != id); self.save_proposals(); }
            AppAction::Undo => if let Some(prev) = self.undo_stack.undo(self.doc.clone()) { self.doc = prev; self.save_doc(); self.recompute_layout(); },
            AppAction::Redo => if let Some(next) = self.undo_stack.redo(self.doc.clone()) { self.doc = next; self.save_doc(); self.recompute_layout(); },
        }
    }
}

impl eframe::App for PromptGraphApp {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        ctx.request_repaint_after(Duration::from_millis(500));
        self.poll_watcher();
        let mut actions = Vec::new();
        self.handle_shortcuts(ctx, &mut actions);

        let locale = self.ui_state.locale;

        egui::TopBottomPanel::top("pg_top").exact_height(spacing::TOP_BAR_HEIGHT)
            .frame(panel_frame(Margin::symmetric(spacing::MD, 0.0)))
            .show(ctx, |ui| render_top_bar(
                ui, &self.sessions, self.active_session_idx, &self.doc, self.layout_mode,
                self.undo_stack.can_undo(), self.undo_stack.can_redo(),
                self.link_source.is_some(), self.show_settings, self.proposals.proposals.len(),
                &self.live_status, locale, &mut actions,
            ));

        if self.show_outline {
            egui::SidePanel::left("pg_outline").default_width(spacing::OUTLINE_WIDTH).min_width(220.0)
                .frame(panel_frame(Margin::same(spacing::MD)))
                .show(ctx, |ui| render_tree_outline(
                    ui, &self.doc, self.selected_node.as_deref(), self.link_source.as_deref(),
                    &mut self.outline_state, locale, &mut actions,
                ));
        }
        if self
            .inspected_detail
            .as_ref()
            .is_some_and(|(nid, _)| !self.doc.nodes.contains_key(nid))
        {
            self.inspected_detail = None;
        }
        if let Some(viewer) = &mut self.file_viewer {
            let workspace_root = self.workspace_root.as_deref();
            egui::SidePanel::right("pg_file_viewer")
                .default_width(540.0)
                .min_width(360.0)
                .frame(panel_frame(Margin::same(spacing::MD)))
                .show(ctx, |ui| {
                    render_file_viewer_drawer(
                        ui,
                        viewer,
                        &mut self.md_cache,
                        workspace_root,
                        locale,
                        &mut actions,
                    );
                });
        }
        if let Some((nid, detail)) = &self.inspected_detail {
            if let Some(node) = self.doc.nodes.get(nid) {
                egui::SidePanel::right("pg_detail").default_width(spacing::DRAWER_WIDTH).min_width(340.0)
                    .frame(panel_frame(Margin::same(spacing::MD)))
                    .show(ctx, |ui| render_detail_drawer(ui, node, detail, &mut self.md_cache, locale, &mut actions));
            }
        } else if self.show_proposals {
            egui::SidePanel::right("pg_proposals").default_width(spacing::DRAWER_WIDTH).min_width(340.0)
                .frame(panel_frame(Margin::same(spacing::MD)))
                .show(ctx, |ui| render_proposal_drawer(ui, &self.proposals, locale, &mut actions));
        }

        egui::CentralPanel::default().frame(Frame::none().fill(colors::BG_CANVAS)).show(ctx, |ui| {
            render_graph_canvas(
                ui, &self.doc, &self.layout, self.selected_node.as_deref(),
                self.link_source.as_deref(), &mut self.canvas_state, locale, &mut actions,
            );
        });
        if self.show_settings {
            render_settings_modal(ctx, locale, &mut actions);
        }
        for action in actions { self.dispatch_action(action); }
        self.sample_and_persist_ui_state(ctx);
    }

    fn on_exit(&mut self, _gl: Option<&eframe::glow::Context>) {
        let _ = UiStateStore::save_atomic(self.workspace_root.as_deref(), &self.ui_state);
        self.ui_state_dirty = false;
    }
}

impl PromptGraphApp {
    fn sample_and_persist_ui_state(&mut self, ctx: &egui::Context) {
        let (maximized, inner_rect, outer_rect) = ctx.input(|i| {
            let vp = i.viewport();
            (vp.maximized.unwrap_or(false), vp.inner_rect, vp.outer_rect)
        });

        if self.ui_state.maximized != maximized {
            self.ui_state.maximized = maximized;
            self.ui_state_dirty = true;
        }
        if !maximized {
            if let Some(rect) = inner_rect {
                let w = rect.width();
                let h = rect.height();
                if w.is_finite() && h.is_finite() && w >= 100.0 && h >= 100.0 {
                    let next = [w.clamp(960.0, 3840.0), h.clamp(620.0, 2160.0)];
                    if (self.ui_state.window_size[0] - next[0]).abs() > 0.5
                        || (self.ui_state.window_size[1] - next[1]).abs() > 0.5
                    {
                        self.ui_state.window_size = next;
                        self.ui_state_dirty = true;
                    }
                }
            }
            if let Some(rect) = outer_rect {
                let x = rect.min.x;
                let y = rect.min.y;
                if x.is_finite() && y.is_finite() {
                    let changed = match self.ui_state.window_pos {
                        Some([px, py]) => (px - x).abs() > 0.5 || (py - y).abs() > 0.5,
                        None => true,
                    };
                    if changed {
                        self.ui_state.window_pos = Some([x, y]);
                        self.ui_state_dirty = true;
                    }
                }
            }
        }

        if self.ui_state.md_raw_mode != self.md_cache.raw_mode {
            self.ui_state.md_raw_mode = self.md_cache.raw_mode;
            self.ui_state_dirty = true;
        }
        if let Some(viewer) = &self.file_viewer {
            if self.ui_state.file_viewer_raw_mode != viewer.raw_mode {
                self.ui_state.file_viewer_raw_mode = viewer.raw_mode;
                self.ui_state_dirty = true;
            }
        }

        if !self.is_demo && !self.canvas_state.needs_fit {
            if let Some(session) = self.sessions.get(self.active_session_idx) {
                let view = CanvasViewState {
                    pan: self.canvas_state.pan,
                    zoom: self.canvas_state.zoom,
                };
                if self.ui_state.upsert_canvas_view(&session.session_id, view) {
                    self.ui_state_dirty = true;
                }
            }
        }

        if self.ui_state_dirty
            && self.last_state_save.elapsed() >= Duration::from_millis(1500)
            && UiStateStore::save_atomic(self.workspace_root.as_deref(), &self.ui_state).is_ok()
        {
            self.ui_state_dirty = false;
            self.last_state_save = Instant::now();
        }
    }
}

fn panel_frame(margin: Margin) -> Frame {
    Frame::none().fill(colors::BG_SURFACE).stroke(Stroke::new(1.0, colors::DIVIDER)).inner_margin(margin)
}

fn session_from_external_path(path: &Path) -> SessionInfo {
    let s = path.to_string_lossy();
    let harness = if s.contains("antigravity") || s.contains("transcript") { HarnessKind::Antigravity }
        else if s.contains(".codex") || s.contains("rollout-") { HarnessKind::Codex }
        else if s.contains(".claude") { HarnessKind::ClaudeCode } else { HarnessKind::Unknown };
    let stem = path.file_stem().and_then(|n| n.to_str()).unwrap_or("external").to_string();
    SessionInfo { session_id: stem.clone(), harness, title: stem.clone(), source_path: path.to_path_buf(), map_dir: std::env::temp_dir().join("prompt-graph-external").join(stem) }
}

fn build_demo_state() -> (GraphDoc, ProposalQueue) {
    let mut doc = GraphStore::new_empty_doc(&SessionInfo { session_id: "demo".into(), harness: HarnessKind::Antigravity, title: "演示会话".into(), source_path: PathBuf::new(), map_dir: PathBuf::new() });
    if let Ok(t1) = create_topic(&mut doc, "t_root", "理论推导分支") {
        let _ = set_active_topic(&mut doc, &t1);
        ingest_new_turns(&mut doc, &[
            TurnSummary { turn_index: 0, first_line: "推导熵正则化最优传输的梯度稳定性界".into(), timestamp_bj: "2026-12-07 17:45:00".into(), byte_offset: 0, byte_len: 0 },
            TurnSummary { turn_index: 1, first_line: "验证 Sinkhorn 迭代在病态权重下的收敛速度".into(), timestamp_bj: "2026-12-07 17:48:00".into(), byte_offset: 0, byte_len: 0 },
        ]);
    }
    if let Ok(t2) = create_topic(&mut doc, "t_root", "工程实现分支") {
        let _ = set_active_topic(&mut doc, &t2);
        ingest_new_turns(&mut doc, &[TurnSummary { turn_index: 2, first_line: "设计零硬编码五层 Rust 桌面图谱渲染架构".into(), timestamp_bj: "2026-12-07 17:52:00".into(), byte_offset: 0, byte_len: 0 }]);
        let _ = add_cross_link(&mut doc, "p_2", "p_0", "理论指导");
    }
    let proposals = ProposalQueue { proposals: vec![AgentProposal { id: "demo_prop_1".into(), summary: "将 p2 与 p3 建立跨枝引用关系".into(), created_at: "2026-12-07 17:55:00".into(), op: ProposalOp::AddLink { from: "p_1".into(), to: "p_2".into(), label: "数值实验".into() } }] };
    (doc, proposals)
}
