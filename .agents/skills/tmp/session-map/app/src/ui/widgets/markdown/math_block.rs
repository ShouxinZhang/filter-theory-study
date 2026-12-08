//! 纯 Rust Eq 数学公式渲染引擎（`leaf-math` + `resvg` + Unicode 兜底 + LRU 纹理缓存）。
//!
//! 零 JS、零外部进程、零系统字体依赖，适配 X Dark 纯黑暗色主题。

use std::collections::{HashMap, HashSet, VecDeque};
use std::hash::{Hash, Hasher};

use egui::load::SizedTexture;
use egui::{
    pos2, vec2, Align, ColorImage, FontId, Frame, Image, Layout, Margin, Rect, Response, RichText,
    Rounding, ScrollArea, Sense, Stroke, TextureHandle, TextureOptions, Ui, Vec2,
};

use crate::ui::icons::{paint_icon, Icon};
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

/// 光栅化默认 HiDPI 倍率。
const HIDPI_RENDER_SCALE: f32 = 2.0;

/// SVG 四周逻辑留白（px），避免根号横线与斜体边界被抗锯齿裁切。
const SVG_LOGICAL_PADDING: f32 = 2.0;

/// 复制反馈持续时间（秒）。
const COPY_FEEDBACK_SECS: f64 = 1.6;

/// 缓存条目：高清光栅化纹理或 Unicode 降级文本。
pub enum CachedMath {
    Texture {
        handle: TextureHandle,
        logical_size: [f32; 2],
    },
    Fallback(String),
}

/// 带 LRU 容量上限的数学公式渲染缓存与交互状态。
#[derive(Default)]
pub struct MathCache {
    entries: HashMap<(u64, bool), CachedMath>,
    order: VecDeque<(u64, bool)>,
    /// 记录切换为「原文」态的块级公式哈希。
    pub raw_toggles: HashSet<u64>,
    /// 记录最近一次复制的公式哈希与时间戳（用于短暂显示「已复制」反馈）。
    pub copied_hash: Option<(u64, f64)>,
}

impl MathCache {
    /// 获取或按需渲染并缓存公式（LRU 上限 [`MAX_MATH_TEXTURES`]）。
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
            return (hash, self.entries.get(&key).expect("entry checked above"));
        }

        let scale = ctx.pixels_per_point().max(HIDPI_RENDER_SCALE).clamp(1.5, 3.0);
        let entry = match render_tex_to_rgba(tex, display_mode, scale) {
            Ok((w, h, rgba)) => {
                let image = ColorImage::from_rgba_premultiplied([w, h], &rgba);
                let tex_name = format!(
                    "eq_{}_{:016x}",
                    if display_mode { "block" } else { "inline" },
                    hash
                );
                let handle = ctx.load_texture(tex_name, image, TextureOptions::LINEAR);
                let logical_size = [w as f32 / scale, h as f32 / scale];
                CachedMath::Texture {
                    handle,
                    logical_size,
                }
            }
            Err(_) => CachedMath::Fallback(latex_to_unicode_fallback(tex)),
        };

        self.insert_lru(key, entry);
        (hash, self.entries.get(&key).expect("just inserted"))
    }

    /// 返回当前已缓存的公式数量。
    pub fn len(&self) -> usize {
        self.entries.len()
    }

    /// 缓存是否为空。
    pub fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }

    fn touch_lru(&mut self, key: (u64, bool)) {
        if let Some(pos) = self.order.iter().position(|k| *k == key) {
            self.order.remove(pos);
        }
        self.order.push_back(key);
    }

    fn insert_lru(&mut self, key: (u64, bool), value: CachedMath) {
        while self.entries.len() >= MAX_MATH_TEXTURES {
            if let Some(evicted) = self.order.pop_front() {
                self.entries.remove(&evicted);
            } else {
                break;
            }
        }
        self.entries.insert(key, value);
        self.order.push_back(key);
    }
}

