mod code_view;
mod link_parser;
mod md_editor;

use std::collections::hash_map::DefaultHasher;
use std::hash::{Hash, Hasher};
use std::path::{Path, PathBuf};
use std::time::Duration;

use egui::{
    pos2, Align, Align2, Color32, CursorIcon, FontId, Frame, Key, Layout, Margin, Modifiers,
    Painter, Rect, Response, RichText, Rounding, Sense, Stroke, Ui, Vec2,
};

use crate::ui::atoms::{icon_button, pill_badge, toolbar_group, zoom_reset_pill};
use crate::ui::i18n::{fmt_history_back, strings, Locale};
use crate::ui::icons::{icon_view, Icon};
use crate::ui::tokens::{colors, radii, spacing};
use crate::ui::views::AppAction;
use crate::ui::widgets::markdown::{render_markdown_virtual_with, VirtualMdOptions};
use crate::ui::widgets::MarkdownCache;

pub use link_parser::{load_local_file, parse_local_link};
pub use md_editor::ensure_link_note_file;

use code_view::render_code_lines_view;
use link_parser::{file_extension_lower, format_breadcrumb_path};
use md_editor::{render_markdown_editor, render_save_file_button, save_file_atomic};

/// 浏览历史栈最大保留条数。
pub const MAX_HISTORY_LEN: usize = 16;
/// 复制成功提示持续时长（秒）。
const COPY_FEEDBACK_SECS: f64 = 1.8;

/// 单个已加载本地文件的预览条目。
#[derive(Debug, Clone)]
pub struct FileViewerEntry {
    pub path: PathBuf,
    pub line_range: Option<(usize, usize)>,
    pub content: Result<String, String>,
    pub truncated: bool,
}

/// 右侧 AGY 风格本地文件预览侧边栏状态（轻量无重资产，复用顶层 App 共享热缓存）。
pub struct FileViewerState {
    pub current: FileViewerEntry,
    pub history: Vec<FileViewerEntry>,
    pub raw_mode: bool,
    pub copied_at: Option<f64>,
    pub dirty: bool,
    pub saved_at: Option<f64>,
    pub scroll_to_line_pending: bool,
}

impl FileViewerState {
    pub fn new(entry: FileViewerEntry) -> Self {
        let scroll_to_line_pending = entry.line_range.is_some();
        Self {
            current: entry,
            history: Vec::new(),
            raw_mode: false,
            copied_at: None,
            dirty: false,
            saved_at: None,
            scroll_to_line_pending,
        }
    }

    /// 跳转到新文件条目，并将当前条目压入返回历史（上限 `MAX_HISTORY_LEN` 条）。
    pub fn push_entry(&mut self, next: FileViewerEntry) {
        let prev = std::mem::replace(&mut self.current, next);
        self.history.push(prev);
        if self.history.len() > MAX_HISTORY_LEN {
            let excess = self.history.len() - MAX_HISTORY_LEN;
            self.history.drain(0..excess);
        }
        self.copied_at = None;
        self.dirty = false;
        self.saved_at = None;
        self.scroll_to_line_pending = self.current.line_range.is_some();
    }

    /// 返回上一个浏览的文件条目。
    pub fn go_back(&mut self) -> bool {
        if let Some(prev) = self.history.pop() {
            self.current = prev;
            self.copied_at = None;
            self.dirty = false;
            self.saved_at = None;
            self.scroll_to_line_pending = self.current.line_range.is_some();
            true
        } else {
            false
        }
    }

    /// 将当前文件内容原子写回磁盘，成功时清空 `dirty` 并记录保存时间戳。
    pub fn save_current(&mut self, now: f64) -> bool {
        if self.current.truncated {
            return false;
        }
        let Ok(text) = &self.current.content else {
            return false;
        };
        if save_file_atomic(&self.current.path, text).is_ok() {
            self.dirty = false;
            self.saved_at = Some(now);
            true
        } else {
            false
        }
    }
}

