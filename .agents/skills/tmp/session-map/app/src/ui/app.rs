use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

use eframe::egui::{self, Frame, Key, Margin, Modifiers, Stroke};

use crate::ingest::{discover_sessions, parse_turns_incremental, TurnDetailCache};
use crate::layout::{compute_layout, GraphLayout, LayoutMode};
use crate::model::{GraphDoc, ProposalQueue, SessionInfo, TurnDetail};
use crate::ui::demo::{empty_initial_state, session_from_external_path};
use crate::store::{
    add_cross_link, apply_proposal, collapse_to_top_level, create_topic,
    delete_topic_promote_children, find_workspace_root, ingest_new_turns, move_node,
    remove_cross_link, rename_node, set_active_topic, set_link_note_path, toggle_collapse,
    GraphStore, SessionWatcher, ThemeConfig, UiState, UiStateStore, UndoStack, WatchEvent,
};
use crate::ui::i18n::{fmt_live_offline, strings, Locale};
use crate::ui::tokens::{self, apply_theme, colors, configure_fonts, spacing, sync_runtime_theme};
use crate::ui::views::{
    activity_bar::{render_activity_bar, ActivityBarProps},
    file_viewer_drawer::{
        ensure_link_note_file, load_local_file, parse_local_link, FileViewerState,
    },
    proposal_drawer::render_proposal_drawer,
    settings_modal::{render_settings_modal, SettingsTab},
    top_bar::{render_top_bar, TopBarProps},
    AppAction,
};
use crate::ui::widgets::{render_tree_outline, CanvasState, MarkdownCache, OutlineState};
use crate::ui::window_resize::handle_window_resize;

pub struct PromptGraphApp {
    pub(super) workspace_root: Option<PathBuf>,
    pub(super) sessions: Vec<SessionInfo>,
    pub(super) active_session_idx: usize,
    pub(super) doc: GraphDoc,
    pub(super) layout: GraphLayout,
    pub(super) layout_mode: LayoutMode,
    undo_stack: UndoStack,
    pub(super) proposals: ProposalQueue,
    watcher: Option<SessionWatcher>,
    pub(super) selected_node: Option<String>,
    pub(super) link_source: Option<String>,
    pub(super) inspected_detail: Option<(String, Result<TurnDetail, String>)>,
    pub(super) file_viewer: Option<FileViewerState>,
    show_outline: bool,
    pub(super) show_graph: bool,
    pub(super) show_proposals: bool,
    show_settings: bool,
    settings_tab: SettingsTab,
    outline_state: OutlineState,
    pub(super) canvas_state: CanvasState,
    pub(super) md_cache: MarkdownCache,
    turn_cache: TurnDetailCache,
    pub(super) ui_state: UiState,
    pub(super) ui_state_dirty: bool,
    pub(super) last_state_save: Instant,
    live_status: String,
    pub(super) is_demo: bool,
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
        sync_runtime_theme(&cc.egui_ctx, &ui_state.theme);
        let layout_mode = ui_state.to_layout_mode();
        let show_outline = ui_state.show_outline;
        let show_graph = ui_state.show_graph;
        let mut md_cache = MarkdownCache::default();
        md_cache.raw_mode = ui_state.md_raw_mode;