/// 轻度归一化常见 LaTeX 扩展宏，并去除首尾空白。
pub fn normalize_latex(tex: &str) -> String {
    let trimmed = tex.trim();
    if trimmed.is_empty() {
        return String::new();
    }

    let mut out = String::with_capacity(trimmed.len() + 16);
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
        out.push(ch);
        i += ch.len_utf8();
    }

    out.trim().to_string()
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
        .map_err(|e| format!("leaf-math 解析失败: {e}"))?;

    if picture.width <= 0.0 || (picture.height + picture.depth) <= 0.0 {
        return Err("leaf-math 生成了零尺寸公式".to_string());
    }

    let svg = adapt_svg_for_dark_theme(&picture.svg);
    let opt = resvg::usvg::Options::default();
    let tree = resvg::usvg::Tree::from_str(&svg, &opt)
        .map_err(|e| format!("usvg 解析 SVG 失败: {e}"))?;

    let svg_size = tree.size();
    let svg_w = svg_size.width();
    let svg_h = svg_size.height();
    if svg_w <= 0.0 || svg_h <= 0.0 || !svg_w.is_finite() || !svg_h.is_finite() {
        return Err("SVG 尺寸无效".to_string());
    }

    let clamped_scale = if scale.is_finite() {
        scale.clamp(0.5, 4.0)
    } else {
        HIDPI_RENDER_SCALE
    };

    let raw_w = (svg_w + SVG_LOGICAL_PADDING * 2.0) * clamped_scale;
    let raw_h = (svg_h + SVG_LOGICAL_PADDING * 2.0) * clamped_scale;

    // 超大公式按等比缩放限制在安全像素上限内，防止爆内存。
    let fit = (MAX_PIXEL_WIDTH as f32 / raw_w)
        .min(MAX_PIXEL_HEIGHT as f32 / raw_h)
        .min(1.0);
    let eff_scale = clamped_scale * fit;
    let pad_px = SVG_LOGICAL_PADDING * eff_scale;

    let width = ((svg_w * eff_scale + pad_px * 2.0).ceil() as u32).clamp(1, MAX_PIXEL_WIDTH);
    let height = ((svg_h * eff_scale + pad_px * 2.0).ceil() as u32).clamp(1, MAX_PIXEL_HEIGHT);

    let mut pixmap = resvg::tiny_skia::Pixmap::new(width, height)
        .ok_or_else(|| format!("分配 Pixmap({width}x{height}) 失败"))?;

    let transform = resvg::tiny_skia::Transform::from_row(
        eff_scale, 0.0, 0.0, eff_scale, pad_px, pad_px,
    );
    resvg::render(&tree, transform, &mut pixmap.as_mut());

    Ok((width as usize, height as usize, pixmap.take()))
}

