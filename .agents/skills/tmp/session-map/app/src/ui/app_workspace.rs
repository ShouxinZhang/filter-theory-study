use eframe::egui::{self, Align, Frame, Layout, Margin, RichText, Rounding, Stroke, Vec2};

use crate::ui::atoms::primary_pill_button;
use crate::ui::i18n::{strings, Locale};
use crate::ui::icons::{icon_view, Icon};
use crate::ui::tokens::{colors, radii, spacing};
use crate::ui::views::{
    detail_drawer::render_detail_drawer,
    file_viewer_drawer::render_file_viewer_drawer,
    proposal_drawer::render_proposal_drawer,
    AppAction,
};
use crate::ui::widgets::render_graph_canvas;

use super::app::{panel_frame, PromptGraphApp};

impl PromptGraphApp {
    pub(super) fn render_main_workspace(
        &mut self,
        ctx: &egui::Context,
        locale: Locale,
        actions: &mut Vec<AppAction>,
    ) {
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
                        actions,
                    );
                });
        }
        if let Some((nid, detail)) = &self.inspected_detail {
            if let Some(node) = self.doc.nodes.get(nid) {
                egui::SidePanel::right("pg_detail")
                    .default_width(spacing::DRAWER_WIDTH)
                    .min_width(340.0)
                    .frame(panel_frame(Margin::same(spacing::MD)))
                    .show(ctx, |ui| {
                        render_detail_drawer(ui, node, detail, &mut self.md_cache, locale, actions);
                    });
            }
        } else if self.show_proposals {
            egui::SidePanel::right("pg_proposals")
                .default_width(spacing::DRAWER_WIDTH)
                .min_width(340.0)
                .frame(panel_frame(Margin::same(spacing::MD)))
                .show(ctx, |ui| {
                    render_proposal_drawer(ui, &self.proposals, locale, actions);
                });
        }

        egui::CentralPanel::default()
            .frame(Frame::none().fill(colors::BG_CANVAS))
            .show(ctx, |ui| {
                render_graph_canvas(
                    ui,
                    &self.doc,
                    &self.layout,
                    self.selected_node.as_deref(),
                    self.link_source.as_deref(),
                    &mut self.canvas_state,
                    locale,
                    actions,
                );
            });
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
        let has_proposals = !has_detail && self.show_proposals;
        let has_secondary = has_detail || has_proposals;

        if has_secondary {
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
                            actions,
                        );
                    });
            }
            egui::CentralPanel::default()
                .frame(panel_frame(Margin::same(spacing::MD)))
                .show(ctx, |ui| {
                    if let Some((nid, detail)) = &self.inspected_detail {
                        if let Some(node) = self.doc.nodes.get(nid) {
                            render_detail_drawer(
                                ui,
                                node,
                                detail,
                                &mut self.md_cache,
                                locale,
                                actions,
                            );
                        }
                    } else if self.show_proposals {
                        render_proposal_drawer(ui, &self.proposals, locale, actions);
                    }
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
            .frame(Frame::none().fill(colors::BG_CANVAS))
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
            .fill(colors::BG_SURFACE)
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
