use std::fs::File;
use std::io::Read;
use std::path::{Component, Path, PathBuf};
use std::time::Duration;

use egui::text::LayoutJob;
use egui::{
    pos2, vec2, Align, Align2, Color32, CursorIcon, FontId, Frame, Layout, Margin, Painter, Rect,
    Response, RichText, Rounding, ScrollArea, Sense, Stroke, TextFormat, Ui, Vec2,
};

use crate::ui::atoms::{icon_button, pill_badge, toolbar_group};
use crate::ui::i18n::{fmt_history_back, strings, Locale};
use crate::ui::icons::{icon_view, Icon};
use crate::ui::tokens::{colors, radii, spacing};
use crate::ui::views::AppAction;
use crate::ui::widgets::{render_markdown_with_links, MarkdownCache};

/// 本地预览单文件最大读取字节数（2 MiB）。
const MAX_FILE_BYTES: usize = 2 * 1024 * 1024;
/// 二进制文件探测窗口（前 4 KiB）。
const BINARY_PROBE_BYTES: usize = 4096;
/// 浏览历史栈最大保留条数。
pub const MAX_HISTORY_LEN: usize = 16;
/// 复制成功提示持续时长（秒）。
const COPY_FEEDBACK_SECS: f64 = 1.8;
/// 代码/原文视图单行固定高度（便于虚拟滚动与精准跳转）。
const CODE_ROW_HEIGHT: f32 = 19.0;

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
        self.scroll_to_line_pending = self.current.line_range.is_some();
    }

    /// 返回上一个浏览的文件条目。
    pub fn go_back(&mut self) -> bool {
        if let Some(prev) = self.history.pop() {
            self.current = prev;
            self.copied_at = None;
            self.scroll_to_line_pending = self.current.line_range.is_some();
            true
        } else {
            false
        }
    }
}

/// 解析本地链接（支持 `file://`、绝对路径、相对路径、UTF-8 百分号编码与 `#L63` / `#L10-L20` / `#L10-20` 行号锚点）。
pub fn parse_local_link(
    raw_url: &str,
    base_dir: Option<&Path>,
    workspace_root: Option<&Path>,
) -> Option<(PathBuf, Option<(usize, usize)>)> {
    let trimmed = raw_url.trim();
    if trimmed.is_empty() || trimmed.starts_with('#') {
        return None;
    }

    let lower = trimmed.to_ascii_lowercase();
    if lower.starts_with("http://") || lower.starts_with("https://") || lower.starts_with("mailto:")
    {
        return None;
    }

    let (path_part, fragment) = match trimmed.split_once('#') {
        Some((p, f)) => (p, Some(f)),
        None => (trimmed, None),
    };
    if path_part.is_empty() {
        return None;
    }

    let line_range = fragment.and_then(parse_line_range);

    let stripped = strip_file_scheme(path_part);
    if stripped.is_empty() {
        return None;
    }

    let decoded = percent_decode_utf8(stripped);
    if decoded.is_empty() {
        return None;
    }

    let candidate = PathBuf::from(&decoded);
    let resolved = if candidate.is_absolute() {
        normalize_path(&candidate)
    } else {
        resolve_relative_path(&candidate, base_dir, workspace_root)
    };

    Some((resolved, line_range))
}

/// 读取本地文件（限制最大 2 MiB，按 UTF-8 字符边界安全截断，并检测前 4 KiB 是否含 `\0` 二进制字节）。
pub fn load_local_file(path: &Path, line_range: Option<(usize, usize)>) -> FileViewerEntry {
    load_local_file_with_limit(path, line_range, MAX_FILE_BYTES)
}

