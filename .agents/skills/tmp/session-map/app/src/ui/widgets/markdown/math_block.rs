//! L3 数学公式 UI 展示与 LRU 纹理缓存层（纯渲染逻辑已解耦至 `math_engine.rs`）。

use std::collections::{HashMap, HashSet};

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
pub const MAX_MATH_TEXTURES: usize = 512;

/// 复制反馈展示时长（秒）。
const COPY_FEEDBACK_SECS: f64 = 1.6;

/// 缓存键：`(tex_hash, display_mode, scale_pct)`。
type MathCacheKey = (u64, bool, u16);

struct MathCacheEntry {
    value: CachedMath,
    last_used: u64,
}

fn sanitize_font_scale(font_scale: f32) -> f32 {
    if font_scale.is_finite() {
        font_scale.clamp(0.5, 3.0)
    } else {
        1.0
    }
}

fn font_scale_to_pct(font_scale: f32) -> u16 {
    (sanitize_font_scale(font_scale) * 100.0)
        .round()
        .clamp(50.0, 300.0) as u16
}

/// 已缓存的公式渲染结果。
pub enum CachedMath {
    Texture {
        handle: TextureHandle,
        logical_size: [f32; 2],
    },
    Fallback(String),
}

/// 带容量上限（O(1) 访问时间戳 LRU）的公式纹理缓存与复制交互状态。
#[derive(Default)]
pub struct MathCache {
    entries: HashMap<MathCacheKey, MathCacheEntry>,
    access_clock: u64,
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

    fn next_clock(&mut self) -> u64 {
        self.access_clock = self.access_clock.wrapping_add(1);
        self.access_clock
    }

