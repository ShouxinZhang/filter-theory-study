//! L3 数学公式 UI 展示与 LRU 纹理缓存层（纯渲染逻辑已解耦至 `math_engine.rs`）。

use std::collections::{HashMap, HashSet, VecDeque};

use egui::load::SizedTexture;
use egui::{
    vec2, Align, ColorImage, Frame, Image, Layout, Margin, RichText, Rounding, ScrollArea, Sense,
    Stroke, TextureHandle, TextureOptions, Ui,
};

use crate::ui::tokens::{colors, radii, spacing};

pub use super::math_engine::{
    hash_tex, latex_to_unicode_fallback, normalize_latex, render_tex_to_rgba, HIDPI_RENDER_SCALE,
};

/// 纹理缓存容量上限，兼顾详情抽屉与右侧长公式文档共享复用且防止显存无限增长。
pub const MAX_MATH_TEXTURES: usize = 128;

/// 复制反馈展示时长（秒）。
const COPY_FEEDBACK_SECS: f64 = 1.6;

/// 已缓存的公式渲染结果。
pub enum CachedMath {
    Texture {
        handle: TextureHandle,
        logical_size: [f32; 2],
    },
    Fallback(String),
}

/// 带容量上限（LRU）的公式纹理缓存与复制交互状态。
#[derive(Default)]
pub struct MathCache {
    entries: HashMap<(u64, bool), CachedMath>,
    order: VecDeque<(u64, bool)>,
    /// 单条公式「原文 / 渲染」切换集合（按公式内容哈希）。
    pub raw_toggles: HashSet<u64>,
    /// 最近一次复制反馈 `(tex_hash, copied_at_secs)`。
    pub copied_hash: Option<(u64, f64)>,
}

impl MathCache {
    pub fn len(&self) -> usize {
        self.entries.len()
    }

    pub fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }

    /// 按 `(hash, display_mode)` 查询或渲染并缓存公式（超过上限按 LRU 淘汰）。
    pub fn get_or_render(
        &mut self,
        ctx: &egui::Context,
        tex: &str,
        display_mode: bool,
    ) -> (u64, &CachedMath) {
        let hash = hash_tex(tex);
        let key = (hash, display_mode);

        if self.entries.contains_key(&key) {
            self.touch_lru(key);
            return (hash, &self.entries[&key]);
        }

        let scale = ctx
            .pixels_per_point()
            .max(HIDPI_RENDER_SCALE)
            .clamp(1.5, 3.0);
        let value = match render_tex_to_rgba(tex, display_mode, scale) {
            Ok((w, h, rgba)) if w > 0 && h > 0 => {
                let image = ColorImage::from_rgba_premultiplied([w, h], &rgba);
                let name = format!(
                    "math_{}_{:016x}",
                    if display_mode { "disp" } else { "inl" },
                    hash
                );
                let handle = ctx.load_texture(name, image, TextureOptions::LINEAR);
                CachedMath::Texture {
                    handle,
                    logical_size: [w as f32 / scale, h as f32 / scale],
                }
            }
            _ => CachedMath::Fallback(latex_to_unicode_fallback(tex)),
        };

        self.insert_lru(key, value);
        (hash, &self.entries[&key])
    }

    fn touch_lru(&mut self, key: (u64, bool)) {
        if let Some(pos) = self.order.iter().position(|k| *k == key) {
            self.order.remove(pos);
        }
        self.order.push_back(key);
    }

    fn insert_lru(&mut self, key: (u64, bool), value: CachedMath) {
        if let std::collections::hash_map::Entry::Occupied(mut e) = self.entries.entry(key) {
            e.insert(value);
            self.touch_lru(key);
            return;
        }
        while self.entries.len() >= MAX_MATH_TEXTURES {
            if let Some(evict) = self.order.pop_front() {
                self.entries.remove(&evict);
            } else {
                break;
            }
        }
        self.entries.insert(key, value);
        self.order.push_back(key);
    }
}

