use std::time::{Duration, Instant};

use eframe::egui;

use crate::store::ui_state::clamp_content_font_scale;
use crate::store::{CanvasViewState, UiStateStore};

use super::app::PromptGraphApp;

impl PromptGraphApp {
    pub(super) fn adjust_content_font_scale(&mut self, delta: f32) {
        self.set_content_font_scale(self.md_cache.font_scale + delta);
    }

    pub(super) fn set_content_font_scale(&mut self, target: f32) {
        let next = clamp_content_font_scale(target);
        if (self.md_cache.font_scale - next).abs() > 0.001
            || (self.ui_state.content_font_scale - next).abs() > 0.001
        {
            self.md_cache.font_scale = next;
            self.ui_state.content_font_scale = next;
            self.ui_state_dirty = true;
        }
    }

    pub(super) fn sample_and_persist_ui_state(&mut self, ctx: &egui::Context) {
        let (maximized, inner_rect, outer_rect) = ctx.input(|i| {
            let vp = i.viewport();
            (vp.maximized.unwrap_or(false), vp.inner_rect, vp.outer_rect)
        });

        if self.ui_state.maximized != maximized {
            self.ui_state.maximized = maximized;
            self.ui_state_dirty = true;
        }
        if !maximized {
            self.sample_window_geometry(inner_rect, outer_rect);
        }

        if self.ui_state.md_raw_mode != self.md_cache.raw_mode {
            self.ui_state.md_raw_mode = self.md_cache.raw_mode;
            self.ui_state_dirty = true;
        }
        self.sample_right_panels_state();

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

    fn sample_window_geometry(
        &mut self,
        inner_rect: Option<egui::Rect>,
        outer_rect: Option<egui::Rect>,
    ) {
        if let Some(rect) = inner_rect {
            let (w, h) = (rect.width(), rect.height());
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
            let (x, y) = (rect.min.x, rect.min.y);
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

    fn sample_right_panels_state(&mut self) {
        if self.ui_state.show_graph != self.show_graph {
            self.ui_state.show_graph = self.show_graph;
            self.ui_state_dirty = true;
        }
        if self.ui_state.show_proposals != self.show_proposals {
            self.ui_state.show_proposals = self.show_proposals;
            self.ui_state_dirty = true;
        }
        let cur_inspected = self.inspected_detail.as_ref().map(|(id, _)| id.clone());
        if self.ui_state.inspected_node_id != cur_inspected {
            self.ui_state.inspected_node_id = cur_inspected;
            self.ui_state_dirty = true;
        }
        let (cur_path, cur_range) = match &self.file_viewer {
            Some(viewer) => {
                if self.ui_state.file_viewer_raw_mode != viewer.raw_mode {
                    self.ui_state.file_viewer_raw_mode = viewer.raw_mode;
                    self.ui_state_dirty = true;
                }
                (
                    Some(viewer.current.path.to_string_lossy().to_string()),
                    viewer.current.line_range,
                )
            }
            None => (None, None),
        };
        if self.ui_state.open_file_path != cur_path
            || self.ui_state.open_file_line_range != cur_range
        {
            self.ui_state.open_file_path = cur_path;
            self.ui_state.open_file_line_range = cur_range;
            self.ui_state_dirty = true;
        }
    }
}
