use std::path::PathBuf;

use eframe::egui::{self, Frame, Margin, RichText, Rounding, ScrollArea, Stroke, Vec2};
use prompt_graph::layout::{compute_layout, GraphLayout, LayoutMode};
use prompt_graph::model::{
    AgentProposal, GraphDoc, HarnessKind, ProposalOp, SessionInfo, TurnDetail, TurnSummary,
    WorkStep, WorkStepKind,
};
use prompt_graph::store::{
    add_cross_link, create_topic, ingest_new_turns, set_active_topic, toggle_collapse, GraphStore,
};
use prompt_graph::ui::atoms::{
    ghost_pill_button, icon_button, icon_label_button, inline_text_input, live_dot_badge,
    pill_badge, primary_pill_button, search_input, section_header, styled_input, toolbar_divider,
    toolbar_group,
};
use prompt_graph::ui::i18n::Locale;
use prompt_graph::ui::icons::{icon_view, Icon};
use prompt_graph::ui::tokens::{apply_theme, colors, configure_fonts, radii, spacing};
use prompt_graph::ui::views::{detail_drawer::render_detail_drawer, AppAction};
use prompt_graph::ui::widgets::{
    render_graph_canvas, render_proposal_card, render_tree_outline, CanvasState, MarkdownCache,
    OutlineState,
};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum GalleryTab {
    IconsAndAtoms,
    TreeAndCanvas,
    ProposalsAndDrawer,
}

struct GalleryApp {
    tab: GalleryTab,
    input_sample: String,
    toggle_active: bool,
    doc: GraphDoc,
    layout: GraphLayout,
    layout_mode: LayoutMode,
    selected_node: Option<String>,
    link_source: Option<String>,
    outline_state: OutlineState,
    canvas_state: CanvasState,
    md_cache: MarkdownCache,
    proposals: Vec<AgentProposal>,
    last_event: String,
}

impl GalleryApp {
    fn new(cc: &eframe::CreationContext<'_>) -> Self {
        configure_fonts(&cc.egui_ctx);
        apply_theme(&cc.egui_ctx);

        let doc = build_gallery_doc();
        let layout = compute_layout(&doc, LayoutMode::HorizontalMindMap);
        let proposals = build_gallery_proposals();

        Self {
            tab: GalleryTab::IconsAndAtoms,
            input_sample: String::new(),
            toggle_active: true,
            doc,
            layout,
            layout_mode: LayoutMode::HorizontalMindMap,
            selected_node: Some("p_0".to_string()),
            link_source: None,
            outline_state: OutlineState::default(),
            canvas_state: CanvasState::default(),
            md_cache: MarkdownCache::default(),
            proposals,
            last_event: "就绪 · 可交互预览全部 L0~L4 组件".to_string(),
        }
    }

    fn handle_actions(&mut self, actions: Vec<AppAction>) {
        for action in actions {
            self.last_event = format!("触发动作: {action:?}");
            match action {
                AppAction::SelectNode(id) => self.selected_node = Some(id),
                AppAction::ToggleCollapse(id) => {
                    if toggle_collapse(&mut self.doc, &id).is_ok() {
                        self.layout = compute_layout(&self.doc, self.layout_mode);
                    }
                }
                AppAction::SetActiveTopic(id) => {
                    let _ = set_active_topic(&mut self.doc, &id);
                }
                AppAction::CreateChildTopic { parent_id, title } => {
                    if create_topic(&mut self.doc, &parent_id, &title).is_ok() {
                        self.layout = compute_layout(&self.doc, self.layout_mode);
                    }
                }
                AppAction::StartLinkFrom(id) => self.link_source = Some(id),
                AppAction::CancelLinkMode => self.link_source = None,
                AppAction::CompleteLink { from, to, label } => {
                    self.link_source = None;
                    if add_cross_link(&mut self.doc, &from, &to, &label).is_ok() {
                        self.layout = compute_layout(&self.doc, self.layout_mode);
                    }
                }
                AppAction::SetNodePositionOverride { node_id, pos } => {
                    if let Some(node) = self.doc.nodes.get_mut(&node_id) {
                        node.pos_override = Some(pos);
                        self.layout = compute_layout(&self.doc, self.layout_mode);
                    }
                }
                AppAction::AcceptProposal(id) | AppAction::RejectProposal(id) => {
                    self.proposals.retain(|p| p.id != id);
                }
                _ => {}
            }
        }
    }