/// 当 `leaf-math` 无法解析某些扩展宏时，将 TeX 降级美化为可读 Unicode 文本（零 panic）。
pub fn latex_to_unicode_fallback(tex: &str) -> String {
    let normalized = normalize_latex(tex);
    if normalized.is_empty() {
        return String::new();
    }

    let mut out = String::with_capacity(normalized.len());
    let bytes = normalized.as_bytes();
    let mut i = 0;

    while i < bytes.len() {
        let b = bytes[i];

        if b == b'\\' {
            // 转义字符与间距命令
            if i + 1 < bytes.len() {
                let next = bytes[i + 1];
                match next {
                    b',' | b';' | b':' | b' ' => {
                        out.push(' ');
                        i += 2;
                        continue;
                    }
                    b'!' => {
                        i += 2;
                        continue;
                    }
                    b'\\' => {
                        out.push('\n');
                        i += 2;
                        continue;
                    }
                    b'{' | b'}' | b'%' | b'$' | b'&' | b'#' | b'_' => {
                        out.push(next as char);
                        i += 2;
                        continue;
                    }
                    b'|' => {
                        out.push('‖');
                        i += 2;
                        continue;
                    }
                    _ => {}
                }
            }

            if let Some((cmd_end, cmd)) = read_macro_name(&normalized, i) {
                i = cmd_end;
                match cmd {
                    "left" | "right" | "big" | "Big" | "bigg" | "Bigg" | "displaystyle"
                    | "textstyle" | "scriptstyle" | "limits" | "nolimits" => {}
                    "quad" => out.push_str("  "),
                    "qquad" => out.push_str("    "),
                    "mathbb" => {
                        if let Some((arg, next_i)) = read_tex_arg(&normalized, i) {
                            i = next_i;
                            for ch in arg.chars() {
                                out.push(map_blackboard_bold(ch));
                            }
                        }
                    }
                    "frac" | "dfrac" | "tfrac" => {
                        if let Some((num, next_1)) = read_tex_arg(&normalized, i) {
                            if let Some((den, next_2)) = read_tex_arg(&normalized, next_1) {
                                i = next_2;
                                let num_u = latex_to_unicode_fallback(num);
                                let den_u = latex_to_unicode_fallback(den);
                                if num_u.chars().count() <= 2 && !num_u.contains(' ') {
                                    out.push_str(&num_u);
                                } else {
                                    out.push('(');
                                    out.push_str(&num_u);
                                    out.push(')');
                                }
                                out.push('/');
                                if den_u.chars().count() <= 2 && !den_u.contains(' ') {
                                    out.push_str(&den_u);
                                } else {
                                    out.push('(');
                                    out.push_str(&den_u);
                                    out.push(')');
                                }
                                continue;
                            }
                        }
                        out.push('/');
                    }
                    "sqrt" => {
                        // 跳过可选的根次 [n]
                        i = skip_spaces(&normalized, i);
                        if i < bytes.len() && bytes[i] == b'[' {
                            if let Some(close) = normalized[i..].find(']') {
                                let root_deg = &normalized[i + 1..i + close];
                                out.push_str(&to_superscript_str(root_deg));
                                i += close + 1;
                            }
                        }
                        if let Some((arg, next_i)) = read_tex_arg(&normalized, i) {
                            i = next_i;
                            let inner = latex_to_unicode_fallback(arg);
                            out.push('√');
                            if inner.chars().count() <= 1 {
                                out.push_str(&inner);
                            } else {
                                out.push('(');
                                out.push_str(&inner);
                                out.push(')');
                            }
                        } else {
                            out.push('√');
                        }
                    }
                    "mathrm" | "text" | "textrm" | "textbf" | "textit" | "mathbf" | "boldsymbol"
                    | "mathcal" | "mathscr" | "mathsf" | "mathtt" | "operatorname" | "bm" => {
                        if let Some((arg, next_i)) = read_tex_arg(&normalized, i) {
                            i = next_i;
                            out.push_str(&latex_to_unicode_fallback(arg));
                        }
                    }
                    "hat" | "widehat" => {
                        if let Some((arg, next_i)) = read_tex_arg(&normalized, i) {
                            i = next_i;
                            out.push_str(&latex_to_unicode_fallback(arg));
                            out.push('\u{0302}');
                        }
                    }
                    "bar" | "overline" => {
                        if let Some((arg, next_i)) = read_tex_arg(&normalized, i) {
                            i = next_i;
                            out.push_str(&latex_to_unicode_fallback(arg));
                            out.push('\u{0304}');
                        }
                    }
                    "tilde" | "widetilde" => {
                        if let Some((arg, next_i)) = read_tex_arg(&normalized, i) {
                            i = next_i;
                            out.push_str(&latex_to_unicode_fallback(arg));
                            out.push('\u{0303}');
                        }
                    }
                    "vec" => {
                        if let Some((arg, next_i)) = read_tex_arg(&normalized, i) {
                            i = next_i;
                            out.push_str(&latex_to_unicode_fallback(arg));
                            out.push('\u{20D7}');
                        }
                    }
                    "dot" => {
                        if let Some((arg, next_i)) = read_tex_arg(&normalized, i) {
                            i = next_i;
                            out.push_str(&latex_to_unicode_fallback(arg));
                            out.push('\u{0307}');
                        }
                    }
                    "ddot" => {
                        if let Some((arg, next_i)) = read_tex_arg(&normalized, i) {
                            i = next_i;
                            out.push_str(&latex_to_unicode_fallback(arg));
                            out.push('\u{0308}');
                        }
                    }
                    _ => {
                        if let Some(sym) = map_latex_symbol(cmd) {
                            out.push_str(sym);
                        } else {
                            // 保留未知宏名（去反斜杠，保持可读性）
                            out.push_str(cmd);
                        }
                    }
                }
                continue;
            }
        }

        if b == b'^' || b == b'_' {
            let is_sup = b == b'^';
            i += 1;
            if let Some((arg, next_i)) = read_tex_arg(&normalized, i) {
                i = next_i;
                let inner = latex_to_unicode_fallback(arg);
                if is_sup {
                    if let Some(sup) = try_map_superscript(&inner) {
                        out.push_str(&sup);
                    } else if inner.chars().count() <= 1 {
                        out.push('^');
                        out.push_str(&inner);
                    } else {
                        out.push_str("^(");
                        out.push_str(&inner);
                        out.push(')');
                    }
                } else if let Some(sub) = try_map_subscript(&inner) {
                    out.push_str(&sub);
                } else if inner.chars().count() <= 1 {
                    out.push('_');
                    out.push_str(&inner);
                } else {
                    out.push_str("_(");
                    out.push_str(&inner);
                    out.push(')');
                }
            }
            continue;
        }

        if b == b'{' || b == b'}' {
            i += 1;
            continue;
        }

        let ch = normalized[i..].chars().next().unwrap();
        out.push(ch);
        i += ch.len_utf8();
    }

    collapse_spaces(&out)
}