        let sessions = discover_sessions(workspace_root.as_deref());
        let (doc, proposals) = empty_initial_state();
        let layout = compute_layout(&doc, layout_mode);
        let initial_live_status = strings(ui_state.locale).top_bar_demo_status.to_string();
        let mut app = Self {
            workspace_root, sessions, active_session_idx: 0, doc, layout,
            layout_mode, undo_stack: UndoStack::default(),
            proposals, watcher: None, selected_node: None, link_source: None,
            inspected_detail: None, file_viewer: None, show_outline, show_graph,
            show_proposals: false, show_settings: false, settings_tab: SettingsTab::default(),
            outline_state: OutlineState::default(), canvas_state: CanvasState::default(),
            md_cache, turn_cache: TurnDetailCache::default(), ui_state, ui_state_dirty: false, last_state_save: Instant::now(),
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
            app.restore_right_panels();
        }
        app
    }

    fn restore_right_panels(&mut self) {
        if self.ui_state.show_proposals {
            self.show_proposals = true;
            self.show_outline = false;
        }
        if let Some(nid) = self.ui_state.inspected_node_id.clone() {
            if self.doc.nodes.contains_key(&nid) {
                self.inspect_prompt_reply(nid);
            }
        }
        let Some(path_str) = self.ui_state.open_file_path.clone() else { return };
        let path = PathBuf::from(&path_str);
        if !path.is_file() {
            return;
        }
        let entry = load_local_file(&path, self.ui_state.open_file_line_range);
        let mut viewer = FileViewerState::new(entry);
        viewer.raw_mode = self.ui_state.file_viewer_raw_mode;
        self.file_viewer = Some(viewer);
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
                self.live_status = "Live".to_string();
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
                    if added > 0 {
                        self.live_status = "Live".to_string();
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

    fn dispatch_action(&mut self, ctx: &egui::Context, action: AppAction) {
        match action {
            AppAction::SwitchSession(idx) => self.open_session(idx),
            AppAction::RefreshSessions => self.refresh_sessions(),
            AppAction::OpenExternalTranscript => self.open_external_transcript(),
            AppAction::SelectNode(id) => self.selected_node = Some(id),
            AppAction::ToggleCollapse(id) => if toggle_collapse(&mut self.doc, &id).is_ok() { self.save_doc(); self.recompute_layout(); },
            AppAction::CollapseToTopLevel => { self.mutate_with_undo(collapse_to_top_level); self.canvas_state.needs_fit = true; }
            AppAction::SetActiveTopic(id) => if set_active_topic(&mut self.doc, &id).is_ok() { self.save_doc(); },
            AppAction::CreateChildTopic { parent_id, title } => self.mutate_with_undo(|d| create_topic(d, &parent_id, &title).is_ok()),
            AppAction::RenameNode { node_id, new_title } => self.mutate_with_undo(|d| rename_node(d, &node_id, &new_title).is_ok()),
            AppAction::MoveNode { node_id, new_parent_id } => self.mutate_with_undo(|d| move_node(d, &node_id, &new_parent_id).is_ok()),
            AppAction::DeleteTopic(id) => self.mutate_with_undo(|d| delete_topic_promote_children(d, &id).is_ok()),
            AppAction::InspectPromptReply(id) => self.inspect_prompt_reply(id),
            AppAction::CloseDetailDrawer => self.inspected_detail = None,
            AppAction::OpenLocalLink { url, base_dir } => self.open_local_link(&url, base_dir.as_deref()),
            AppAction::FileViewerBack => if let Some(viewer) = &mut self.file_viewer { viewer.go_back(); },
            AppAction::CloseFileViewer => self.file_viewer = None,
            AppAction::StartLinkFrom(id) => self.link_source = Some(id),
            AppAction::CancelLinkMode => self.link_source = None,
            AppAction::CompleteLink { from, to, label } => { self.link_source = None; self.mutate_with_undo(|d| add_cross_link(d, &from, &to, &label).is_ok()); }
            AppAction::RemoveCrossLink(id) => self.mutate_with_undo(|d| remove_cross_link(d, &id)),
            AppAction::OpenLinkNote(id) => self.open_link_note(&id),
            AppAction::ToggleShowCrossLinks => { self.doc.show_cross_links = !self.doc.show_cross_links; self.save_doc(); self.recompute_layout(); }
            AppAction::SetLayoutMode(m) => {
                self.layout_mode = m; self.ui_state.set_layout_mode(m); self.ui_state_dirty = true;
                self.recompute_layout(); self.canvas_state.needs_fit = true;
            }
            AppAction::FitCanvas => self.canvas_state.needs_fit = true,
            AppAction::ResetPositions => { self.mutate_with_undo(|d| { d.nodes.values_mut().for_each(|n| n.pos_override = None); true }); self.canvas_state.needs_fit = true; }
            AppAction::SetNodePositionOverride { node_id, pos } => self.set_node_position_override(&node_id, pos),
            AppAction::ToggleOutline => {
                if self.show_proposals {
                    self.show_proposals = false;
                    self.show_outline = true;
                } else {
                    self.show_outline = !self.show_outline;
                }
                self.ui_state.show_outline = self.show_outline;
                self.ui_state.show_proposals = self.show_proposals;
                self.ui_state_dirty = true;
            }
            AppAction::ToggleGraph => self.toggle_graph(),
            AppAction::ToggleProposalDrawer => {
                if self.show_proposals {
                    self.show_proposals = false;
                } else {
                    self.show_proposals = true;
                    self.show_outline = false;
                }
                self.ui_state.show_outline = self.show_outline;
                self.ui_state.show_proposals = self.show_proposals;
                self.ui_state_dirty = true;
            }
            AppAction::ToggleSettings => self.show_settings = !self.show_settings,
            AppAction::SetLocale(loc) => self.set_locale(ctx, loc),
            AppAction::UpdateTheme(cfg) => self.update_theme(ctx, cfg),
            AppAction::AcceptProposal(id) => self.accept_proposal(&id),
            AppAction::AcceptAllProposals => self.accept_all_proposals(),
            AppAction::RejectProposal(id) => { self.proposals.proposals.retain(|p| p.id != id); self.save_proposals(); }
            AppAction::Undo => if let Some(prev) = self.undo_stack.undo(self.doc.clone()) { self.doc = prev; self.save_doc(); self.recompute_layout(); },
            AppAction::Redo => if let Some(next) = self.undo_stack.redo(self.doc.clone()) { self.doc = next; self.save_doc(); self.recompute_layout(); },
        }
    }

    fn refresh_sessions(&mut self) {
        let cur = self.sessions.get(self.active_session_idx).map(|s| s.session_id.clone());
        self.sessions = discover_sessions(self.workspace_root.as_deref());
        if !self.sessions.is_empty() {
            let idx = cur.and_then(|id| self.sessions.iter().position(|s| s.session_id == id)).unwrap_or(0);
            self.open_session(idx);
        }
    }

    fn open_external_transcript(&mut self) {
        let Some(path) = rfd::FileDialog::new().add_filter("JSONL", &["jsonl"]).pick_file() else { return };
        let idx = self.sessions.iter().position(|s| s.source_path == path).unwrap_or_else(|| {
            self.sessions.insert(0, session_from_external_path(&path));
            0
        });
        self.open_session(idx);
    }

    fn inspect_prompt_reply(&mut self, id: String) {
        let Some(node) = self.doc.nodes.get(&id) else { return };
        let idx = node.turn_index.unwrap_or(0);
        let detail = if self.is_demo {
            Ok(TurnDetail {
                turn_index: idx,
                user_prompt: node.title.clone(),
                agent_response: strings(self.ui_state.locale).detail_demo_reply.into(),
                tool_call_count: 2,
                timestamp_bj: node.timestamp_bj.clone(),
                work_steps: Vec::new(), duration_secs: None,
                segments: Vec::new(), timing_source: Default::default(),
            })
        } else {
            let (path, span) = (Path::new(&self.doc.source_path), (node.byte_offset, node.byte_len));
            self.turn_cache.load(path, self.doc.harness, span, idx)
        };
        self.inspected_detail = Some((id, detail));
    }

    fn open_local_link(&mut self, url: &str, base_dir: Option<&Path>) {
        let Some((path, line_range)) = parse_local_link(url, base_dir, self.workspace_root.as_deref()) else { return };
        let entry = load_local_file(&path, line_range);
        if let Some(viewer) = &mut self.file_viewer {
            viewer.push_entry(entry);
        } else {
            let mut viewer = FileViewerState::new(entry);
            viewer.raw_mode = self.ui_state.file_viewer_raw_mode;
            self.file_viewer = Some(viewer);
        }
    }

    fn open_link_note(&mut self, link_id: &str) {
        let Some(map_dir) = self.active_map_dir().map(Path::to_path_buf) else { return };
        let Some(link) = self.doc.links.iter().find(|l| l.id == link_id).cloned() else { return };
        let from_title = self.doc.nodes.get(&link.from).map_or(link.from.as_str(), |n| n.title.as_str());
        let to_title = self.doc.nodes.get(&link.to).map_or(link.to.as_str(), |n| n.title.as_str());
        let Ok((path, created)) = ensure_link_note_file(&map_dir, &link, from_title, to_title, self.ui_state.locale) else { return };
        if created || link.note_path.is_none() {
            let rel = format!("links/{link_id}.md");
            if set_link_note_path(&mut self.doc, link_id, Some(rel)) {
                self.save_doc();
                self.recompute_layout();
            }
        }
        let entry = load_local_file(&path, None);
        if let Some(viewer) = &mut self.file_viewer {
            if viewer.current.path != path { viewer.push_entry(entry); }
            viewer.raw_mode = created;
        } else {
            let mut viewer = FileViewerState::new(entry);
            viewer.raw_mode = created;
            self.file_viewer = Some(viewer);
        }
    }

    fn set_node_position_override(&mut self, node_id: &str, pos: [f32; 2]) {
        if !self.doc.nodes.get(node_id).is_some_and(|n| n.pos_override != Some(pos)) {
            return;
        }
        self.mutate_with_undo(|d| {
            let Some(n) = d.nodes.get_mut(node_id) else { return false };
            n.pos_override = Some(pos);
            true
        });
    }

    fn set_locale(&mut self, ctx: &egui::Context, loc: Locale) {
        if self.ui_state.locale == loc {
            return;
        }
        self.ui_state.locale = loc;
        ctx.send_viewport_cmd(egui::ViewportCommand::Title(
            strings(loc).app_window_title.to_string(),
        ));
        if self.is_demo {
            self.live_status = strings(loc).top_bar_demo_status.to_string();
        }
        self.ui_state_dirty = true;
        let _ = UiStateStore::save_atomic(self.workspace_root.as_deref(), &self.ui_state);
    }

    fn update_theme(&mut self, ctx: &egui::Context, cfg: ThemeConfig) {
        if self.ui_state.theme == cfg { return; }
        self.ui_state.theme = cfg;
        sync_runtime_theme(ctx, &self.ui_state.theme);
        self.ui_state_dirty = true;
    }

    fn toggle_graph(&mut self) {
        self.show_graph = !self.show_graph;
        self.ui_state.show_graph = self.show_graph;
        self.ui_state_dirty = true;
        if self.show_graph {
            let has_cached_view = self
                .sessions
                .get(self.active_session_idx)
                .is_some_and(|s| self.ui_state.canvas_views.contains_key(&s.session_id));
            if !has_cached_view {
                self.canvas_state.needs_fit = true;
            }
        }
    }

    fn accept_proposal(&mut self, id: &str) {
        let Some(pos) = self.proposals.proposals.iter().position(|p| p.id == id) else { return };
        let prop = self.proposals.proposals[pos].clone();
        let snap = self.doc.clone();
        if apply_proposal(&mut self.doc, &prop).is_ok() {
            self.undo_stack.push(snap);
            self.proposals.proposals.remove(pos);
            self.save_doc();
            self.save_proposals();
            self.recompute_layout();
        }
    }

    fn accept_all_proposals(&mut self) {
        if self.proposals.proposals.is_empty() {
            return;
        }
        let snap = self.doc.clone();
        let mut remaining = Vec::new();
        let mut applied = 0usize;
        for prop in self.proposals.proposals.drain(..) {
            if apply_proposal(&mut self.doc, &prop).is_ok() { applied += 1; } else { remaining.push(prop); }
        }
        self.proposals.proposals = remaining;
        if applied > 0 {
            self.undo_stack.push(snap);
            self.save_doc();
            self.save_proposals();
            self.recompute_layout();
            self.canvas_state.needs_fit = true;
        }
    }
    fn render_chrome_and_outline(
        &mut self,
        ctx: &egui::Context,
        locale: Locale,
        actions: &mut Vec<AppAction>,
    ) {
        let top_bar_props = TopBarProps {
            can_undo: self.undo_stack.can_undo(),
            can_redo: self.undo_stack.can_redo(),
            live_status: &self.live_status,
            locale,
        };

        egui::TopBottomPanel::top("pg_top")
            .exact_height(spacing::TOP_BAR_HEIGHT)
            .frame(
                Frame::none()
                    .fill(tokens::title_bar_bg())
                    .stroke(Stroke::new(1.0, colors::DIVIDER))
                    .inner_margin(Margin::symmetric(spacing::MD, 0.0)),
            )
            .show(ctx, |ui| render_top_bar(ui, &top_bar_props, actions));

        let activity_bar_props = ActivityBarProps {
            show_outline: self.show_outline,
            show_proposals: self.show_proposals,
            proposal_count: self.proposals.proposals.len(),
            show_graph: self.show_graph,
            settings_open: self.show_settings,
            locale,
        };
        egui::SidePanel::left("pg_activity_bar")
            .exact_width(spacing::ACTIVITY_BAR_WIDTH)
            .resizable(false)
            .frame(
                Frame::none()
                    .fill(tokens::activity_bar_bg())
                    .stroke(Stroke::new(1.0, colors::DIVIDER))
                    .inner_margin(Margin::symmetric(0.0, spacing::SM)),
            )
            .show(ctx, |ui| render_activity_bar(ui, &activity_bar_props, actions));

        if self.show_proposals || self.show_outline {
            egui::SidePanel::left("pg_outline")
                .default_width(spacing::OUTLINE_WIDTH)
                .min_width(220.0)
                .frame(panel_frame(Margin::same(spacing::MD)))
                .show(ctx, |ui| {
                    if self.show_proposals {
                        render_proposal_drawer(ui, &self.proposals, locale, actions);
                    } else {
                        render_tree_outline(
                            ui,
                            &self.sessions,
                            self.active_session_idx,
                            &self.doc,
                            self.selected_node.as_deref(),
                            self.link_source.as_deref(),
                            &mut self.outline_state,
                            locale,
                            actions,
                        );
                    }
                });
        }
    }
}

impl eframe::App for PromptGraphApp {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        ctx.request_repaint_after(Duration::from_millis(500));
        handle_window_resize(ctx);
        self.poll_watcher();
        let mut actions = Vec::new();
        self.handle_shortcuts(ctx, &mut actions);

        let locale = self.ui_state.locale;
        self.render_chrome_and_outline(ctx, locale, &mut actions);

        if self
            .inspected_detail
            .as_ref()
            .is_some_and(|(nid, _)| !self.doc.nodes.contains_key(nid))
        {
            self.inspected_detail = None;
        }

        self.render_main_workspace(ctx, locale, &mut actions);

        if self.show_settings {
            render_settings_modal(
                ctx,
                locale,
                &self.ui_state.theme,
                &mut self.settings_tab,
                &mut actions,
            );
        }
        for action in actions {
            self.dispatch_action(ctx, action);
        }
        self.sample_and_persist_ui_state(ctx);
    }

    fn on_exit(&mut self, _gl: Option<&eframe::glow::Context>) {
        let _ = UiStateStore::save_atomic(self.workspace_root.as_deref(), &self.ui_state);
        self.ui_state_dirty = false;
    }
}

pub(super) fn panel_frame(margin: Margin) -> Frame {
    Frame::none()
        .fill(tokens::surface_bg())
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .inner_margin(margin)
}