    fn render_icons_and_atoms(&mut self, ui: &mut egui::Ui) {
        ScrollArea::vertical().show(ui, |ui| {
            section_header(ui, "L1 矢量图标库（全部 19 个纯 Painter 图标）");
            ui.add_space(spacing::SM);

            egui::Grid::new("gallery_icon_grid")
                .num_columns(6)
                .spacing(Vec2::new(spacing::MD, spacing::MD))
                .show(ui, |ui| {
                    for (idx, icon) in Icon::all().into_iter().enumerate() {
                        Frame::none()
                            .fill(colors::BG_ELEVATED)
                            .stroke(Stroke::new(1.0, colors::DIVIDER))
                            .rounding(Rounding::same(radii::MD))
                            .inner_margin(Margin::same(spacing::MD))
                            .show(ui, |ui| {
                                ui.set_min_size(Vec2::new(136.0, 68.0));
                                ui.vertical_centered(|ui| {
                                    icon_view(ui, icon, 22.0, colors::TEXT_PRIMARY);
                                    ui.add_space(6.0);
                                    ui.label(
                                        RichText::new(icon.name())
                                            .size(11.5)
                                            .color(colors::TEXT_SECONDARY),
                                    );
                                });
                            });
                        if (idx + 1) % 6 == 0 {
                            ui.end_row();
                        }
                    }
                });

            ui.add_space(spacing::LG);
            section_header(ui, "L2 原子按钮、输入框与语义徽章");
            ui.add_space(spacing::SM);

            Frame::none()
                .fill(colors::BG_ELEVATED)
                .stroke(Stroke::new(1.0, colors::DIVIDER))
                .rounding(Rounding::same(radii::LG))
                .inner_margin(Margin::same(spacing::LG))
                .show(ui, |ui| {
                    ui.horizontal_wrapped(|ui| {
                        if primary_pill_button(ui, "主操作按钮", true).clicked() {
                            self.last_event = "点击了主操作按钮".to_string();
                        }
                        let _ = primary_pill_button(ui, "禁用态", false);
                        if ghost_pill_button(ui, "激活态胶囊", self.toggle_active).clicked() {
                            self.toggle_active = !self.toggle_active;
                        }
                        let _ = ghost_pill_button(ui, "幽灵胶囊", false);
                        let _ = icon_label_button(
                            ui,
                            Icon::Sparkles,
                            "AI 提案 (4)",
                            "打开提案审批抽屉",
                            true,
                        );
                        let _ = icon_button(ui, Icon::Center, "居中适应", false);
                        let _ = icon_button(ui, Icon::Link, "连线模式", self.toggle_active);
                    });

                    ui.add_space(spacing::MD);
                    ui.horizontal(|ui| {
                        toolbar_group(ui, |ui| {
                            let _ = icon_button(ui, Icon::Undo, "撤销", false);
                            let _ = icon_button(ui, Icon::Redo, "重做", false);
                            toolbar_divider(ui);
                            let _ = icon_button(ui, Icon::Center, "居中适应", false);
                        });
                        toolbar_divider(ui);
                        search_input(ui, &mut self.input_sample, "搜索节点或主题...", 220.0);
                        inline_text_input(ui, &mut self.input_sample, "行内编辑...", 160.0);
                        styled_input(ui, &mut self.input_sample, "标准输入框...", 180.0);
                    });

                    ui.add_space(spacing::MD);
                    ui.horizontal_wrapped(|ui| {
                        live_dot_badge(ui, "Live · p18", true);
                        live_dot_badge(ui, "离线", false);
                        pill_badge(ui, "引理依赖", colors::CROSS_LINK, colors::CROSS_LINK_BG);
                        pill_badge(
                            ui,
                            "激活分支",
                            colors::NODE_ACTIVE_TOPIC,
                            colors::NODE_ACTIVE_TOPIC_BG,
                        );
                        for idx in 0..colors::BRANCH_PALETTE.len() {
                            let c = colors::branch_color(idx);
                            pill_badge(
                                ui,
                                &format!("分支 {}", idx + 1),
                                c,
                                colors::with_alpha(c, 32),
                            );
                        }
                    });
                });
        });
    }