fn load_local_file_with_limit(
    path: &Path,
    line_range: Option<(usize, usize)>,
    max_bytes: usize,
) -> FileViewerEntry {
    let mut file = match File::open(path) {
        Ok(f) => f,
        Err(err) => {
            return FileViewerEntry {
                path: path.to_path_buf(),
                line_range,
                content: Err(format!("无法读取文件：{err}")),
                truncated: false,
            };
        }
    };

    let mut buf = Vec::new();
    let limit = max_bytes.saturating_add(1) as u64;
    if let Err(err) = file.by_ref().take(limit).read_to_end(&mut buf) {
        return FileViewerEntry {
            path: path.to_path_buf(),
            line_range,
            content: Err(format!("读取文件内容失败：{err}")),
            truncated: false,
        };
    }

    let truncated = buf.len() > max_bytes;
    if truncated {
        buf.truncate(max_bytes);
    }

    let probe_len = buf.len().min(BINARY_PROBE_BYTES);
    if buf[..probe_len].contains(&0u8) {
        return FileViewerEntry {
            path: path.to_path_buf(),
            line_range,
            content: Err("检测到二进制文件（包含 NUL 字节），不支持文本预览。".to_string()),
            truncated: false,
        };
    }

    // 若因长度上限截断，确保不会把尾部多字节 UTF-8 字符劈成半截。
    if truncated {
        if let Err(err) = std::str::from_utf8(&buf) {
            if err.error_len().is_none() {
                buf.truncate(err.valid_up_to());
            }
        }
    }

    let text = match String::from_utf8(buf) {
        Ok(s) => s,
        Err(err) => String::from_utf8_lossy(err.as_bytes()).into_owned(),
    };

    FileViewerEntry {
        path: path.to_path_buf(),
        line_range,
        content: Ok(text),
        truncated,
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
    let s = strings(locale);
    let path = state.current.path.clone();
    let line_range = state.current.line_range;
    let truncated = state.current.truncated;
    let ext = file_extension_lower(&path);
    let is_markdown = matches!(ext.as_str(), "md" | "markdown");
    let file_name = path
        .file_name()
        .and_then(|n| n.to_str())
        .map(str::to_owned)
        .unwrap_or_else(|| path.display().to_string());

    let now = ui.input(|i| i.time);
    let is_copied = match state.copied_at {
        Some(ts) if (now - ts) < COPY_FEEDBACK_SECS => {
            let remaining = (COPY_FEEDBACK_SECS - (now - ts)).max(0.05);
            ui.ctx()
                .request_repaint_after(Duration::from_secs_f64(remaining));
            true
        }
        Some(ts) if (now - ts) >= COPY_FEEDBACK_SECS => {
            state.copied_at = None;
            false
        }
        _ => false,
    };

    let has_content = state.current.content.is_ok();
    let mut copy_clicked = false;

    // ── 1. 顶部标题栏 ──
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::SM;

        let can_go_back = !state.history.is_empty();
        ui.add_enabled_ui(can_go_back, |ui| {
            let tip = if can_go_back {
                fmt_history_back(locale, state.history.len())
            } else {
                s.file_viewer_no_history_tip.to_string()
            };
            if icon_button(ui, Icon::Undo, &tip, false).clicked() {
                actions.push(AppAction::FileViewerBack);
            }
        });

        let file_icon = if is_markdown { Icon::Prompt } else { Icon::Code };
        icon_view(ui, file_icon, 15.0, colors::NODE_ACTIVE_TOPIC);

        ui.add(
            egui::Label::new(
                RichText::new(&file_name)
                    .size(14.5)
                    .strong()
                    .color(colors::TEXT_PRIMARY),
            )
            .truncate(),
        )
        .on_hover_text(path.display().to_string());

        if let Some((start, end)) = line_range {
            let badge = if start == end {
                format!("L{start}")
            } else {
                format!("L{start}-L{end}")
            };
            pill_badge(
                ui,
                &badge,
                colors::NODE_ACTIVE_TOPIC,
                colors::NODE_ACTIVE_TOPIC_BG,
            );
        }

        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            ui.spacing_mut().item_spacing.x = spacing::SM;

            if icon_button(ui, Icon::Close, s.file_viewer_close_tip, false).clicked() {
                actions.push(AppAction::CloseFileViewer);
            }

            if has_content && render_copy_file_button(ui, is_copied, locale) {
                copy_clicked = true;
            }

            // right_to_left 下先放「原文」再放「预览」，视觉从左到右为 [ 预览 | 原文 ]
            toolbar_group(ui, |ui| {
                let is_raw = state.raw_mode;
                if viewer_segment_button(ui, s.file_viewer_mode_raw, is_raw)
                    .on_hover_text(s.file_viewer_raw_tip)
                    .clicked()
                {
                    state.raw_mode = true;
                    state.scroll_to_line_pending = line_range.is_some();
                }
                if viewer_segment_button(ui, s.file_viewer_mode_preview, !is_raw)
                    .on_hover_text(if is_markdown {
                        s.file_viewer_md_preview_tip
                    } else {
                        s.file_viewer_code_preview_tip
                    })
                    .clicked()
                {
                    state.raw_mode = false;
                    state.scroll_to_line_pending = line_range.is_some();
                }
            });
        });
    });

    if copy_clicked {
        if let Ok(text) = &state.current.content {
            ui.ctx().copy_text(text.clone());
            state.copied_at = Some(now);
            ui.ctx()
                .request_repaint_after(Duration::from_secs_f64(COPY_FEEDBACK_SECS));
        }
    }

    ui.add_space(spacing::XS + 1.0);

    // ── 2. 次级面包屑栏 ──
    let display_path = format_breadcrumb_path(&path, workspace_root);
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::SM;
        ui.add(
            egui::Label::new(
                RichText::new(&display_path)
                    .size(11.5)
                    .monospace()
                    .color(colors::TEXT_MUTED),
            )
            .truncate()
            .selectable(true),
        )
        .on_hover_text(path.display().to_string());

        if truncated {
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                pill_badge(
                    ui,
                    s.file_viewer_truncated_badge,
                    colors::CROSS_LINK,
                    colors::CROSS_LINK_BG,
                );
            });
        }
    });

    ui.add_space(spacing::XS + 2.0);
    ui.separator();
    ui.add_space(spacing::SM);

    // ── 3. 正文渲染区 ──
    match &state.current.content {
        Err(err_msg) => {
            render_error_card(ui, &path, err_msg, locale);
        }
        Ok(text) => {
            if is_markdown && !state.raw_mode {
                let mut clicked_links = Vec::new();
                ScrollArea::vertical()
                    .id_salt(("file_viewer_md_scroll", &path))
                    .auto_shrink([false, false])
                    .show(ui, |ui| {
                        Frame::none()
                            .fill(colors::TOOLBAR_GROUP_BG)
                            .stroke(Stroke::new(1.0, colors::DIVIDER))
                            .rounding(Rounding::same(radii::LG))
                            .inner_margin(Margin::symmetric(spacing::LG, spacing::MD + 2.0))
                            .show(ui, |ui| {
                                ui.set_width(ui.available_width());
                                render_markdown_with_links(
                                    ui,
                                    text,
                                    md_cache,
                                    &mut clicked_links,
                                );
                            });
                        ui.add_space(spacing::LG);
                    });

                if !clicked_links.is_empty() {
                    let base_dir = path.parent().map(Path::to_path_buf);
                    for url in clicked_links {
                        actions.push(AppAction::OpenLocalLink {
                            url,
                            base_dir: base_dir.clone(),
                        });
                    }
                }
            } else {
                let text_owned = text.clone();
                render_code_lines_view(
                    ui,
                    &path,
                    &ext,
                    &text_owned,
                    line_range,
                    state.raw_mode,
                    md_cache,
                    &mut state.scroll_to_line_pending,
                );
            }
        }
    }
}