    /// 按 `(hash, display_mode, scale_pct)` 查询或渲染并缓存公式（命中 O(1)，满容淘汰最久未用项）。
    pub fn get_or_render(
        &mut self,
        ctx: &egui::Context,
        tex: &str,
        display_mode: bool,
        font_scale: f32,
    ) -> (u64, &CachedMath) {
        let hash = hash_tex(tex);
        let scale_pct = font_scale_to_pct(font_scale);
        let key = (hash, display_mode, scale_pct);

        if self.entries.contains_key(&key) {
            let stamp = self.next_clock();
            if let Some(entry) = self.entries.get_mut(&key) {
                entry.last_used = stamp;
            }
            return (hash, &self.entries[&key].value);
        }

        let scale = ctx
            .pixels_per_point()
            .max(HIDPI_RENDER_SCALE)
            .clamp(1.5, 3.0);
        let effective_font_scale = f32::from(scale_pct) / 100.0;
        let value = match render_tex_to_rgba(tex, display_mode, scale, effective_font_scale) {
            Ok((w, h, rgba)) if w > 0 && h > 0 => {
                let image = ColorImage::from_rgba_premultiplied([w, h], &rgba);
                let name = format!(
                    "math_{}_{:016x}_s{}",
                    if display_mode { "disp" } else { "inl" },
                    hash,
                    scale_pct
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
        (hash, &self.entries[&key].value)
    }

    fn insert_lru(&mut self, key: MathCacheKey, value: CachedMath) {
        let stamp = self.next_clock();
        if let Some(entry) = self.entries.get_mut(&key) {
            entry.value = value;
            entry.last_used = stamp;
            return;
        }
        while self.entries.len() >= MAX_MATH_TEXTURES {
            let evict_key = self
                .entries
                .iter()
                .min_by_key(|(_, entry)| entry.last_used)
                .map(|(k, _)| *k);
            if let Some(evict) = evict_key {
                self.entries.remove(&evict);
            } else {
                break;
            }
        }
        self.entries.insert(
            key,
            MathCacheEntry {
                value,
                last_used: stamp,
            },
        );
    }
}

/// 渲染块级数学公式（`$$ ... $$` / `\[ ... \]`）：无多余边框与工具栏，纯粹居中排版；恒定横向滚动容器避免拖拽宽度抖动，点击可复制 LaTeX 源码。
pub fn render_math_block(ui: &mut Ui, tex: &str, font_scale: f32, cache: &mut MathCache) {
    let ctx = ui.ctx().clone();
    let now = ctx.input(|i| i.time);
    let hash = hash_tex(tex);
    let safe_scale = sanitize_font_scale(font_scale);
    let is_copied = cache
        .copied_hash
        .map(|(h, t)| h == hash && (now - t) < COPY_FEEDBACK_SECS)
        .unwrap_or(false);

    if is_copied {
        ctx.request_repaint_after(std::time::Duration::from_millis(200));
    }

    let (_, cached) = cache.get_or_render(&ctx, tex, true, safe_scale);
    let hover_tip = if is_copied {
        "✓ 已复制 LaTeX 源码".to_string()
    } else {
        format!("{}\n（点击复制 LaTeX）", tex.trim())
    };
    let avail_w = ui.available_width().max(1.0);

    ui.add_space(spacing::SM);
    let copy_clicked = match cached {
        CachedMath::Texture {
            handle,
            logical_size,
        } => render_math_texture_block(ui, hash, handle, *logical_size, avail_w, &hover_tip),
        CachedMath::Fallback(unicode) => {
            render_math_fallback_block(ui, unicode, safe_scale, &hover_tip)
        }
    };
    ui.add_space(spacing::SM);

    if copy_clicked {
        ctx.copy_text(tex.to_string());
        cache.copied_hash = Some((hash, now));
    }
}

fn render_math_texture_block(
    ui: &mut Ui,
    hash: u64,
    handle: &TextureHandle,
    logical_size: [f32; 2],
    avail_w: f32,
    hover_tip: &str,
) -> bool {
    let tex_w = logical_size[0].max(1.0);
    let tex_h = logical_size[1].max(1.0);
    let sized = SizedTexture::new(handle.id(), vec2(tex_w, tex_h));
    let mut clicked = false;

    ScrollArea::horizontal()
        .id_salt(("math_tex_scroll", hash))
        .auto_shrink([false, true])
        .show(ui, |ui| {
            if tex_w < avail_w {
                ui.set_min_width(avail_w);
                ui.with_layout(Layout::top_down(Align::Center), |ui| {
                    clicked = render_clickable_math_image(ui, sized, hover_tip);
                });
            } else {
                clicked = render_clickable_math_image(ui, sized, hover_tip);
            }
        });
    clicked
}

fn render_clickable_math_image(ui: &mut Ui, sized: SizedTexture, hover_tip: &str) -> bool {
    let resp = ui
        .add(Image::from_texture(sized).sense(Sense::click()))
        .on_hover_text(hover_tip);
    if resp.hovered() {
        ui.ctx().set_cursor_icon(egui::CursorIcon::PointingHand);
    }
    resp.clicked()
}

fn render_math_fallback_block(
    ui: &mut Ui,
    unicode: &str,
    font_scale: f32,
    hover_tip: &str,
) -> bool {
    let mut clicked = false;
    ui.with_layout(Layout::top_down(Align::Center), |ui| {
        let resp = ui
            .add(
                egui::Label::new(
                    RichText::new(unicode)
                        .size(15.0 * font_scale)
                        .color(colors::TEXT_PRIMARY),
                )
                .wrap()
                .sense(Sense::click()),
            )
            .on_hover_text(hover_tip);
        if resp.clicked() {
            clicked = true;
        }
    });
    clicked
}

/// 渲染行内数学公式（`$ ... $`）：紧凑行内高度纹理（限宽防溢）或精致 Unicode 胶囊。
pub fn render_inline_math(ui: &mut Ui, tex: &str, font_scale: f32, cache: &mut MathCache) {
    let ctx = ui.ctx().clone();
    let safe_scale = sanitize_font_scale(font_scale);
    let hover_tip = format!("LaTeX: {}", tex.trim());
    let (_, cached) = cache.get_or_render(&ctx, tex, false, safe_scale);

    match cached {
        CachedMath::Texture {
            handle,
            logical_size,
        } => {
            let orig_w = logical_size[0].max(1.0);
            let orig_h = logical_size[1].max(1.0);

            let max_inline_h = 24.0 * safe_scale;
            let h_scale = if orig_h > max_inline_h {
                max_inline_h / orig_h
            } else {
                1.0
            };
            let mut display_w = orig_w * h_scale;
            let mut display_h = orig_h * h_scale;

            let max_inline_w = ui.available_width().max(48.0);
            if display_w > max_inline_w {
                let w_scale = max_inline_w / display_w;
                display_w = max_inline_w;
                display_h *= w_scale;
            }
            let display_size = vec2(display_w, display_h);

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
                            .size(13.0 * safe_scale)
                            .color(colors::TEXT_PRIMARY),
                    );
                });
            resp.response.on_hover_text(hover_tip);
        }
    }
}
