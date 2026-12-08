//! 纯 Rust Eq 数学公式渲染引擎（`leaf-math` RaTeX + `resvg` + `unicodeit` 兜底 + 手写轻量 LRU 纹理缓存）。
//!
//! 零 JS、零外部进程、零系统字体依赖，适配 X Dark 纯黑暗色主题。

use std::collections::{HashMap, HashSet, VecDeque};
use std::hash::{Hash, Hasher};

use egui::load::SizedTexture;
use egui::{
    vec2, Align, ColorImage, Frame, Image, Layout, Margin, RichText, Rounding, ScrollArea, Sense,
    Stroke, TextureHandle, TextureOptions, Ui,
};

use crate::ui::tokens::{colors, radii, spacing};

/// 纹理缓存容量上限，兼顾详情抽屉与右侧长公式文档共享复用且防止显存无限增长。
pub const MAX_MATH_TEXTURES: usize = 128;

/// 光栅化安全上限（像素），防止超大矩阵或极端公式爆内存。
const MAX_PIXEL_WIDTH: u32 = 2400;
const MAX_PIXEL_HEIGHT: u32 = 1200;

/// 暗黑主题下的公式浅白墨色 `#F4F5F8`（RGBA）。
const MATH_INK_RGBA: [u8; 4] = [0xF4, 0xF5, 0xF8, 0xFF];
const MATH_INK_HEX: &str = "#F4F5F8";
const MATH_INK_RGB: &str = "rgb(244,245,248)";

/// 基准逻辑字号（px）。
const DISPLAY_BASE_FONT_SIZE: f64 = 19.0;
const INLINE_BASE_FONT_SIZE: f64 = 14.5;

/// 默认 2× HiDPI 光栅化倍率。
const HIDPI_RENDER_SCALE: f32 = 2.0;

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

/// 轻度归一化常见非标准 LaTeX 宏与缺失字形的 Unicode 星号（按宏名边界替换，不误伤 `\ddot` 等）。
pub fn normalize_latex(tex: &str) -> String {
    let trimmed = tex.trim();
    if trimmed.is_empty() {
        return String::new();
    }

    let mut out = String::with_capacity(trimmed.len() + 8);
    let bytes = trimmed.as_bytes();
    let mut i = 0;

    while i < bytes.len() {
        if bytes[i] == b'\\' {
            if let Some((cmd_end, cmd)) = read_macro_name(trimmed, i) {
                match cmd {
                    "coloneqq" => {
                        out.push_str(":=");
                        i = cmd_end;
                        continue;
                    }
                    "eqqcolon" => {
                        out.push_str("=:");
                        i = cmd_end;
                        continue;
                    }
                    "dd" => {
                        out.push_str(r"\mathrm{d}");
                        i = cmd_end;
                        continue;
                    }
                    _ => {
                        out.push_str(&trimmed[i..cmd_end]);
                        i = cmd_end;
                        continue;
                    }
                }
            }
        }

        let ch = trimmed[i..].chars().next().unwrap();
        match ch {
            '☆' | '★' | '⋆' | '✫' | '✬' | '✭' | '✮' | '✯' | '✰' => {
                out.push_str(r"\star ");
            }
            _ => out.push(ch),
        }
        i += ch.len_utf8();
    }

    out.replace(r"\text{\star }", r"\star ")
        .trim()
        .to_string()
}

/// 纯 Rust 渲染管线：TeX → `leaf-math` SVG → 暗黑前景适配 → `resvg` 抗锯齿 RGBA（premultiplied）。
pub fn render_tex_to_rgba(
    tex: &str,
    display_mode: bool,
    scale: f32,
) -> Result<(usize, usize, Vec<u8>), String> {
    let normalized = normalize_latex(tex);
    if normalized.is_empty() {
        return Err("LaTeX 公式为空".to_string());
    }

    let base_font_size = if display_mode {
        DISPLAY_BASE_FONT_SIZE
    } else {
        INLINE_BASE_FONT_SIZE
    };

    let picture = leaf_math::typeset(&normalized, display_mode, base_font_size, MATH_INK_RGBA)
        .map_err(|e| format!("leaf-math 排版失败: {e}"))?;

    let svg = adapt_svg_for_dark_theme(&picture.svg);

    let options = resvg::usvg::Options::default();
    let tree = resvg::usvg::Tree::from_str(&svg, &options)
        .map_err(|e| format!("SVG 解析失败: {e}"))?;

    let svg_size = tree.size();
    let svg_w = svg_size.width().max(1.0);
    let svg_h = svg_size.height().max(1.0);

    let safe_scale = if scale.is_finite() {
        scale.clamp(0.5, 4.0)
    } else {
        HIDPI_RENDER_SCALE
    };

    let pad_logical = 2.0_f32;
    let pad_px = pad_logical * safe_scale;
    let max_inner_w = (MAX_PIXEL_WIDTH as f32 - pad_px * 2.0).max(16.0);
    let max_inner_h = (MAX_PIXEL_HEIGHT as f32 - pad_px * 2.0).max(16.0);
    let eff_scale = safe_scale
        .min(max_inner_w / svg_w)
        .min(max_inner_h / svg_h)
        .max(0.25);

    let width = ((svg_w * eff_scale + pad_px * 2.0).ceil() as u32).clamp(1, MAX_PIXEL_WIDTH);
    let height = ((svg_h * eff_scale + pad_px * 2.0).ceil() as u32).clamp(1, MAX_PIXEL_HEIGHT);

    let mut pixmap = resvg::tiny_skia::Pixmap::new(width, height)
        .ok_or_else(|| format!("分配 Pixmap({width}x{height}) 失败"))?;

    let transform = resvg::tiny_skia::Transform::from_scale(eff_scale, eff_scale)
        .post_translate(pad_px, pad_px);
    resvg::render(&tree, transform, &mut pixmap.as_mut());

    Ok((width as usize, height as usize, pixmap.take()))
}

