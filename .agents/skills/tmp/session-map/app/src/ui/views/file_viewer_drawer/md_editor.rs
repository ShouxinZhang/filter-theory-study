use std::fs;
use std::path::{Path, PathBuf};

use egui::{
    CursorIcon, FontId, Frame, Margin, RichText, Rounding, ScrollArea, Sense, Stroke, TextEdit, Ui,
};

use crate::model::CrossLink;
use crate::ui::i18n::{strings, Locale};
use crate::ui::icons::{icon_view, Icon};
use crate::ui::tokens::{colors, radii, spacing};

/// 通过同目录临时文件 + `fs::rename` 原子写回文件，避免半写入损坏。
pub(super) fn save_file_atomic(path: &Path, content: &str) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)
            .map_err(|e| format!("创建目录失败 ({}): {e}", parent.display()))?;
    }
    let file_name = path
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("note.md");
    let tmp_path = path.with_file_name(format!(".{file_name}.tmp"));
    fs::write(&tmp_path, content)
        .map_err(|e| format!("写入临时文件失败 ({}): {e}", tmp_path.display()))?;
    fs::rename(&tmp_path, path).map_err(|e| {
        format!(
            "原子替换文件失败 ({} -> {}): {e}",
            tmp_path.display(),
            path.display()
        )
    })
}

/// 确保跨枝连线对应的独立 Markdown 注释文件存在，返回 `(绝对路径, 是否新建)`。
pub fn ensure_link_note_file(
    map_dir: &Path,
    link: &CrossLink,
    from_title: &str,
    to_title: &str,
    locale: Locale,
) -> Result<(PathBuf, bool), String> {
    if let Some(rel) = &link.note_path {
        let existing = map_dir.join(rel);
        if existing.is_file() {
            return Ok((existing, false));
        }
    }

    let target = map_dir.join("links").join(format!("{}.md", link.id));
    if target.is_file() {
        return Ok((target, false));
    }

    let trimmed_label = link.label.trim();
    let template = match locale {
        Locale::ZhCn => {
            let title = if trimmed_label.is_empty() {
                "跨枝联系注释"
            } else {
                trimmed_label
            };
            format!(
                "# {title}\n\n- **起点**：`{}` — {from_title}\n- **终点**：`{}` — {to_title}\n\n---\n\n",
                link.from, link.to
            )
        }
        Locale::EnUs => {
            let title = if trimmed_label.is_empty() {
                "Cross-Branch Link Note"
            } else {
                trimmed_label
            };
            format!(
                "# {title}\n\n- **From**: `{}` — {from_title}\n- **To**: `{}` — {to_title}\n\n---\n\n",
                link.from, link.to
            )
        }
    };

    save_file_atomic(&target, &template)?;
    Ok((target, true))
}

/// 渲染等宽多行 Markdown 原文编辑器。
pub(super) fn render_markdown_editor(
    ui: &mut Ui,
    path: &Path,
    text: &mut String,
    dirty: &mut bool,
    font_scale: f32,
) {
    let avail_h = ui.available_height().max(260.0);
    let min_rows = ((avail_h / (18.0 * font_scale)) as usize).max(16);

    ScrollArea::vertical()
        .id_salt(("file_viewer_md_editor", path))
        .auto_shrink([false, false])
        .show(ui, |ui| {
            Frame::none()
                .fill(colors::TOOLBAR_GROUP_BG)
                .stroke(Stroke::new(1.0, colors::DIVIDER))
                .rounding(Rounding::same(radii::LG))
                .inner_margin(Margin::symmetric(spacing::MD, spacing::MD))
                .show(ui, |ui| {
                    ui.set_width(ui.available_width());
                    let resp = ui.add(
                        TextEdit::multiline(text)
                            .desired_width(f32::INFINITY)
                            .desired_rows(min_rows)
                            .font(FontId::monospace(12.5 * font_scale))
                            .text_color(colors::TEXT_PRIMARY)
                            .frame(false),
                    );
                    if resp.changed() {
                        *dirty = true;
                    }
                });
            ui.add_space(spacing::LG);
        });
}

/// 顶部紧凑「保存 / 已保存」反馈按钮。
pub(super) fn render_save_file_button(
    ui: &mut Ui,
    dirty: bool,
    is_saved: bool,
    locale: Locale,
) -> bool {
    let s = strings(locale);
    let (label, fg, bg, border) = if dirty {
        (
            s.file_viewer_save,
            colors::NODE_ACTIVE_TOPIC,
            colors::NODE_ACTIVE_TOPIC_BG,
            colors::NODE_ACTIVE_TOPIC,
        )
    } else if is_saved {
        (
            s.file_viewer_saved,
            colors::LIVE_GREEN,
            colors::BG_ELEVATED,
            colors::DIVIDER,
        )
    } else {
        return false;
    };

    let resp = Frame::none()
        .fill(bg)
        .stroke(Stroke::new(1.0, border))
        .rounding(Rounding::same(radii::SM))
        .inner_margin(Margin::symmetric(spacing::SM, 2.5))
        .show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = spacing::XS;
                icon_view(ui, Icon::Check, 12.0, fg);
                ui.label(RichText::new(label).size(11.0).color(fg));
            });
        })
        .response
        .interact(Sense::click());

    if dirty && resp.hovered() {
        ui.ctx().set_cursor_icon(CursorIcon::PointingHand);
    }

    let clicked = resp.on_hover_text(s.file_viewer_save_tip).clicked();
    dirty && clicked
}