/// 渲染独立块级数学公式卡片（`$$ ... $$`）。
pub fn render_math_block(ui: &mut Ui, tex: &str, cache: &mut MathCache) {
    let ctx = ui.ctx().clone();
    let now = ctx.input(|i| i.time);
    let hash = hash_tex(tex);
    let is_raw = cache.raw_toggles.contains(&hash);
    let is_copied = cache
        .copied_hash
        .map(|(h, t)| h == hash && (now - t) < COPY_FEEDBACK_SECS)
        .unwrap_or(false);

    if is_copied {
        ctx.request_repaint_after(std::time::Duration::from_millis(200));
    }

    let (_, cached) = cache.get_or_render(&ctx, tex, true);
    let is_fallback = matches!(cached, CachedMath::Fallback(_));

    let mut toggle_raw_clicked = false;
    let mut copy_clicked = false;

    let card_resp = Frame::none()
        .fill(colors::MATH_BLOCK_BG)
        .stroke(Stroke::new(1.0, colors::MATH_BLOCK_BORDER))
        .rounding(Rounding::same(radii::MD))
        .inner_margin(Margin {
            left: spacing::MD,
            right: spacing::MD,
            top: spacing::SM,
            bottom: spacing::MD,
        })
        .show(ui, |ui| {
            ui.set_width(ui.available_width());

            // ── 顶部紧凑工具条 ──
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = spacing::XS + 2.0;

                let badge_text = if is_fallback { "EQ · 文本" } else { "EQ" };
                let badge_fg = if is_fallback {
                    colors::CROSS_LINK
                } else {
                    colors::SYNTAX_TYPE
                };
                let badge_bg = if is_fallback {
                    colors::CROSS_LINK_BG
                } else {
                    colors::with_alpha(colors::SYNTAX_TYPE, 28)
                };

                Frame::none()
                    .fill(badge_bg)
                    .rounding(Rounding::same(radii::SM))
                    .inner_margin(Margin::symmetric(6.0, 2.0))
                    .show(ui, |ui| {
                        ui.label(
                            RichText::new(badge_text)
                                .size(10.5)
                                .strong()
                                .color(badge_fg),
                        );
                    });

                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    ui.spacing_mut().item_spacing.x = spacing::XS + 2.0;

                    let (copy_icon, copy_label, copy_color) = if is_copied {
                        (Icon::Check, "已复制", colors::LIVE_GREEN)
                    } else {
                        (Icon::Copy, "复制 TeX", colors::TEXT_MUTED)
                    };
                    if compact_icon_action_button(ui, copy_icon, copy_label, copy_color)
                        .on_hover_text("复制原始 LaTeX 公式")
                        .clicked()
                    {
                        copy_clicked = true;
                    }

                    let (toggle_icon, toggle_label, toggle_color) = if is_raw {
                        (Icon::Eye, "渲染", colors::TEXT_PRIMARY)
                    } else {
                        (Icon::Code, "原文", colors::TEXT_MUTED)
                    };
                    if compact_icon_action_button(ui, toggle_icon, toggle_label, toggle_color)
                        .on_hover_text(if is_raw {
                            "切换回公式渲染视图"
                        } else {
                            "查看原始 LaTeX 源码"
                        })
                        .clicked()
                    {
                        toggle_raw_clicked = true;
                    }
                });
            });

            ui.add_space(spacing::XS + 2.0);

            // 细分隔线
            let sep_rect = ui.allocate_space(vec2(ui.available_width(), 1.0)).1;
            if ui.is_rect_visible(sep_rect) {
                ui.painter().line_segment(
                    [sep_rect.left_center(), sep_rect.right_center()],
                    Stroke::new(1.0, colors::with_alpha(colors::MATH_BLOCK_BORDER, 160)),
                );
            }

            ui.add_space(spacing::SM);

            // ── 正文区 ──
            let avail_w = ui.available_width().max(1.0);
            if is_raw {
                ScrollArea::horizontal()
                    .id_salt(("math_raw_scroll", hash))
                    .show(ui, |ui| {
                        ui.add(
                            egui::Label::new(
                                RichText::new(tex.trim())
                                    .font(FontId::monospace(12.0))
                                    .color(colors::TEXT_SECONDARY),
                            )
                            .selectable(true),
                        );
                    });
            } else {
                match cached {
                    CachedMath::Texture {
                        handle,
                        logical_size,
                    } => {
                        let tex_w = logical_size[0].max(1.0);
                        let tex_h = logical_size[1].max(1.0);
                        let display_size = vec2(tex_w, tex_h);

                        ScrollArea::horizontal()
                            .id_salt(("math_tex_scroll", hash))
                            .show(ui, |ui| {
                                ui.set_min_width(avail_w);
                                ui.with_layout(
                                    Layout::top_down(Align::Center),
                                    |ui| {
                                        let sized = SizedTexture::new(handle.id(), display_size);
                                        ui.add(Image::from_texture(sized))
                                            .on_hover_text(tex.trim());
                                    },
                                );
                            });
                    }
                    CachedMath::Fallback(unicode) => {
                        ScrollArea::horizontal()
                            .id_salt(("math_fb_scroll", hash))
                            .show(ui, |ui| {
                                ui.set_min_width(avail_w);
                                ui.with_layout(
                                    Layout::top_down(Align::Center),
                                    |ui| {
                                        ui.add(
                                            egui::Label::new(
                                                RichText::new(unicode)
                                                    .size(15.0)
                                                    .color(colors::TEXT_PRIMARY),
                                            )
                                            .selectable(true),
                                        )
                                        .on_hover_text(format!("LaTeX: {}", tex.trim()));
                                    },
                                );
                            });
                    }
                }
            }
        });

    // 1px 顶部微高光
    let rect = card_resp.response.rect;
    if ui.is_rect_visible(rect) {
        let hl_x0 = rect.left() + radii::MD;
        let hl_x1 = rect.right() - radii::MD;
        if hl_x1 > hl_x0 {
            ui.painter().line_segment(
                [pos2(hl_x0, rect.top() + 1.0), pos2(hl_x1, rect.top() + 1.0)],
                Stroke::new(1.0, colors::TOP_HIGHLIGHT),
            );
        }
    }

    if toggle_raw_clicked {
        if is_raw {
            cache.raw_toggles.remove(&hash);
        } else {
            cache.raw_toggles.insert(hash);
        }
    }
    if copy_clicked {
        ctx.copy_text(tex.to_string());
        cache.copied_hash = Some((hash, now));
    }
}

