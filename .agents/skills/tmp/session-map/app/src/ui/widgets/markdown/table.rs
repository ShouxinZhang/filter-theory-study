//! Markdown 表格卡片渲染（外框 + 横向滚动 + 斑马纹网格）。

use egui::{vec2, Frame, Margin, Rounding, ScrollArea, Stroke, Ui};

use crate::ui::tokens::{colors, radii, spacing};

use super::inline::{render_table_cell_inlines, InlineStyle};
use super::parser::MdInline;
use super::MarkdownCache;

pub(super) fn render_table(
    ui: &mut Ui,
    headers: &[Vec<MdInline>],
    rows: &[Vec<Vec<MdInline>>],
    table_id: usize,
    cache: &mut MarkdownCache,
    clicked_links: &mut Vec<String>,
) {
    Frame::none()
        .fill(colors::BG_CANVAS)
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(Rounding::same(radii::MD))
        .inner_margin(Margin::symmetric(spacing::MD, spacing::SM))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            ScrollArea::horizontal()
                .id_salt(("md_table_scroll", table_id))
                .auto_shrink([false, true])
                .show(ui, |ui| {
                    render_table_grid(ui, headers, rows, table_id, cache, clicked_links);
                });
        });
}

fn render_table_grid(
    ui: &mut Ui,
    headers: &[Vec<MdInline>],
    rows: &[Vec<Vec<MdInline>>],
    table_id: usize,
    cache: &mut MarkdownCache,
    clicked_links: &mut Vec<String>,
) {
    egui::Grid::new(("md_table_grid", table_id))
        .striped(true)
        .min_col_width(64.0)
        .spacing(vec2(24.0, 10.0))
        .show(ui, |ui| {
            if !headers.is_empty() {
                render_table_header_row(ui, headers, cache, clicked_links);
            }
            render_table_body_rows(ui, rows, cache, clicked_links);
        });
}

fn render_table_header_row(
    ui: &mut Ui,
    headers: &[Vec<MdInline>],
    cache: &mut MarkdownCache,
    clicked_links: &mut Vec<String>,
) {
    for cell in headers {
        Frame::none()
            .fill(colors::BG_ELEVATED)
            .rounding(Rounding::same(radii::SM))
            .inner_margin(Margin::symmetric(8.0, 4.0))
            .show(ui, |ui| {
                render_table_cell_inlines(
                    ui,
                    cell,
                    InlineStyle::table_header(),
                    cache,
                    clicked_links,
                );
            });
    }
    ui.end_row();
}

fn render_table_body_rows(
    ui: &mut Ui,
    rows: &[Vec<Vec<MdInline>>],
    cache: &mut MarkdownCache,
    clicked_links: &mut Vec<String>,
) {
    for row in rows {
        for cell in row {
            render_table_cell_inlines(ui, cell, InlineStyle::table_cell(), cache, clicked_links);
        }
        ui.end_row();
    }
}