/// 渲染 AGY 风格右侧本地文件预览侧边栏。
pub fn render_file_viewer_drawer(
    ui: &mut Ui,
    state: &mut FileViewerState,
    md_cache: &mut MarkdownCache,
    workspace_root: Option<&Path>,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let path = state.current.path.clone();
    let line_range = state.current.line_range;
    let truncated = state.current.truncated;
    let ext = file_extension_lower(&path);
    let is_markdown = matches!(ext.as_str(), "md" | "markdown");
    let editable_md = is_markdown && !truncated && state.current.content.is_ok();
    let now = ui.input(|i| i.time);
    let is_copied = check_feedback_state(ui, &mut state.copied_at, now);
    let is_saved = check_feedback_state(ui, &mut state.saved_at, now);

    let ctrl_s = editable_md
        && state.raw_mode
        && ui.input(|i| i.modifiers.matches_logically(Modifiers::COMMAND) && i.key_pressed(Key::S));

    let (copy_clicked, save_clicked, preview_clicked) = render_viewer_header(
        ui,
        state,
        &path,
        is_markdown,
        editable_md,
        is_copied,
        is_saved,
        md_cache.font_scale,
        locale,
        actions,
    );
    if (save_clicked || ctrl_s || (preview_clicked && state.dirty)) && state.save_current(now) {
        ui.ctx().request_repaint_after(Duration::from_secs_f64(COPY_FEEDBACK_SECS));
    }
    if preview_clicked {
        state.raw_mode = false;
        state.scroll_to_line_pending = line_range.is_some();
    }
    if copy_clicked {
        if let Ok(text) = &state.current.content {
            ui.ctx().copy_text(text.clone());
            state.copied_at = Some(now);
            ui.ctx().request_repaint_after(Duration::from_secs_f64(COPY_FEEDBACK_SECS));
        }
    }

    ui.add_space(spacing::XS + 1.0);
    render_viewer_breadcrumb(ui, &path, workspace_root, truncated, locale);
    ui.add_space(spacing::XS + 2.0);
    ui.separator();
    ui.add_space(spacing::SM);

    render_viewer_body(
        ui,
        state,
        &path,
        &ext,
        is_markdown,
        line_range,
        truncated,
        md_cache,
        locale,
        actions,
    );
}

#[allow(clippy::too_many_arguments)]
fn render_viewer_body(
    ui: &mut Ui,
    state: &mut FileViewerState,
    path: &Path,
    ext: &str,
    is_markdown: bool,
    line_range: Option<(usize, usize)>,
    truncated: bool,
    md_cache: &mut MarkdownCache,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let avail_size = ui.available_size().max(Vec2::splat(1.0));
    let (body_rect, _) = ui.allocate_exact_size(avail_size, Sense::hover());
    let mut body_ui = ui.new_child(
        egui::UiBuilder::new()
            .max_rect(body_rect)
            .layout(Layout::top_down(Align::Min)),
    );
    body_ui.set_clip_rect(body_rect.intersect(ui.clip_rect()));

    let font_scale = md_cache.font_scale;
    match &mut state.current.content {
        Err(err_msg) => render_error_card(&mut body_ui, path, err_msg, font_scale, locale),
        Ok(text) if is_markdown && !state.raw_mode => {
            render_markdown_preview(&mut body_ui, path, text, md_cache, actions);
        }
        Ok(text) if is_markdown && state.raw_mode && !truncated => {
            render_markdown_editor(&mut body_ui, path, text, &mut state.dirty, font_scale);
        }
        Ok(text) => {
            render_code_lines_view(
                &mut body_ui,
                path,
                ext,
                text.as_str(),
                line_range,
                state.raw_mode,
                md_cache,
                &mut state.scroll_to_line_pending,
            );
        }
    }
}