/// 渲染行内数学公式（`$ ... $`）：紧凑行内高度（约 18–22px）纹理或精致 Unicode 胶囊。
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

            // 行内紧凑高度控制（常规约 16-22px，过高分式温和缩放至 <= 24px）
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
                .stroke(Stroke::new(
                    1.0,
                    colors::with_alpha(colors::MATH_BLOCK_BORDER, 180),
                ))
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

/// 紧凑型工具条图标+文本按钮（无裸色构造）。
fn compact_icon_action_button(
    ui: &mut Ui,
    icon: Icon,
    label: &str,
    fg_color: egui::Color32,
) -> Response {
    let font_id = FontId::proportional(11.0);
    let galley = ui
        .painter()
        .layout_no_wrap(label.to_string(), font_id, fg_color);
    let icon_size = 12.0;
    let gap = 4.0;
    let pad_x = 7.0;
    let pad_y = 3.0;
    let desired = vec2(
        pad_x * 2.0 + icon_size + gap + galley.size().x,
        (galley.size().y.max(icon_size) + pad_y * 2.0).max(20.0),
    );

    let (rect, resp) = ui.allocate_exact_size(desired, Sense::click());
    if ui.is_rect_visible(rect) {
        let bg = if resp.is_pointer_button_down_on() {
            colors::BG_PRESS
        } else if resp.hovered() {
            colors::BG_HOVER
        } else {
            colors::BG_ELEVATED
        };
        let border = if resp.hovered() {
            colors::NODE_TOPIC_BORDER
        } else {
            colors::MATH_BLOCK_BORDER
        };
        let active_fg = if resp.hovered() && fg_color == colors::TEXT_MUTED {
            colors::TEXT_PRIMARY
        } else {
            fg_color
        };

        let painter = ui.painter();
        painter.rect(
            rect,
            Rounding::same(radii::SM),
            bg,
            Stroke::new(1.0, border),
        );

        let icon_rect = Rect::from_center_size(
            pos2(rect.left() + pad_x + icon_size * 0.5, rect.center().y),
            Vec2::splat(icon_size),
        );
        paint_icon(painter, icon_rect, icon, active_fg);

        let text_pos = pos2(
            rect.left() + pad_x + icon_size + gap,
            rect.center().y - galley.size().y * 0.5,
        );
        let text_galley = if active_fg == fg_color {
            galley
        } else {
            painter.layout_no_wrap(label.to_string(), FontId::proportional(11.0), active_fg)
        };
        painter.galley(text_pos, text_galley, active_fg);
    }

    resp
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
        Self(0xcbf29ce484222325)
    }
}

