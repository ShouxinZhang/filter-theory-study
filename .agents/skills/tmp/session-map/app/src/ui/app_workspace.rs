use std::time::{Duration, Instant};

use eframe::egui::{self, Align, Frame, Id, Key, Layout, Margin, Modifiers, RichText, Rounding, Stroke, Vec2};

use crate::ui::atoms::primary_pill_button;
use crate::ui::i18n::{strings, Locale};
use crate::ui::icons::{icon_view, Icon};
use crate::ui::tokens::{self, colors, radii, spacing};
use crate::ui::views::{
    detail_drawer::render_detail_drawer,
    file_viewer_drawer::render_file_viewer_drawer,
    AppAction,
};
use crate::ui::widgets::render_graph_canvas;

use super::app::{panel_frame, PromptGraphApp};

const MIN_GRAPH_CANVAS_WIDTH: f32 = 260.0;
const MIN_DETAIL_PANEL_WIDTH: f32 = 340.0;
const MIN_FILE_VIEWER_WIDTH: f32 = 360.0;
const MIN_DOCK_FALLBACK_WIDTH: f32 = 360.0;

fn is_workspace_panel_resizing(ctx: &egui::Context) -> bool {
    ctx.dragged_id().is_some_and(|id| {
        [
            Id::new("pg_file_viewer"),
            Id::new("pg_detail"),
            Id::new("pg_detail_reader"),
            Id::new("pg_right_dock"),
            Id::new("pg_outline"),
        ]
        .iter()
        .any(|p| id == p.with("__resize"))
    })
}