    fn render_tree_and_canvas(&mut self, ui: &mut egui::Ui, actions: &mut Vec<AppAction>) {
        ui.horizontal(|ui| {
            let is_h = self.layout_mode == LayoutMode::HorizontalMindMap;
            if ghost_pill_button(ui, "横向导图", is_h).clicked() && !is_h {
                self.layout_mode = LayoutMode::HorizontalMindMap;
                self.layout = compute_layout(&self.doc, self.layout_mode);
                self.canvas_state.needs_fit = true;
            }
            if ghost_pill_button(ui, "纵向树", !is_h).clicked() && is_h {
                self.layout_mode = LayoutMode::VerticalTree;
                self.layout = compute_layout(&self.doc, self.layout_mode);
                self.canvas_state.needs_fit = true;
            }
            if icon_label_button(
                ui,
                if self.doc.show_cross_links { Icon::Eye } else { Icon::EyeOff },
                "跨枝连线",
                "切换显示或隐藏跨枝语义连线",
                self.doc.show_cross_links,
            )
            .clicked()
            {
                self.doc.show_cross_links = !self.doc.show_cross_links;
                self.layout = compute_layout(&self.doc, self.layout_mode);
            }
            if icon_button(ui, Icon::Center, "居中适应", false).clicked() {
                self.canvas_state.needs_fit = true;
            }
        });

        ui.add_space(spacing::SM);
        let avail = ui.available_size();
        ui.horizontal(|ui| {
            Frame::none()
                .fill(colors::BG_SURFACE)
                .stroke(Stroke::new(1.0, colors::DIVIDER))
                .rounding(Rounding::same(radii::LG))
                .inner_margin(Margin::same(spacing::MD))
                .show(ui, |ui| {
                    ui.set_min_size(Vec2::new(spacing::OUTLINE_WIDTH, (avail.y - 8.0).max(200.0)));
                    ui.set_max_width(spacing::OUTLINE_WIDTH);
                    render_tree_outline(
                        ui,
                        &[],
                        0,
                        &self.doc,
                        self.selected_node.as_deref(),
                        self.link_source.as_deref(),
                        &mut self.outline_state,
                        Locale::ZhCn,
                        actions,
                    );
                });

            Frame::none()
                .fill(colors::BG_CANVAS)
                .stroke(Stroke::new(1.0, colors::DIVIDER))
                .rounding(Rounding::same(radii::LG))
                .show(ui, |ui| {
                    render_graph_canvas(
                        ui,
                        &self.doc,
                        &self.layout,
                        self.layout_mode,
                        self.selected_node.as_deref(),
                        self.link_source.as_deref(),
                        &mut self.canvas_state,
                        Locale::ZhCn,
                        actions,
                    );
                });
        });
    }