impl Hasher for Fnv1aHasher {
    fn finish(&self) -> u64 {
        self.0
    }

    fn write(&mut self, bytes: &[u8]) {
        for &b in bytes {
            self.0 ^= u64::from(b);
            self.0 = self.0.wrapping_mul(0x100000001b3);
        }
    }
}

/// 将 SVG 中任何默认或黑色 `fill` / `stroke` 适配为暗黑主题浅白前景（透明背景）。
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

/// 读取从 `backslash_idx` 开始的 ASCII 宏名，返回 `(结束字节偏移, 宏名不含反斜杠)`。
fn read_macro_name(s: &str, backslash_idx: usize) -> Option<(usize, &str)> {
    let bytes = s.as_bytes();
    if backslash_idx >= bytes.len() || bytes[backslash_idx] != b'\\' {
        return None;
    }
    let start = backslash_idx + 1;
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

fn skip_spaces(s: &str, mut idx: usize) -> usize {
    let bytes = s.as_bytes();
    while idx < bytes.len() && bytes[idx].is_ascii_whitespace() {
        idx += 1;
    }
    idx
}

/// 读取一个 TeX 参数：`{...}` 或单个宏 `\alpha` 或单个字符。
fn read_tex_arg(s: &str, start: usize) -> Option<(&str, usize)> {
    let idx = skip_spaces(s, start);
    let bytes = s.as_bytes();
    if idx >= bytes.len() {
        return None;
    }

    if bytes[idx] == b'{' {
        let mut depth = 0usize;
        let mut i = idx;
        while i < bytes.len() {
            match bytes[i] {
                b'\\' if i + 1 < bytes.len() => {
                    i += 2;
                    continue;
                }
                b'{' => depth += 1,
                b'}' => {
                    depth = depth.saturating_sub(1);
                    if depth == 0 {
                        return Some((&s[idx + 1..i], i + 1));
                    }
                }
                _ => {}
            }
            i += 1;
        }
        // 未闭合花括号：优雅取剩余内容，绝不 panic
        return Some((&s[idx + 1..], bytes.len()));
    }

    if bytes[idx] == b'\\' {
        if let Some((end, _)) = read_macro_name(s, idx) {
            return Some((&s[idx..end], end));
        }
    }

    let ch = s[idx..].chars().next()?;
    Some((&s[idx..idx + ch.len_utf8()], idx + ch.len_utf8()))
}

fn map_blackboard_bold(ch: char) -> char {
    match ch {
        'R' => 'ℝ',
        'E' => '𝔼',
        'N' => 'ℕ',
        'Z' => 'ℤ',
        'P' => 'ℙ',
        'Q' => 'ℚ',
        'C' => 'ℂ',
        'H' => 'ℍ',
        'F' => '𝔽',
        'K' => '𝕂',
        other => other,
    }
}

fn map_latex_symbol(cmd: &str) -> Option<&'static str> {
    let sym = match cmd {
        // 小写希腊字母
        "alpha" => "α",
        "beta" => "β",
        "gamma" => "γ",
        "delta" => "δ",
        "epsilon" | "varepsilon" => "ε",
        "zeta" => "ζ",
        "eta" => "η",
        "theta" | "vartheta" => "θ",
        "iota" => "ι",
        "kappa" => "κ",
        "lambda" => "λ",
        "mu" => "μ",
        "nu" => "ν",
        "xi" => "ξ",
        "pi" | "varpi" => "π",
        "rho" | "varrho" => "ρ",
        "sigma" | "varsigma" => "σ",
        "tau" => "τ",
        "upsilon" => "υ",
        "phi" | "varphi" => "φ",
        "chi" => "χ",
        "psi" => "ψ",
        "omega" => "ω",

        // 大写希腊字母
        "Gamma" => "Γ",
        "Delta" => "Δ",
        "Theta" => "Θ",
        "Lambda" => "Λ",
        "Xi" => "Ξ",
        "Pi" => "Π",
        "Sigma" => "Σ",
        "Upsilon" => "Υ",
        "Phi" => "Φ",
        "Psi" => "Ψ",
        "Omega" => "Ω",

        // 大型运算符与微积分
        "sum" => "∑",
        "prod" => "∏",
        "coprod" => "∐",
        "int" => "∫",
        "iint" => "∬",
        "iiint" => "∭",
        "oint" => "∮",
        "nabla" => "∇",
        "partial" => "∂",
        "infty" => "∞",

        // 关系与比较
        "le" | "leq" | "leqslant" => "≤",
        "ge" | "geq" | "geqslant" => "≥",
        "neq" | "ne" => "≠",
        "approx" => "≈",
        "equiv" => "≡",
        "sim" => "∼",
        "simeq" => "≃",
        "cong" => "≅",
        "propto" => "∝",
        "ll" => "≪",
        "gg" => "≫",

        // 集合与逻辑
        "in" => "∈",
        "notin" => "∉",
        "ni" => "∋",
        "subset" => "⊂",
        "subseteq" => "⊆",
        "supset" => "⊃",
        "supseteq" => "⊇",
        "cup" | "bigcup" => "∪",
        "cap" | "bigcap" => "∩",
        "emptyset" | "varnothing" => "∅",
        "forall" => "∀",
        "exists" => "∃",
        "neg" | "lnot" => "¬",
        "land" | "wedge" => "∧",
        "lor" | "vee" => "∨",

        // 箭头
        "to" | "rightarrow" => "→",
        "leftarrow" | "gets" => "←",
        "leftrightarrow" => "↔",
        "mapsto" => "↦",
        "Rightarrow" | "implies" => "⇒",
        "Leftarrow" => "⇐",
        "Leftrightarrow" | "iff" => "⇔",
        "uparrow" => "↑",
        "downarrow" => "↓",

        // 二元运算与杂项
        "times" => "×",
        "cdot" => "·",
        "cdots" => "⋯",
        "ldots" | "dots" => "…",
        "vdots" => "⋮",
        "ddots" => "⋱",
        "pm" => "±",
        "mp" => "∓",
        "div" => "÷",
        "circ" => "∘",
        "oplus" => "⊕",
        "otimes" => "⊗",
        "perp" => "⊥",
        "parallel" => "∥",
        "langle" => "⟨",
        "rangle" => "⟩",
        "ell" => "ℓ",
        "hbar" => "ℏ",
        "Re" => "ℜ",
        "Im" => "ℑ",
        "aleph" => "ℵ",
        "star" => "⋆",
        "dagger" => "†",
        "prime" => "′",
        "mid" => "∣",

        _ => return None,
    };
    Some(sym)
}

