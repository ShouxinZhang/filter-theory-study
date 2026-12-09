//! 纯 Rust 数学公式排版与光栅化引擎（无 `egui` 渲染依赖）：
//! 负责 LaTeX 宏归一化、`leaf-math` (RaTeX) SVG 排版、暗底墨色适配、`resvg` 光栅化与 `unicodeit` 兜底。

use std::hash::{Hash, Hasher};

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
pub const HIDPI_RENDER_SCALE: f32 = 2.0;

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
            if let Some(next_i) = try_append_macro(trimmed, i, &mut out) {
                i = next_i;
                continue;
            }
        }

        let ch = trimmed[i..].chars().next().unwrap();
        append_normalized_char(ch, &mut out);
        i += ch.len_utf8();
    }

    out.replace(r"\text{\star }", r"\star ")
        .trim()
        .to_string()
}

fn try_append_macro(trimmed: &str, backslash_idx: usize, out: &mut String) -> Option<usize> {
    let (cmd_end, cmd) = read_macro_name(trimmed, backslash_idx)?;
    let replacement = match cmd {
        "coloneqq" => ":=",
        "eqqcolon" => "=:",
        "dd" => r"\mathrm{d}",
        _ => &trimmed[backslash_idx..cmd_end],
    };
    out.push_str(replacement);
    Some(cmd_end)
}

fn append_normalized_char(ch: char, out: &mut String) {
    match ch {
        '☆' | '★' | '⋆' | '✫' | '✬' | '✭' | '✮' | '✯' | '✰' => {
            out.push_str(r"\star ");
        }
        _ => out.push(ch),
    }
}

/// 纯 Rust 渲染管线：TeX → `leaf-math` SVG → 暗黑前景适配 → `resvg` 抗锯齿 RGBA（premultiplied）。
pub fn render_tex_to_rgba(
    tex: &str,
    display_mode: bool,
    scale: f32,
    font_scale: f32,
) -> Result<(usize, usize, Vec<u8>), String> {
    let normalized = normalize_latex(tex);
    if normalized.is_empty() {
        return Err("LaTeX 公式为空".to_string());
    }

    let safe_font_scale = if font_scale.is_finite() {
        font_scale.clamp(0.5, 3.0)
    } else {
        1.0
    };
    let base_font_size = if display_mode {
        DISPLAY_BASE_FONT_SIZE
    } else {
        INLINE_BASE_FONT_SIZE
    } * f64::from(safe_font_scale);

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

/// 稳定哈希函数（FNV-1a 64-bit，跨运行一致）。
pub fn hash_tex(tex: &str) -> u64 {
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
        let res = render_tex_to_rgba(tex, true, 2.0, 1.0);
        assert!(res.is_ok(), "高斯积分公式渲染失败: {:?}", res.err());

        let (w, h, rgba) = res.unwrap();
        assert!(w > 0 && h > 0, "渲染尺寸异常: {w}x{h}");
        assert_eq!(rgba.len(), w * h * 4);

        let non_transparent_pixels = rgba.chunks_exact(4).filter(|px| px[3] > 0).count();
        assert!(
            non_transparent_pixels > 0,
            "渲染结果全透明，未绘制任何公式墨迹"
        );

        let (w_zoomed, h_zoomed, _) =
            render_tex_to_rgba(tex, true, 2.0, 1.5).expect("1.5x 缩放渲染应成功");
        assert!(
            w_zoomed > w && h_zoomed > h,
            "矢量缩放后尺寸应增大: 1.0x=({w}x{h}), 1.5x=({w_zoomed}x{h_zoomed})"
        );
    }

    #[test]
    fn test_invalid_tex_triggers_unicode_fallback_without_panic() {
        let invalid = r"\definitelyUnknownMacro{\alpha + \beta \to \infty";
        let render_res = render_tex_to_rgba(invalid, true, 2.0, 1.0);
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