    fn render_proposals_and_drawer(&mut self, ui: &mut egui::Ui, actions: &mut Vec<AppAction>) {
        ui.columns(2, |cols| {
            cols[0].vertical(|ui| {
                section_header(ui, "L3 Agent 提案审批卡片（4 种原子提案）");
                ui.add_space(spacing::SM);
                ScrollArea::vertical().id_salt("gallery_proposals").show(ui, |ui| {
                    for prop in &self.proposals {
                        render_proposal_card(ui, prop, Locale::ZhCn, actions);
                        ui.add_space(spacing::SM);
                    }
                });
            });

            cols[1].vertical(|ui| {
                section_header(ui, "L4 按需懒加载回答抽屉预览");
                ui.add_space(spacing::SM);
                if let Some(node) = self.doc.nodes.get("p_0") {
                    let detail = Ok(TurnDetail {
                        turn_index: 0,
                        user_prompt: node.title.clone(),
                        agent_response: "在熵正则化参数 ε > 0 时，Sinkhorn 核矩阵具有严格正性，因而梯度满足 Lipschitz 连续条件。\n\n通过隐函数定理可直接推出雅可比矩阵的谱范数上界。".to_string(),
                        tool_call_count: 3,
                        timestamp_bj: node.timestamp_bj.clone(),
                        work_steps: vec![
                            WorkStep {
                                kind: WorkStepKind::Read,
                                verb: "Analyzed".into(),
                                target: "sinkhorn.rs".into(),
                                line_hint: Some("#L35-175".into()),
                                diff_stats: None,
                                link_url: Some("file:///tmp/sinkhorn.rs#L35-L175".into()),
                                detail: None,
                            },
                            WorkStep {
                                kind: WorkStepKind::Edit,
                                verb: "Edited".into(),
                                target: "sinkhorn.rs".into(),
                                line_hint: None,
                                diff_stats: Some((33, 15)),
                                link_url: Some("file:///tmp/sinkhorn.rs".into()),
                                detail: None,
                            },
                            WorkStep {
                                kind: WorkStepKind::Command,
                                verb: "Ran".into(),
                                target: "cargo test sinkhorn".into(),
                                line_hint: None,
                                diff_stats: None,
                                link_url: None,
                                detail: Some("cargo test --lib sinkhorn_lipschitz".into()),
                            },
                        ],
                        duration_secs: Some(78),
                        segments: Vec::new(),
                        timing_source: Default::default(),
                    });
                    Frame::none()
                        .fill(colors::BG_SURFACE)
                        .stroke(Stroke::new(1.0, colors::DIVIDER))
                        .rounding(Rounding::same(radii::LG))
                        .inner_margin(Margin::same(spacing::MD))
                        .show(ui, |ui| {
                            render_detail_drawer(
                                ui,
                                node,
                                &detail,
                                &mut self.md_cache,
                                Locale::ZhCn,
                                actions,
                            )
                        });
                }
            });
        });
    }
}

impl eframe::App for GalleryApp {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        let mut actions = Vec::new();

        egui::TopBottomPanel::top("gallery_top_bar")
            .exact_height(spacing::TOP_BAR_HEIGHT)
            .frame(
                Frame::none()
                    .fill(colors::BG_SURFACE)
                    .stroke(Stroke::new(1.0, colors::DIVIDER))
                    .inner_margin(Margin::symmetric(spacing::MD, 0.0)),
            )
            .show(ctx, |ui| {
                ui.horizontal_centered(|ui| {
                    icon_view(ui, Icon::Logo, 18.0, colors::TEXT_PRIMARY);
                    ui.label(
                        RichText::new("PromptGraph Storybook")
                            .size(14.5)
                            .strong()
                            .color(colors::TEXT_PRIMARY),
                    );
                    ui.add_space(spacing::MD);
                    if ghost_pill_button(ui, "图标与原子", self.tab == GalleryTab::IconsAndAtoms)
                        .clicked()
                    {
                        self.tab = GalleryTab::IconsAndAtoms;
                    }
                    if ghost_pill_button(ui, "思维树与画布", self.tab == GalleryTab::TreeAndCanvas)
                        .clicked()
                    {
                        self.tab = GalleryTab::TreeAndCanvas;
                    }
                    if ghost_pill_button(
                        ui,
                        "提案与抽屉",
                        self.tab == GalleryTab::ProposalsAndDrawer,
                    )
                    .clicked()
                    {
                        self.tab = GalleryTab::ProposalsAndDrawer;
                    }
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        ui.label(
                            RichText::new(&self.last_event)
                                .size(11.5)
                                .color(colors::TEXT_MUTED),
                        );
                    });
                });
            });

        egui::CentralPanel::default()
            .frame(
                Frame::none()
                    .fill(colors::BG_VOID)
                    .inner_margin(Margin::same(spacing::LG)),
            )
            .show(ctx, |ui| match self.tab {
                GalleryTab::IconsAndAtoms => self.render_icons_and_atoms(ui),
                GalleryTab::TreeAndCanvas => self.render_tree_and_canvas(ui, &mut actions),
                GalleryTab::ProposalsAndDrawer => {
                    self.render_proposals_and_drawer(ui, &mut actions)
                }
            });

        self.handle_actions(actions);
    }
}