/// 渲染块级数学公式（`$$ ... $$` / `\[ ... \]`）：无多余边框与工具栏，纯粹居中排版；仅超宽时启用横向滚动，点击可复制 LaTeX 源码。
pub fn render_math_block(ui: &mut Ui, tex: &str, cache: &mut MathCache) {
    let ctx = ui.ctx().clone();
    let now = ctx.input(|i| i.time);
    let hash = hash_tex(tex);
    let is_copied = cache
        .copied_hash
        .map(|(h, t)| h == hash && (now - t) < COPY_FEEDBACK_SECS)
        .unwrap_or(false);

    if is_copied {
        ctx.request_repaint_after(std::time::Duration::from_millis(200));
    }

    let (_, cached) = cache.get_or_render(&ctx, tex, true);
    let hover_tip = if is_copied {
        "✓ 已复制 LaTeX 源码".to_string()
    } else {
        format!("{}\n（点击复制 LaTeX）", tex.trim())
    };

    let mut copy_clicked = false;
    let avail_w = ui.available_width().max(1.0);

    ui.add_space(spacing::SM);
    match cached {
        CachedMath::Texture {
            handle,
            logical_size,
        } => {
            let tex_w = logical_size[0].max(1.0);
            let tex_h = logical_size[1].max(1.0);
            let display_size = vec2(tex_w, tex_h);
            let sized = SizedTexture::new(handle.id(), display_size);

            if tex_w > avail_w {
                ScrollArea::horizontal()
                    .id_salt(("math_tex_scroll", hash))
                    .auto_shrink([false, true])
                    .show(ui, |ui| {
                        let resp = ui
                            .add(Image::from_texture(sized).sense(Sense::click()))
                            .on_hover_text(&hover_tip);
                        if resp.hovered() {
                            ctx.set_cursor_icon(egui::CursorIcon::PointingHand);
                        }
                        if resp.clicked() {
                            copy_clicked = true;
                        }
                    });
            } else {
                ui.with_layout(Layout::top_down(Align::Center), |ui| {
                    let resp = ui
                        .add(Image::from_texture(sized).sense(Sense::click()))
                        .on_hover_text(&hover_tip);
                    if resp.hovered() {
                        ctx.set_cursor_icon(egui::CursorIcon::PointingHand);
                    }
                    if resp.clicked() {
                        copy_clicked = true;
                    }
                });
            }
        }
        CachedMath::Fallback(unicode) => {
            ui.with_layout(Layout::top_down(Align::Center), |ui| {
                let resp = ui
                    .add(
                        egui::Label::new(
                            RichText::new(unicode)
                                .size(15.0)
                                .color(colors::TEXT_PRIMARY),
                        )
                        .wrap()
                        .sense(Sense::click()),
                    )
                    .on_hover_text(&hover_tip);
                if resp.clicked() {
                    copy_clicked = true;
                }
            });
        }
    }
    ui.add_space(spacing::SM);

    if copy_clicked {
        ctx.copy_text(tex.to_string());
        cache.copied_hash = Some((hash, now));
    }
}

/// 渲染行内数学公式（`$ ... $`）：紧凑行内高度纹理或精致 Unicode 胶囊。
pub fn render_inline_math(ui: &mut Ui, tex: &str, cache: &mut MathCache) {
    let ctx = ui.ctx().clone();
    let hover_tip = format!("LaTeX: {}", tex.trim());
    let (_, cached) = cache.get_or_render(&ctx, tex, false);

    match cached {
        CachedMath::Texture {
            handle,
            logical_size,
        } => {
            let orig_w = logical_size[0].max(1.0);
            let orig_h = logical_size[1].max(1.0);

            let max_inline_h = 24.0;
            let scale = if orig_h > max_inline_h {
                max_inline_h / orig_h
            } else {
                1.0
            };
            let display_size = vec2(orig_w * scale, orig_h * scale);

            let sized = SizedTexture::new(handle.id(), display_size);
            ui.add(Image::from_texture(sized)).on_hover_text(hover_tip);
        }
        CachedMath::Fallback(unicode) => {
            let text = if unicode.is_empty() {
                tex.trim()
            } else {
                unicode.as_str()
            };
            let resp = Frame::none()
                .fill(colors::INLINE_CODE_BG)
                .stroke(Stroke::new(1.0, colors::MATH_BLOCK_BORDER))
                .rounding(Rounding::same(radii::SM))
                .inner_margin(Margin::symmetric(5.0, 1.0))
                .show(ui, |ui| {
                    ui.label(
                        RichText::new(text)
                            .size(13.0)
                            .color(colors::TEXT_PRIMARY),
                    );
                });
            resp.response.on_hover_text(hover_tip);
        }
    }
}