fn check_feedback_state(ui: &Ui, ts_slot: &mut Option<f64>, now: f64) -> bool {
    match *ts_slot {
        Some(ts) if (now - ts) < COPY_FEEDBACK_SECS => {
            let remaining = (COPY_FEEDBACK_SECS - (now - ts)).max(0.05);
            ui.ctx().request_repaint_after(Duration::from_secs_f64(remaining));
            true
        }
        Some(_) => {
            *ts_slot = None;
            false
        }
        None => false,
    }
}

#[allow(clippy::too_many_arguments)]
fn render_viewer_header(
    ui: &mut Ui,
    state: &mut FileViewerState,
    path: &Path,
    is_markdown: bool,
    editable_md: bool,
    is_copied: bool,
    is_saved: bool,
    font_scale: f32,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) -> (bool, bool, bool) {
    let s = strings(locale);
    let line_range = state.current.line_range;
    let has_content = state.current.content.is_ok();
    let file_name = path
        .file_name()
        .and_then(|n| n.to_str())
        .map(str::to_owned)
        .unwrap_or_else(|| path.display().to_string());
    let (mut copy_clicked, mut save_clicked, mut preview_clicked) = (false, false, false);

    let row_height = ui.spacing().interact_size.y.max(24.0);
    let row_size = Vec2::new(ui.available_width().max(1.0), row_height);
    ui.allocate_ui_with_layout(row_size, Layout::right_to_left(Align::Center), |ui| {
        ui.spacing_mut().item_spacing.x = spacing::SM;

        if icon_button(ui, Icon::Close, s.file_viewer_close_tip, false).clicked() {
            actions.push(AppAction::CloseFileViewer);
        }
        if has_content && render_copy_file_button(ui, is_copied, locale) {
            copy_clicked = true;
        }
        if editable_md && render_save_file_button(ui, state.dirty, is_saved, locale) {
            save_clicked = true;
        }
        if zoom_reset_pill(ui, font_scale) {
            actions.push(AppAction::ContentZoomReset);
        }
        preview_clicked = render_mode_toggle(ui, state, is_markdown, line_range.is_some(), locale);

        render_viewer_header_title(
            ui,
            path,
            &file_name,
            is_markdown,
            line_range,
            state.history.len(),
            locale,
            actions,
        );
    });

    (copy_clicked, save_clicked, preview_clicked)
}

#[allow(clippy::too_many_arguments)]
fn render_viewer_header_title(
    ui: &mut Ui,
    path: &Path,
    file_name: &str,
    is_markdown: bool,
    line_range: Option<(usize, usize)>,
    history_len: usize,
    locale: Locale,
    actions: &mut Vec<AppAction>,
) {
    let s = strings(locale);
    ui.with_layout(Layout::left_to_right(Align::Center), |ui| {
        ui.set_clip_rect(ui.max_rect().intersect(ui.clip_rect()));
        ui.spacing_mut().item_spacing.x = spacing::SM;

        let can_go_back = history_len > 0;
        ui.add_enabled_ui(can_go_back, |ui| {
            let tip = if can_go_back {
                fmt_history_back(locale, history_len)
            } else {
                s.file_viewer_no_history_tip.to_string()
            };
            if icon_button(ui, Icon::Undo, &tip, false).clicked() {
                actions.push(AppAction::FileViewerBack);
            }
        });

        let file_icon = if is_markdown { Icon::Prompt } else { Icon::Code };
        icon_view(ui, file_icon, 15.0, colors::NODE_ACTIVE_TOPIC);

        let badge = line_range.map(|(start, end)| {
            if start == end {
                format!("L{start}")
            } else {
                format!("L{start}-L{end}")
            }
        });
        let badge_reserve = badge.as_ref().map_or(0.0, |b| b.len() as f32 * 6.8 + 24.0);
        let max_name_w = (ui.available_width() - badge_reserve).max(24.0);
        ui.scope(|ui| {
            ui.set_max_width(max_name_w);
            ui.add(
                egui::Label::new(
                    RichText::new(file_name).size(14.5).strong().color(colors::TEXT_PRIMARY),
                )
                .truncate(),
            )
            .on_hover_text(path.display().to_string());
        });

        if let Some(badge) = badge {
            pill_badge(ui, &badge, colors::NODE_ACTIVE_TOPIC, colors::NODE_ACTIVE_TOPIC_BG);
        }
    });
}