impl PromptGraphApp {
    pub(super) fn handle_shortcuts(&self, ctx: &egui::Context, actions: &mut Vec<AppAction>) {
        if ctx.input(|i| i.key_pressed(Key::Escape)) {
            if self.show_settings { actions.push(AppAction::ToggleSettings); }
            else if self.file_viewer.is_some() { actions.push(AppAction::CloseFileViewer); }
            else if self.link_source.is_some() { actions.push(AppAction::CancelLinkMode); }
            else if self.inspected_detail.is_some() { actions.push(AppAction::CloseDetailDrawer); }
            else if self.show_proposals { actions.push(AppAction::ToggleProposalDrawer); }
            return;
        }
        if !self.show_settings
            && (self.inspected_detail.is_some() || self.file_viewer.is_some())
        {
            let zoom_action = ctx.input_mut(|i| {
                use egui::gui_zoom::kb_shortcuts::{
                    ZOOM_IN, ZOOM_IN_SECONDARY, ZOOM_OUT, ZOOM_RESET,
                };
                if i.consume_shortcut(&ZOOM_IN) || i.consume_shortcut(&ZOOM_IN_SECONDARY) {
                    Some(AppAction::ContentZoomIn)
                } else if i.consume_shortcut(&ZOOM_OUT) {
                    Some(AppAction::ContentZoomOut)
                } else if i.consume_shortcut(&ZOOM_RESET) {
                    Some(AppAction::ContentZoomReset)
                } else {
                    None
                }
            });
            if let Some(act) = zoom_action {
                actions.push(act);
                return;
            }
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

    fn is_window_resizing(&mut self, ctx: &egui::Context) -> bool {
        let cur_w = ctx.screen_rect().width();
        if self.last_viewport_width > 0.0 && (cur_w - self.last_viewport_width).abs() > 0.5 {
            self.last_viewport_resize_at = Some(Instant::now());
        }
        self.last_viewport_width = cur_w;
        let active = self
            .last_viewport_resize_at
            .is_some_and(|t| t.elapsed() < Duration::from_millis(160));
        if active {
            ctx.request_repaint_after(Duration::from_millis(170));
        }
        active
    }

    pub(super) fn render_main_workspace(
        &mut self,
        ctx: &egui::Context,
        locale: Locale,
        actions: &mut Vec<AppAction>,
    ) {
        self.md_cache.is_panel_resizing =
            is_workspace_panel_resizing(ctx) || self.is_window_resizing(ctx);
        if self.show_graph {
            self.render_workspace_with_graph(ctx, locale, actions);
        } else {
            self.render_workspace_without_graph(ctx, locale, actions);
        }
    }

    fn render_workspace_with_graph(
        &mut self,
        ctx: &egui::Context,
        locale: Locale,
        actions: &mut Vec<AppAction>,
    ) {
        let has_detail = self
            .inspected_detail
            .as_ref()
            .is_some_and(|(nid, _)| self.doc.nodes.contains_key(nid));
        let has_file = self.file_viewer.is_some();
        let avail = ctx.available_rect().width();

        if has_detail && has_file {
            self.render_right_dock_split(ctx, avail, locale, actions);
        } else if has_file {
            let max_w = (avail - MIN_GRAPH_CANVAS_WIDTH).max(MIN_DOCK_FALLBACK_WIDTH);
            self.render_single_file_viewer_panel(ctx, max_w, locale, actions);
        } else if has_detail {
            self.render_single_detail_panel(ctx, avail, locale, actions);
        }

        egui::CentralPanel::default()
            .frame(Frame::none().fill(tokens::canvas_bg()))
            .show(ctx, |ui| {
                render_graph_canvas(
                    ui,
                    &self.doc,
                    &self.layout,
                    self.layout_mode,
                    self.selected_node.as_deref(),
                    self.link_source.as_deref(),
                    &mut self.canvas_state,
                    locale,
                    actions,
                );
            });
    }

    fn render_right_dock_split(
        &mut self,
        ctx: &egui::Context,
        avail: f32,
        locale: Locale,
        actions: &mut Vec<AppAction>,
    ) {
        let dock_max_w = (avail - MIN_GRAPH_CANVAS_WIDTH).max(MIN_DOCK_FALLBACK_WIDTH);
        let dock_min_w = 700.0_f32.min(dock_max_w);
        let dock_default_w = (avail * 0.56).clamp(720.0, 1080.0).clamp(dock_min_w, dock_max_w);

        egui::SidePanel::right("pg_right_dock")
            .resizable(true)
            .default_width(dock_default_w)
            .min_width(dock_min_w)
            .max_width(dock_max_w)
            .frame(Frame::none())
            .show(ctx, |ui| {
                let dock_w = ui.available_width();
                let file_max_w = (dock_w - MIN_DETAIL_PANEL_WIDTH).max(MIN_DETAIL_PANEL_WIDTH);
                let file_min_w = MIN_DETAIL_PANEL_WIDTH.min(file_max_w);
                let file_default_w = 540.0_f32.clamp(file_min_w, file_max_w);

                if let Some(viewer) = &mut self.file_viewer {
                    let workspace_root = self.workspace_root.as_deref();
                    egui::SidePanel::right("pg_file_viewer")
                        .resizable(true)
                        .default_width(file_default_w)
                        .min_width(file_min_w)
                        .max_width(file_max_w)
                        .frame(panel_frame(Margin::same(spacing::MD)))
                        .show_inside(ui, |ui| {
                            render_file_viewer_drawer(
                                ui,
                                viewer,
                                &mut self.md_cache,
                                workspace_root,
                                locale,
                                actions,
                            );
                        });
                }

                egui::CentralPanel::default()
                    .frame(panel_frame(Margin::same(spacing::MD)))
                    .show_inside(ui, |ui| {
                        self.render_inspected_detail_contents(ui, locale, actions);
                    });
            });
    }

    fn render_single_file_viewer_panel(
        &mut self,
        ctx: &egui::Context,
        max_w: f32,
        locale: Locale,
        actions: &mut Vec<AppAction>,
    ) {
        let Some(viewer) = &mut self.file_viewer else {
            return;
        };
        let min_w = MIN_FILE_VIEWER_WIDTH.min(max_w);
        let default_w = 540.0_f32.clamp(min_w, max_w);
        let workspace_root = self.workspace_root.as_deref();

        egui::SidePanel::right("pg_file_viewer")
            .resizable(true)
            .default_width(default_w)
            .min_width(min_w)
            .max_width(max_w)
            .frame(panel_frame(Margin::same(spacing::MD)))
            .show(ctx, |ui| {
                render_file_viewer_drawer(
                    ui,
                    viewer,
                    &mut self.md_cache,
                    workspace_root,
                    locale,
                    actions,
                );
            });
    }

    fn render_single_detail_panel(
        &mut self,
        ctx: &egui::Context,
        avail: f32,
        locale: Locale,
        actions: &mut Vec<AppAction>,
    ) {
        let max_w = (avail - MIN_GRAPH_CANVAS_WIDTH).max(MIN_DOCK_FALLBACK_WIDTH);
        let min_w = MIN_DETAIL_PANEL_WIDTH.min(max_w);
        let default_w = spacing::DRAWER_WIDTH.clamp(min_w, max_w);

        egui::SidePanel::right("pg_detail")
            .resizable(true)
            .default_width(default_w)
            .min_width(min_w)
            .max_width(max_w)
            .frame(panel_frame(Margin::same(spacing::MD)))
            .show(ctx, |ui| {
                self.render_inspected_detail_contents(ui, locale, actions);
            });
    }

    fn render_inspected_detail_contents(
        &mut self,
        ui: &mut egui::Ui,
        locale: Locale,
        actions: &mut Vec<AppAction>,
    ) {
        if let Some((nid, detail)) = &self.inspected_detail {
            if let Some(node) = self.doc.nodes.get(nid) {
                render_detail_drawer(ui, node, detail, &mut self.md_cache, locale, actions);
            }
        }
    }

    fn render_workspace_without_graph(
        &mut self,
        ctx: &egui::Context,
        locale: Locale,
        actions: &mut Vec<AppAction>,
    ) {
        let has_detail = self
            .inspected_detail
            .as_ref()
            .is_some_and(|(nid, _)| self.doc.nodes.contains_key(nid));
        let has_file = self.file_viewer.is_some();

        if has_detail && has_file {
            let avail = ctx.available_rect().width();
            let detail_max_w = (avail - MIN_FILE_VIEWER_WIDTH).max(MIN_DETAIL_PANEL_WIDTH);
            let detail_min_w = MIN_DETAIL_PANEL_WIDTH.min(detail_max_w);
            let detail_default_w = (avail * 0.44)
                .clamp(380.0, 620.0)
                .clamp(detail_min_w, detail_max_w);

            egui::SidePanel::left("pg_detail_reader")
                .resizable(true)
                .default_width(detail_default_w)
                .min_width(detail_min_w)
                .max_width(detail_max_w)
                .frame(panel_frame(Margin::same(spacing::MD)))
                .show(ctx, |ui| {
                    self.render_inspected_detail_contents(ui, locale, actions);
                });

            if let Some(viewer) = &mut self.file_viewer {
                let workspace_root = self.workspace_root.as_deref();
                egui::CentralPanel::default()
                    .frame(panel_frame(Margin::same(spacing::MD)))
                    .show(ctx, |ui| {
                        render_file_viewer_drawer(
                            ui,
                            viewer,
                            &mut self.md_cache,
                            workspace_root,
                            locale,
                            actions,
                        );
                    });
            }
            return;
        }

        if has_detail {
            egui::CentralPanel::default()
                .frame(panel_frame(Margin::same(spacing::MD)))
                .show(ctx, |ui| {
                    self.render_inspected_detail_contents(ui, locale, actions);
                });
            return;
        }

        if let Some(viewer) = &mut self.file_viewer {
            let workspace_root = self.workspace_root.as_deref();
            egui::CentralPanel::default()
                .frame(panel_frame(Margin::same(spacing::MD)))
                .show(ctx, |ui| {
                    render_file_viewer_drawer(
                        ui,
                        viewer,
                        &mut self.md_cache,
                        workspace_root,
                        locale,
                        actions,
                    );
                });
            return;
        }

        egui::CentralPanel::default()
            .frame(Frame::none().fill(tokens::canvas_bg()))
            .show(ctx, |ui| render_graph_hidden_empty_state(ui, locale, actions));
    }
}

fn render_graph_hidden_empty_state(
    ui: &mut egui::Ui,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    ui.with_layout(Layout::centered_and_justified(egui::Direction::TopDown), |ui| {
        Frame::none()
            .fill(tokens::surface_bg())
            .stroke(Stroke::new(1.0, colors::DIVIDER))
            .rounding(Rounding::same(radii::LG))
            .inner_margin(Margin::symmetric(28.0, 24.0))
            .show(ui, |ui| {
                ui.set_max_width(380.0);
                ui.with_layout(Layout::top_down(Align::Center), |ui| {
                    ui.spacing_mut().item_spacing = Vec2::new(spacing::SM, 10.0);

                    Frame::none()
                        .fill(colors::BG_ELEVATED)
                        .stroke(Stroke::new(1.0, colors::NODE_TOPIC_BORDER))
                        .rounding(Rounding::same(radii::PILL))
                        .inner_margin(Margin::same(10.0))
                        .show(ui, |ui| {
                            icon_view(ui, Icon::Logo, 22.0, colors::TEXT_SECONDARY);
                        });

                    ui.label(
                        RichText::new(s.graph_hidden_title)
                            .size(16.0)
                            .strong()
                            .color(colors::TEXT_PRIMARY),
                    );
                    ui.label(
                        RichText::new(s.graph_hidden_desc)
                            .size(13.0)
                            .color(colors::TEXT_MUTED),
                    );
                    ui.add_space(4.0);
                    if primary_pill_button(ui, s.graph_hidden_expand_btn, true).clicked() {
                        actions.push(AppAction::ToggleGraph);
                    }
                });
            });
    });
}