fn try_map_superscript(s: &str) -> Option<String> {
    if s.is_empty() {
        return Some(String::new());
    }
    let mut out = String::new();
    for ch in s.chars() {
        let mapped = match ch {
            '0' => '⁰',
            '1' => '¹',
            '2' => '²',
            '3' => '³',
            '4' => '⁴',
            '5' => '⁵',
            '6' => '⁶',
            '7' => '⁷',
            '8' => '⁸',
            '9' => '⁹',
            '+' => '⁺',
            '-' => '⁻',
            '=' => '⁼',
            '(' => '⁽',
            ')' => '⁾',
            'n' => 'ⁿ',
            'i' => 'ⁱ',
            'T' => 'ᵀ',
            ' ' => continue,
            _ => return None,
        };
        out.push(mapped);
    }
    Some(out)
}

fn to_superscript_str(s: &str) -> String {
    try_map_superscript(s).unwrap_or_else(|| s.to_string())
}

fn try_map_subscript(s: &str) -> Option<String> {
    if s.is_empty() {
        return Some(String::new());
    }
    let mut out = String::new();
    for ch in s.chars() {
        let mapped = match ch {
            '0' => '₀',
            '1' => '₁',
            '2' => '₂',
            '3' => '₃',
            '4' => '₄',
            '5' => '₅',
            '6' => '₆',
            '7' => '₇',
            '8' => '₈',
            '9' => '₉',
            '+' => '₊',
            '-' => '₋',
            '=' => '₌',
            '(' => '₍',
            ')' => '₎',
            'a' => 'ₐ',
            'e' => 'ₑ',
            'h' => 'ₕ',
            'i' => 'ᵢ',
            'j' => 'ⱼ',
            'k' => 'ₖ',
            'l' => 'ₗ',
            'm' => 'ₘ',
            'n' => 'ₙ',
            'o' => 'ₒ',
            'p' => 'ₚ',
            'r' => 'ᵣ',
            's' => 'ₛ',
            't' => 'ₜ',
            'u' => 'ᵤ',
            'v' => 'ᵥ',
            'x' => 'ₓ',
            ' ' => continue,
            _ => return None,
        };
        out.push(mapped);
    }
    Some(out)
}