/// 渲染带左侧定宽行号列、目标行底色高亮、语法高亮/原文双模式与横纵双向滚动的代码区。
#[allow(clippy::too_many_arguments)]
fn render_code_lines_view(
    ui: &mut Ui,
    path: &Path,
    ext: &str,
    content: &str,
    line_range: Option<(usize, usize)>,
    raw_mode: bool,
    md_cache: &mut MarkdownCache,
    scroll_to_line_pending: &mut bool,
) {
    let lines: Vec<&str> = if content.is_empty() {
        vec![""]
    } else {
        content.lines().collect()
    };
    let total_lines = lines.len();
    let digits = total_lines.max(1).to_string().len().max(3);
    let gutter_width = (digits as f32) * 7.8 + 16.0;
    let font_id = FontId::monospace(12.2);

    Frame::none()
        .fill(colors::BG_CANVAS)
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(Rounding::same(radii::MD))
        .inner_margin(Margin::symmetric(0.0, spacing::SM))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.set_min_height(ui.available_height());

            let mut scroll = ScrollArea::both()
                .id_salt(("file_viewer_code_scroll", path, raw_mode))
                .auto_shrink([false, false]);

            if *scroll_to_line_pending {
                if let Some((start, _)) = line_range {
                    let row_step = CODE_ROW_HEIGHT + ui.spacing().item_spacing.y;
                    let target_y = ((start.saturating_sub(1) as f32) * row_step - 120.0).max(0.0);
                    scroll = scroll.vertical_scroll_offset(target_y);
                }
                *scroll_to_line_pending = false;
            }

            scroll.show_rows(ui, CODE_ROW_HEIGHT, total_lines, |ui, row_range| {
                ui.spacing_mut().item_spacing.y = 0.0;

                for idx in row_range {
                    let line_no = idx + 1;
                    let line_text = lines.get(idx).copied().unwrap_or("");
                    let is_highlighted =
                        line_range.is_some_and(|(s, e)| line_no >= s && line_no <= e);

                    let row_bg = if is_highlighted {
                        colors::NODE_ACTIVE_TOPIC_BG
                    } else {
                        Color32::TRANSPARENT
                    };

                    let row_resp = Frame::none()
                        .fill(row_bg)
                        .inner_margin(Margin::symmetric(spacing::SM, 0.0))
                        .show(ui, |ui| {
                            ui.set_min_height(CODE_ROW_HEIGHT);
                            ui.horizontal(|ui| {
                                ui.spacing_mut().item_spacing.x = spacing::SM;

                                // 左侧定宽行号列（右对齐）
                                let num_color = if is_highlighted {
                                    colors::NODE_ACTIVE_TOPIC
                                } else {
                                    colors::TEXT_MUTED
                                };
                                let num_str = format!("{line_no:>digits$}");
                                ui.add_sized(
                                    vec2(gutter_width, CODE_ROW_HEIGHT),
                                    egui::Label::new(
                                        RichText::new(num_str)
                                            .font(font_id.clone())
                                            .color(num_color),
                                    ),
                                );

                                // 行号与正文之间的细竖线
                                let (_, sep_rect) =
                                    ui.allocate_space(vec2(1.0, CODE_ROW_HEIGHT));
                                if ui.is_rect_visible(sep_rect) {
                                    ui.painter().line_segment(
                                        [sep_rect.center_top(), sep_rect.center_bottom()],
                                        Stroke::new(1.0, colors::with_alpha(colors::DIVIDER, 180)),
                                    );
                                }

                                // 代码正文：预览模式用 syntect 高亮，原文模式等宽纯色
                                let mut job = LayoutJob::default();
                                job.wrap.max_width = f32::INFINITY;
                                if raw_mode || ext.is_empty() {
                                    job.append(
                                        line_text,
                                        0.0,
                                        TextFormat::simple(font_id.clone(), colors::TEXT_PRIMARY),
                                    );
                                } else {
                                    let spans = md_cache.code.highlight_spans(ext, line_text);
                                    if spans.is_empty() {
                                        job.append(
                                            "",
                                            0.0,
                                            TextFormat::simple(
                                                font_id.clone(),
                                                colors::TEXT_PRIMARY,
                                            ),
                                        );
                                    } else {
                                        for (segment, color) in spans {
                                            job.append(
                                                &segment,
                                                0.0,
                                                TextFormat::simple(font_id.clone(), color),
                                            );
                                        }
                                    }
                                }

                                ui.add(egui::Label::new(job).selectable(true));
                            });
                        })
                        .response;

                    if is_highlighted && ui.is_rect_visible(row_resp.rect) {
                        let bar = Rect::from_min_max(
                            pos2(row_resp.rect.left(), row_resp.rect.top()),
                            pos2(row_resp.rect.left() + 2.5, row_resp.rect.bottom()),
                        );
                        ui.painter()
                            .rect_filled(bar, Rounding::ZERO, colors::NODE_ACTIVE_TOPIC);
                    }
                }
            });
        });
}