fn build_gallery_doc() -> GraphDoc {
    let mut doc = GraphStore::new_empty_doc(&SessionInfo {
        session_id: "gallery-demo".into(),
        harness: HarnessKind::Antigravity,
        title: "画廊示例会话".into(),
        source_path: PathBuf::new(),
        map_dir: PathBuf::new(),
    });
    if let Ok(t1) = create_topic(&mut doc, "t_root", "收敛性证明") {
        let _ = set_active_topic(&mut doc, &t1);
        ingest_new_turns(
            &mut doc,
            &[
                TurnSummary {
                    turn_index: 0,
                    first_line: "基于熵正则化最优传输的可微粒子滤波梯度稳定性".into(),
                    timestamp_bj: "2026-12-07 17:45:00".into(),
                    byte_offset: 0,
                    byte_len: 0,
                },
                TurnSummary {
                    turn_index: 1,
                    first_line: "构造耦合测度并推导 Sinkhorn 收缩率上界".into(),
                    timestamp_bj: "2026-12-07 17:48:00".into(),
                    byte_offset: 0,
                    byte_len: 0,
                },
            ],
        );
    }
    if let Ok(t2) = create_topic(&mut doc, "t_root", "架构与可视化") {
        let _ = set_active_topic(&mut doc, &t2);
        ingest_new_turns(
            &mut doc,
            &[TurnSummary {
                turn_index: 2,
                first_line: "使用 egui 0.29 绘制零硬编码五层思维导图画布".into(),
                timestamp_bj: "2026-12-07 17:52:00".into(),
                byte_offset: 0,
                byte_len: 0,
            }],
        );
        let _ = add_cross_link(&mut doc, "p_2", "p_0", "引理依赖");
    }
    doc
}

fn build_gallery_proposals() -> Vec<AgentProposal> {
    vec![
        AgentProposal {
            id: "gp_1".into(),
            summary: "将两轮推导归入《Sinkhorn 稳定性》子主题".into(),
            created_at: "2026-12-07 18:01:00".into(),
            op: ProposalOp::CreateTopicAndGroup {
                parent_id: "t_root".into(),
                title: "Sinkhorn 稳定性".into(),
                node_ids: vec!["p_0".into(), "p_1".into()],
            },
        },
        AgentProposal {
            id: "gp_2".into(),
            summary: "建议在 p1 与 p2 间建立跨枝连线".into(),
            created_at: "2026-12-07 18:02:00".into(),
            op: ProposalOp::AddLink {
                from: "p_1".into(),
                to: "p_2".into(),
                label: "工程验证".into(),
            },
        },
    ]
}

fn main() -> eframe::Result<()> {
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_title("PromptGraph · Component Gallery")
            .with_inner_size([1360.0, 860.0]),
        ..Default::default()
    };

    eframe::run_native(
        "PromptGraph Gallery",
        options,
        Box::new(|cc| Ok(Box::new(GalleryApp::new(cc)))),
    )
}