fn render_mode_toggle(
    ui: &mut Ui,
    state: &mut FileViewerState,
    is_markdown: bool,
    has_line_range: bool,
    locale: Locale,
) -> bool {
    let s = strings(locale);
    let mut preview_clicked = false;
    toolbar_group(ui, |ui| {
        let is_raw = state.raw_mode;
        let raw_tip = if is_markdown {
            s.file_viewer_md_raw_tip
        } else {
            s.file_viewer_raw_tip
        };
        if viewer_segment_button(ui, s.file_viewer_mode_raw, is_raw)
            .on_hover_text(raw_tip)
            .clicked()
        {
            state.raw_mode = true;
            state.scroll_to_line_pending = has_line_range;
        }
        let preview_tip = if is_markdown {
            s.file_viewer_md_preview_tip
        } else {
            s.file_viewer_code_preview_tip
        };
        if viewer_segment_button(ui, s.file_viewer_mode_preview, !is_raw)
            .on_hover_text(preview_tip)
            .clicked()
        {
            preview_clicked = true;
        }
    });
    preview_clicked
}

fn render_viewer_breadcrumb(
    ui: &mut Ui,
    path: &Path,
    workspace_root: Option<&Path>,
    truncated: bool,
    locale: Locale,
) {
    let s = strings(locale);
    let display_path = format_breadcrumb_path(path, workspace_root);
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::SM;
        ui.add(
            egui::Label::new(
                RichText::new(&display_path).size(11.5).monospace().color(colors::TEXT_MUTED),
            )
            .truncate()
            .selectable(true),
        )
        .on_hover_text(path.display().to_string());

        if truncated {
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                pill_badge(ui, s.file_viewer_truncated_badge, colors::CROSS_LINK, colors::CROSS_LINK_BG);
            });
        }
    });
}

fn render_markdown_preview(
    ui: &mut Ui,
    path: &Path,
    text: &str,
    md_cache: &mut MarkdownCache,
    actions: &mut Vec<AppAction>,
) {
    let mut clicked_links = Vec::new();
    let card = Frame::none()
        .fill(colors::TOOLBAR_GROUP_BG)
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(Rounding::same(radii::LG))
        .inner_margin(Margin::symmetric(spacing::LG, spacing::MD + 2.0));
    let opts = VirtualMdOptions { frame: Some(card), bottom_padding: spacing::LG };
    let mut hasher = DefaultHasher::new();
    path.hash(&mut hasher);
    let doc_key = hasher.finish();
    {
        let _perf = crate::ui::perf::scope("md_file_viewer");
        let scroll_id = ("file_viewer_md_scroll", path);
        let stats = render_markdown_virtual_with(
            ui, scroll_id, doc_key, text, md_cache, &mut clicked_links, &opts,
        );
        crate::ui::perf::note("md_file_viewer", || stats.summary());
    }

    if !clicked_links.is_empty() {
        let base_dir = path.parent().map(Path::to_path_buf);
        for url in clicked_links {
            actions.push(AppAction::OpenLocalLink { url, base_dir: base_dir.clone() });
        }
    }
}