/// 当 `leaf-math` 遇到暂不支持的生僻宏时，通过 `unicodeit` 优雅降级为可读 Unicode 文本（绝不 panic）。
pub fn latex_to_unicode_fallback(tex: &str) -> String {
    let normalized = normalize_latex(tex);
    if normalized.is_empty() {
        return String::new();
    }
    unicodeit::replace(&normalized).trim().to_string()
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

/// 稳定哈希函数（FNV-1a 64-bit，跨运行一致）。
fn hash_tex(tex: &str) -> u64 {
    let mut hasher = Fnv1aHasher::default();
    tex.trim().hash(&mut hasher);
    hasher.finish()
}

struct Fnv1aHasher(u64);

impl Default for Fnv1aHasher {
    fn default() -> Self {
        Self(0xcbf2_9ce4_8422_2325)
    }
}

impl Hasher for Fnv1aHasher {
    fn finish(&self) -> u64 {
        self.0
    }

    fn write(&mut self, bytes: &[u8]) {
        for &b in bytes {
            self.0 ^= u64::from(b);
            self.0 = self.0.wrapping_mul(0x0100_0000_01b3);
        }
    }
}

/// 将 SVG 中可能残留的黑色/默认填充与描边替换为浅白前景，保持透明背景。
fn adapt_svg_for_dark_theme(svg: &str) -> String {
    svg.replace("fill=\"black\"", &format!("fill=\"{MATH_INK_HEX}\""))
        .replace("fill=\"#000\"", &format!("fill=\"{MATH_INK_HEX}\""))
        .replace("fill=\"#000000\"", &format!("fill=\"{MATH_INK_HEX}\""))
        .replace("fill=\"rgb(0,0,0)\"", &format!("fill=\"{MATH_INK_RGB}\""))
        .replace("fill=\"currentColor\"", &format!("fill=\"{MATH_INK_HEX}\""))
        .replace("stroke=\"black\"", &format!("stroke=\"{MATH_INK_HEX}\""))
        .replace("stroke=\"#000\"", &format!("stroke=\"{MATH_INK_HEX}\""))
        .replace("stroke=\"#000000\"", &format!("stroke=\"{MATH_INK_HEX}\""))
        .replace(
            "stroke=\"rgb(0,0,0)\"",
            &format!("stroke=\"{MATH_INK_RGB}\""),
        )
        .replace(
            "stroke=\"currentColor\"",
            &format!("stroke=\"{MATH_INK_HEX}\""),
        )
}

/// 从反斜杠位置读取连续字母组成的 LaTeX 宏名，返回 `(结束偏移, 宏名)`。
fn read_macro_name(s: &str, backslash_idx: usize) -> Option<(usize, &str)> {
    let bytes = s.as_bytes();
    let start = backslash_idx + 1;
    if start >= bytes.len() {
        return None;
    }
    let mut end = start;
    while end < bytes.len() && bytes[end].is_ascii_alphabetic() {
        end += 1;
    }
    if end > start {
        Some((end, &s[start..end]))
    } else {
        None
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_render_gaussian_integral_to_rgba() {
        let tex = r"\int_0^\infty e^{-x^2}\,dx = \frac{\sqrt{\pi}}{2}";
        let res = render_tex_to_rgba(tex, true, 2.0);
        assert!(res.is_ok(), "高斯积分公式渲染失败: {:?}", res.err());

        let (w, h, rgba) = res.unwrap();
        assert!(w > 0 && h > 0, "渲染尺寸异常: {w}x{h}");
        assert_eq!(rgba.len(), w * h * 4);

        let non_transparent_pixels = rgba.chunks_exact(4).filter(|px| px[3] > 0).count();
        assert!(
            non_transparent_pixels > 0,
            "渲染结果全透明，未绘制任何公式墨迹"
        );
    }

    #[test]
    fn test_invalid_tex_triggers_unicode_fallback_without_panic() {
        let invalid = r"\definitelyUnknownMacro{\alpha + \beta \to \infty";
        let render_res = render_tex_to_rgba(invalid, true, 2.0);
        assert!(render_res.is_err(), "预期非法/未知宏 TeX 返回 Err");

        let fallback = latex_to_unicode_fallback(invalid);
        assert!(!fallback.is_empty(), "Unicode 兜底结果不应为空");
        assert!(fallback.contains('α'), "兜底应转换 \\alpha: {fallback}");
        assert!(fallback.contains('β'), "兜底应转换 \\beta: {fallback}");
        assert!(fallback.contains('∞'), "兜底应转换 \\infty: {fallback}");
    }

    #[test]
    fn test_normalize_latex_replaces_macros_and_stars() {
        let raw = r"  f^{\text{✫}} \coloneqq \int \dd x \eqqcolon \ddot{x}  ";
        let norm = normalize_latex(raw);
        assert!(norm.contains(":="), "应替换 \\coloneqq: {norm}");
        assert!(norm.contains("=:"), "应替换 \\eqqcolon: {norm}");
        assert!(norm.contains(r"\mathrm{d}"), "应替换 \\dd: {norm}");
        assert!(norm.contains(r"\ddot{x}"), "不应误伤 \\ddot: {norm}");
        assert!(norm.contains(r"\star"), "应将 ✫ 归一化为 \\star: {norm}");
    }
}