fn collapse_spaces(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    let mut prev_space = false;
    for ch in s.trim().chars() {
        if ch == ' ' || ch == '\t' {
            if !prev_space {
                out.push(' ');
                prev_space = true;
            }
        } else {
            out.push(ch);
            prev_space = false;
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_render_gaussian_integral_to_rgba() {
        let tex = r"\int_0^\infty e^{-x^2}\,dx = \frac{\sqrt{\pi}}{2}";
        let (w, h, rgba) = render_tex_to_rgba(tex, true, 2.0)
            .expect("Gaussian integral should render cleanly via leaf-math + resvg");

        assert!(w > 0 && h > 0, "rendered dimensions must be positive: {w}x{h}");
        assert_eq!(rgba.len(), w * h * 4);

        let non_transparent_pixels = rgba.chunks_exact(4).filter(|px| px[3] > 0).count();
        assert!(
            non_transparent_pixels > 0,
            "rendered formula must contain visible non-transparent pixels"
        );
    }

    #[test]
    fn test_invalid_tex_triggers_unicode_fallback_without_panic() {
        let bad_cases = [
            r"\frac{a",
            r"\unsupportedcmd{\alpha + \beta} \in \mathbb{R}^2",
            r"\sqrt{",
            r"x^{2 + \nabla",
        ];

        for bad in bad_cases {
            let err = render_tex_to_rgba(bad, true, 2.0);
            assert!(err.is_err(), "invalid TeX `{bad}` should return Err");

            let fallback = latex_to_unicode_fallback(bad);
            assert!(
                !fallback.is_empty(),
                "Unicode fallback for `{bad}` must not be empty"
            );
        }

        let pretty = latex_to_unicode_fallback(r"\sum_{i=0}^\infty \alpha_i \in \mathbb{R}^2");
        assert!(pretty.contains('∑'), "got: {pretty}");
        assert!(pretty.contains('α'), "got: {pretty}");
        assert!(pretty.contains('∈'), "got: {pretty}");
        assert!(pretty.contains('ℝ'), "got: {pretty}");
        assert!(pretty.contains('²'), "got: {pretty}");
    }

    #[test]
    fn test_normalize_latex_replaces_macros() {
        assert_eq!(
            normalize_latex(r"  f(x) \coloneqq \int x \dd x  "),
            r"f(x) := \int x \mathrm{d} x"
        );
        assert_eq!(
            normalize_latex(r"a \eqqcolon b + \ddot{x}"),
            r"a =: b + \ddot{x}"
        );
    }
}