fn render_error_card(
    ui: &mut Ui,
    path: &Path,
    err_msg: &str,
    font_scale: f32,
    locale: Locale,
) {
    let s = strings(locale);
    let card = Frame::none()
        .fill(colors::with_alpha(colors::DANGER, 22))
        .stroke(Stroke::new(1.0, colors::with_alpha(colors::DANGER, 180)))
        .rounding(Rounding::same(radii::LG))
        .inner_margin(Margin::symmetric(spacing::LG, spacing::MD))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.label(
                RichText::new(s.file_viewer_error_title)
                    .size(13.5 * font_scale)
                    .strong()
                    .color(colors::DANGER),
            );
            ui.add_space(spacing::XS + 2.0);
            ui.add(
                egui::Label::new(
                    RichText::new(err_msg)
                        .size(12.5 * font_scale)
                        .color(colors::TEXT_SECONDARY),
                )
                .wrap()
                .selectable(true),
            );
            ui.add_space(spacing::SM);
            ui.add(
                egui::Label::new(
                    RichText::new(path.display().to_string())
                        .size(11.5 * font_scale)
                        .monospace()
                        .color(colors::TEXT_MUTED),
                )
                .wrap()
                .selectable(true),
            );
        });
    if ui.is_rect_visible(card.response.rect) {
        paint_top_highlight(ui.painter(), card.response.rect, radii::LG);
    }
}

/// 顶部双段胶囊切换按钮（风格与 `detail_drawer.rs` 一致）。
fn viewer_segment_button(ui: &mut Ui, label: &str, active: bool) -> Response {
    let font = FontId::proportional(11.5);
    let galley = ui
        .painter()
        .layout_no_wrap(label.to_owned(), font.clone(), colors::TEXT_PRIMARY);
    let desired = Vec2::new((galley.size().x + 16.0).max(42.0), 22.0);
    let (rect, response) = ui.allocate_exact_size(desired, Sense::click());

    if response.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    if ui.is_rect_visible(rect) {
        let hovered = response.hovered();
        let pressed = response.is_pointer_button_down_on();
        let (bg, fg, draw_highlight) = if active {
            let bg = if pressed {
                colors::PILL_ACTIVE_PRESS
            } else if hovered {
                colors::PILL_ACTIVE_HOVER
            } else {
                colors::PILL_ACTIVE_BG
            };
            (bg, colors::PILL_ACTIVE_FG, false)
        } else if pressed {
            (colors::BG_PRESS, colors::TEXT_PRIMARY, false)
        } else if hovered {
            (colors::BG_HOVER, colors::TEXT_PRIMARY, true)
        } else {
            (Color32::TRANSPARENT, colors::PILL_INACTIVE_FG, false)
        };

        let painter = ui.painter();
        if bg != Color32::TRANSPARENT {
            painter.rect_filled(rect, Rounding::same(radii::PILL), bg);
        }
        if draw_highlight {
            paint_top_highlight(painter, rect, rect.height() * 0.45);
        }
        painter.text(rect.center(), Align2::CENTER_CENTER, label, font, fg);
    }

    response
}

/// 顶部「复制全文」紧凑按钮。
fn render_copy_file_button(ui: &mut Ui, is_copied: bool, locale: Locale) -> bool {
    let s = strings(locale);
    let (icon, label, fg) = if is_copied {
        (Icon::Check, s.file_viewer_copied, colors::LIVE_GREEN)
    } else {
        (Icon::Copy, s.file_viewer_copy, colors::TEXT_MUTED)
    };
    let bg = if is_copied { colors::BG_ELEVATED } else { colors::BG_PILL };

    let resp = Frame::none()
        .fill(bg)
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(Rounding::same(radii::SM))
        .inner_margin(Margin::symmetric(spacing::SM, 2.5))
        .show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = spacing::XS;
                icon_view(ui, icon, 12.0, fg);
                ui.label(RichText::new(label).size(11.0).color(fg));
            });
        })
        .response
        .interact(Sense::click());

    if resp.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    resp.on_hover_text(s.file_viewer_copy_tip).clicked()
}

#[inline]
fn paint_top_highlight(painter: &Painter, rect: Rect, inset_x: f32) {
    let x0 = rect.left() + inset_x;
    let x1 = rect.right() - inset_x;
    if x1 > x0 {
        let y = rect.top() + 1.0;
        painter.line_segment(
            [pos2(x0, y), pos2(x1, y)],
            Stroke::new(1.0, colors::TOP_HIGHLIGHT),
        );
    }
}