fn render_error_card(ui: &mut Ui, path: &Path, err_msg: &str, locale: Locale) {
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
                    .size(13.5)
                    .strong()
                    .color(colors::DANGER),
            );
            ui.add_space(spacing::XS + 2.0);
            ui.add(
                egui::Label::new(
                    RichText::new(err_msg)
                        .size(12.5)
                        .color(colors::TEXT_SECONDARY),
                )
                .wrap()
                .selectable(true),
            );
            ui.add_space(spacing::SM);
            ui.add(
                egui::Label::new(
                    RichText::new(path.display().to_string())
                        .size(11.5)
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

    let bg = if is_copied {
        colors::BG_ELEVATED
    } else {
        colors::BG_PILL
    };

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

fn format_breadcrumb_path(path: &Path, workspace_root: Option<&Path>) -> String {
    if let Some(root) = workspace_root {
        if let Ok(rel) = path.strip_prefix(root) {
            let s = rel.to_string_lossy();
            if !s.is_empty() {
                return s.into_owned();
            }
        }
    }
    path.display().to_string()
}

fn file_extension_lower(path: &Path) -> String {
    path.extension()
        .and_then(|e| e.to_str())
        .map(|s| s.to_ascii_lowercase())
        .unwrap_or_default()
}

fn strip_file_scheme(raw: &str) -> &str {
    let lower = raw.to_ascii_lowercase();
    if lower.starts_with("file://localhost/") {
        &raw["file://localhost".len()..]
    } else if lower.starts_with("file://") {
        &raw["file://".len()..]
    } else {
        raw
    }
}

/// 解析 `#L63` / `#L10-L20` / `#L10-20` 行号锚点；非行号锚点返回 `None`。
fn parse_line_range(fragment: &str) -> Option<(usize, usize)> {
    let frag = fragment.trim();
    let rest = frag.strip_prefix('L').or_else(|| frag.strip_prefix('l'))?;
    if rest.is_empty() {
        return None;
    }

    if let Some((start_s, end_s)) = rest.split_once('-') {
        let start = start_s.parse::<usize>().ok()?;
        let end_clean = end_s
            .strip_prefix('L')
            .or_else(|| end_s.strip_prefix('l'))
            .unwrap_or(end_s);
        let end = end_clean.parse::<usize>().ok()?;
        if start == 0 || end == 0 {
            return None;
        }
        Some(if start <= end {
            (start, end)
        } else {
            (end, start)
        })
    } else {
        let line = rest.parse::<usize>().ok()?;
        (line > 0).then_some((line, line))
    }
}

/// UTF-8 安全的 URL 百分号解码（如 `%E6%9D%A1%E4%BB%B6` → `条件`，`%20` → 空格）。
fn percent_decode_utf8(input: &str) -> String {
    let bytes = input.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0usize;
    while i < bytes.len() {
        if bytes[i] == b'%' && i + 2 < bytes.len() {
            if let (Some(hi), Some(lo)) = (hex_val(bytes[i + 1]), hex_val(bytes[i + 2])) {
                out.push((hi << 4) | lo);
                i += 3;
                continue;
            }
        }
        out.push(bytes[i]);
        i += 1;
    }
    match String::from_utf8(out) {
        Ok(s) => s,
        Err(err) => String::from_utf8_lossy(err.as_bytes()).into_owned(),
    }
}

#[inline]
fn hex_val(b: u8) -> Option<u8> {
    match b {
        b'0'..=b'9' => Some(b - b'0'),
        b'a'..=b'f' => Some(b - b'a' + 10),
        b'A'..=b'F' => Some(b - b'A' + 10),
        _ => None,
    }
}

fn resolve_relative_path(
    rel: &Path,
    base_dir: Option<&Path>,
    workspace_root: Option<&Path>,
) -> PathBuf {
    let base_candidate = base_dir.map(|b| normalize_path(&b.join(rel)));
    if let Some(ref p) = base_candidate {
        if p.exists() {
            return p.clone();
        }
    }

    let root_candidate = workspace_root.map(|r| normalize_path(&r.join(rel)));
    if let Some(ref p) = root_candidate {
        if p.exists() {
            return p.clone();
        }
    }

    base_candidate
        .or(root_candidate)
        .unwrap_or_else(|| normalize_path(rel))
}

fn normalize_path(path: &Path) -> PathBuf {
    let mut out = PathBuf::new();
    for comp in path.components() {
        match comp {
            Component::CurDir => {}
            Component::ParentDir => {
                if !out.pop() {
                    out.push(comp.as_os_str());
                }
            }
            other => out.push(other.as_os_str()),
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use std::fs;
    use std::time::{SystemTime, UNIX_EPOCH};

    use super::*;

    fn make_temp_dir(tag: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        let dir = std::env::temp_dir().join(format!(
            "pg_file_viewer_test_{tag}_{}_{}",
            std::process::id(),
            nanos
        ));
        fs::create_dir_all(&dir).expect("create temp test dir");
        dir
    }

    #[test]
    fn parses_file_scheme_and_localhost_with_line_anchors() {
        let (p1, r1) = parse_local_link("file:///tmp/demo/notes.md#L63", None, None).unwrap();
        assert_eq!(p1, PathBuf::from("/tmp/demo/notes.md"));
        assert_eq!(r1, Some((63, 63)));

        let (p2, r2) =
            parse_local_link("file://localhost/tmp/demo/main.rs#L10-L20", None, None).unwrap();
        assert_eq!(p2, PathBuf::from("/tmp/demo/main.rs"));
        assert_eq!(r2, Some((10, 20)));

        let (p3, r3) = parse_local_link("/tmp/demo/lib.rs#L10-20", None, None).unwrap();
        assert_eq!(p3, PathBuf::from("/tmp/demo/lib.rs"));
        assert_eq!(r3, Some((10, 20)));

        let (p4, r4) = parse_local_link("/tmp/demo/doc.md#section-intro", None, None).unwrap();
        assert_eq!(p4, PathBuf::from("/tmp/demo/doc.md"));
        assert_eq!(r4, None);
    }

    #[test]
    fn decodes_utf8_percent_encoded_paths() {
        let url = "file:///tmp/%E6%9D%A1%E4%BB%B6/my%20file.md#L5";
        let (path, range) = parse_local_link(url, None, None).unwrap();
        assert_eq!(path, PathBuf::from("/tmp/条件/my file.md"));
        assert_eq!(range, Some((5, 5)));
    }

    #[test]
    fn resolves_relative_path_preferring_base_dir_then_workspace_root() {
        let root = make_temp_dir("rel");
        let sub = root.join("sub");
        fs::create_dir_all(&sub).unwrap();
        let in_sub = sub.join("local.md");
        let in_root = root.join("root_only.md");
        fs::write(&in_sub, "sub").unwrap();
        fs::write(&in_root, "root").unwrap();

        let (p1, _) = parse_local_link("./local.md", Some(&sub), Some(&root)).unwrap();
        assert_eq!(p1, in_sub);

        let (p2, _) = parse_local_link("root_only.md", Some(&sub), Some(&root)).unwrap();
        assert_eq!(p2, in_root);

        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn rejects_external_urls_and_fragment_only_links() {
        assert!(parse_local_link("https://example.com/a.md", None, None).is_none());
        assert!(parse_local_link("http://localhost:8080", None, None).is_none());
        assert!(parse_local_link("mailto:test@example.com", None, None).is_none());
        assert!(parse_local_link("#section", None, None).is_none());
        assert!(parse_local_link("   ", None, None).is_none());
    }

    #[test]
    fn load_local_file_reads_text_detects_binary_and_truncates_utf8_safely() {
        let dir = make_temp_dir("load");

        // 1. 正常文本读取
        let txt_path = dir.join("hello.txt");
        fs::write(&txt_path, "第一行\n第二行\n").unwrap();
        let entry = load_local_file(&txt_path, Some((1, 2)));
        assert!(!entry.truncated);
        assert_eq!(entry.line_range, Some((1, 2)));
        assert_eq!(entry.content.unwrap(), "第一行\n第二行\n");

        // 2. 二进制文件（含 NUL 字节）
        let bin_path = dir.join("blob.bin");
        fs::write(&bin_path, b"PNG\x00\x01\x02binary").unwrap();
        let bin_entry = load_local_file(&bin_path, None);
        assert!(bin_entry.content.is_err());
        assert!(!bin_entry.truncated);

        // 3. UTF-8 字符边界安全截断（中文每字 3 字节，limit=5 应截断为 1 个字 = 3 字节，不乱码）
        let utf8_path = dir.join("cjk.txt");
        fs::write(&utf8_path, "条件过滤理论").unwrap();
        let trunc_entry = load_local_file_with_limit(&utf8_path, None, 5);
        assert!(trunc_entry.truncated);
        assert_eq!(trunc_entry.content.unwrap(), "条");

        // 4. 不存在的文件
        let missing = load_local_file(&dir.join("missing.md"), None);
        assert!(missing.content.is_err());

        let _ = fs::remove_dir_all(&dir);
    }
}
