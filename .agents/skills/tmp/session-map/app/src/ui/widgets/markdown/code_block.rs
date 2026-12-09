use std::collections::hash_map::DefaultHasher;
use std::collections::{HashMap, VecDeque};
use std::hash::{Hash, Hasher};
use std::sync::OnceLock;
use std::time::Duration;

use egui::text::LayoutJob;
use egui::{
    pos2, vec2, Align, Color32, FontId, Frame, Layout, Margin, RichText, Rounding, ScrollArea,
    Sense, Stroke, TextFormat, Ui,
};
use syntect::parsing::{ParseState, ScopeStack, SyntaxReference, SyntaxSet};
use syntect::util::LinesWithEndings;

use crate::ui::icons::{icon_view, Icon};
use crate::ui::tokens::{colors, radii, spacing};

/// 复制反馈保持时长（秒）。
const COPY_FEEDBACK_SECS: f64 = 1.8;
/// 语法高亮 LayoutJob 热缓存容量上限（防止长会话内存膨胀）。
const MAX_HIGHLIGHT_JOBS: usize = 64;

/// 进程级只读冷资产：全局共享的 `syntect` 语法集，首次懒加载一次，永不随面板开关重复反序列化与释放。
static GLOBAL_SYNTAX_SET: OnceLock<SyntaxSet> = OnceLock::new();

#[inline]
fn global_syntax_set() -> &'static SyntaxSet {
    GLOBAL_SYNTAX_SET.get_or_init(SyntaxSet::load_defaults_newlines)
}

/// 代码块语法高亮与复制反馈状态管理器（轻量无重资产，可零开销构造与释放）。
#[derive(Default)]
pub struct CodeHighlighter {
    /// 热计算缓存：`(code_hash, font_size_bits) -> LayoutJob`。
    job_cache: HashMap<(u64, u32), LayoutJob>,
    job_order: VecDeque<(u64, u32)>,
    /// 记录最近一次复制的代码块 `(content_hash, copied_at_time)`。
    copied_hash: Option<(u64, f64)>,
}

impl CodeHighlighter {
    /// 创建一个轻量高亮器（共享进程级 `OnceLock<SyntaxSet>`）。
    pub fn new() -> Self {
        Self::default()
    }

    /// 将给定语言与源代码分词为带颜色令牌的文本段序列（永不 panic）。
    pub fn highlight_spans(&self, lang: &str, code: &str) -> Vec<(String, Color32)> {
        if code.is_empty() {
            return Vec::new();
        }

        let syntax_set = global_syntax_set();
        let syntax = self.find_syntax(lang);
        let mut parse_state = ParseState::new(syntax);
        let mut scope_stack = ScopeStack::new();
        let mut spans: Vec<(String, Color32)> = Vec::new();

        for line in LinesWithEndings::from(code) {
            highlight_line(line, &mut parse_state, syntax_set, &mut scope_stack, &mut spans);
        }

        spans
    }

    /// 构建供 `egui::Label` 使用的不折行等宽 `LayoutJob`。
    pub fn build_layout_job(&self, lang: &str, code: &str, font_id: FontId) -> LayoutJob {
        let mut job = LayoutJob::default();
        job.wrap.max_width = f32::INFINITY;

        for (text, color) in self.highlight_spans(lang, code) {
            job.append(&text, 0.0, TextFormat::simple(font_id.clone(), color));
        }

        job
    }

    /// 带 LRU 容量上限的 `LayoutJob` 热缓存查询，避免每帧重跑正则分词。
    pub fn get_or_build_layout_job(
        &mut self,
        lang: &str,
        code: &str,
        font_id: FontId,
    ) -> LayoutJob {
        let key = (compute_code_hash(lang, code), font_id.size.to_bits());
        if let Some(cached) = self.job_cache.get(&key) {
            return cached.clone();
        }
        let job = self.build_layout_job(lang, code, font_id);
        if self.job_cache.len() >= MAX_HIGHLIGHT_JOBS {
            if let Some(oldest) = self.job_order.pop_front() {
                self.job_cache.remove(&oldest);
            }
        }
        self.job_order.push_back(key);
        self.job_cache.insert(key, job.clone());
        job
    }

    /// 根据语言标识符解析对应的 `syntect` 语法定义，找不到时回退到纯文本。
    fn find_syntax(&self, lang: &str) -> &SyntaxReference {
        let syntax_set = global_syntax_set();
        let raw = lang.trim();
        if raw.is_empty() {
            return syntax_set.find_syntax_plain_text();
        }

        let lower = raw.to_ascii_lowercase();
        let normalized = normalize_lang_alias(&lower);

        syntax_set
            .find_syntax_by_token(normalized)
            .or_else(|| syntax_set.find_syntax_by_extension(normalized))
            .or_else(|| syntax_set.find_syntax_by_token(&lower))
            .or_else(|| syntax_set.find_syntax_by_name(raw))
            .unwrap_or_else(|| syntax_set.find_syntax_plain_text())
    }
}

fn highlight_line(
    line: &str,
    parse_state: &mut ParseState,
    syntax_set: &SyntaxSet,
    scope_stack: &mut ScopeStack,
    spans: &mut Vec<(String, Color32)>,
) {
    let Ok(ops) = parse_state.parse_line(line, syntax_set) else {
        push_merged_span(spans, line, colors::TEXT_PRIMARY);
        return;
    };

    let mut cursor = 0usize;
    for (offset, op) in ops {
        let end = offset.min(line.len());
        if end > cursor {
            push_line_slice(line, cursor..end, scope_stack, spans);
            cursor = end;
        }
        let _ = scope_stack.apply(&op);
    }
    push_line_slice(line, cursor..line.len(), scope_stack, spans);
}

fn push_line_slice(
    line: &str,
    range: std::ops::Range<usize>,
    scope_stack: &ScopeStack,
    spans: &mut Vec<(String, Color32)>,
) {
    if range.end <= range.start {
        return;
    }
    if let Some(slice) = line.get(range) {
        push_merged_span(spans, slice, scope_stack_to_color(scope_stack));
    }
}

/// 渲染 X Dark 风格语法高亮代码块卡片（默认 1.0 缩放）。
pub fn render_code_block(
    ui: &mut Ui,
    lang: &str,
    code: &str,
    highlighter: &mut CodeHighlighter,
) {
    render_code_block_scaled(ui, lang, code, 1.0, highlighter);
}

/// 渲染 X Dark 风格语法高亮代码块卡片，支持按 `font_scale` 缩放等宽字号。
pub fn render_code_block_scaled(
    ui: &mut Ui,
    lang: &str,
    code: &str,
    font_scale: f32,
    highlighter: &mut CodeHighlighter,
) {
    let hash = compute_code_hash(lang, code);
    let now = ui.input(|i| i.time);
    let is_copied = resolve_copied_state(ui, highlighter, hash, now);
    let display_lang = if lang.trim().is_empty() {
        "code"
    } else {
        lang.trim()
    };

    let card_resp = Frame::none()
        .fill(colors::BG_CANVAS)
        .stroke(Stroke::new(1.0, colors::DIVIDER))
        .rounding(Rounding::same(radii::MD))
        .inner_margin(Margin::ZERO)
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            render_code_header(ui, display_lang, code, hash, now, is_copied, highlighter);
            paint_code_divider(ui);
            render_code_body(ui, lang, code, hash, font_scale, highlighter);
        });

    paint_card_top_highlight(ui, card_resp.response.rect);
}

fn resolve_copied_state(
    ui: &Ui,
    highlighter: &mut CodeHighlighter,
    hash: u64,
    now: f64,
) -> bool {
    match highlighter.copied_hash {
        Some((h, ts)) if h == hash && (now - ts) < COPY_FEEDBACK_SECS => {
            let remaining = (COPY_FEEDBACK_SECS - (now - ts)).max(0.05);
            ui.ctx()
                .request_repaint_after(Duration::from_secs_f64(remaining));
            true
        }
        Some((_, ts)) if (now - ts) >= COPY_FEEDBACK_SECS => {
            highlighter.copied_hash = None;
            false
        }
        _ => false,
    }
}

fn render_code_header(
    ui: &mut Ui,
    display_lang: &str,
    code: &str,
    hash: u64,
    now: f64,
    is_copied: bool,
    highlighter: &mut CodeHighlighter,
) {
    Frame::none()
        .fill(colors::BG_SURFACE)
        .rounding(Rounding {
            nw: radii::MD,
            ne: radii::MD,
            sw: 0.0,
            se: 0.0,
        })
        .inner_margin(Margin::symmetric(spacing::MD, spacing::XS + 2.0))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = spacing::XS + 2.0;
                icon_view(ui, Icon::Code, 13.0, colors::TEXT_MUTED);
                ui.label(
                    RichText::new(display_lang)
                        .size(11.5)
                        .monospace()
                        .color(colors::TEXT_SECONDARY),
                );
                render_code_copy_slot(ui, code, hash, now, is_copied, highlighter);
            });
        });
}

fn render_code_copy_slot(
    ui: &mut Ui,
    code: &str,
    hash: u64,
    now: f64,
    is_copied: bool,
    highlighter: &mut CodeHighlighter,
) {
    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
        if !render_copy_button(ui, is_copied) {
            return;
        }
        ui.ctx().copy_text(code.to_string());
        highlighter.copied_hash = Some((hash, now));
        ui.ctx()
            .request_repaint_after(Duration::from_secs_f64(COPY_FEEDBACK_SECS));
    });
}

fn paint_code_divider(ui: &mut Ui) {
    let (_, sep_rect) = ui.allocate_space(vec2(ui.available_width(), 1.0));
    if ui.is_rect_visible(sep_rect) {
        ui.painter().line_segment(
            [sep_rect.left_center(), sep_rect.right_center()],
            Stroke::new(1.0, colors::DIVIDER),
        );
    }
}

fn render_code_body(
    ui: &mut Ui,
    lang: &str,
    code: &str,
    hash: u64,
    font_scale: f32,
    highlighter: &mut CodeHighlighter,
) {
    let safe_scale = if font_scale.is_finite() {
        font_scale.clamp(0.5, 3.0)
    } else {
        1.0
    };
    Frame::none()
        .inner_margin(Margin::symmetric(spacing::MD, spacing::SM + 2.0))
        .show(ui, |ui| {
            let font_id = FontId::monospace(12.5 * safe_scale);
            let job = highlighter.get_or_build_layout_job(lang, code, font_id);

            ScrollArea::horizontal()
                .id_salt(("code_block_scroll", hash))
                .auto_shrink([false, true])
                .show(ui, |ui| {
                    ui.add(egui::Label::new(job).selectable(true));
                });
        });
}

fn paint_card_top_highlight(ui: &Ui, rect: egui::Rect) {
    if !ui.is_rect_visible(rect) {
        return;
    }
    let hl_x0 = rect.left() + radii::MD;
    let hl_x1 = rect.right() - radii::MD;
    if hl_x1 > hl_x0 {
        ui.painter().line_segment(
            [pos2(hl_x0, rect.top() + 1.0), pos2(hl_x1, rect.top() + 1.0)],
            Stroke::new(1.0, colors::TOP_HIGHLIGHT),
        );
    }
}

/// 渲染右上角复制按钮，返回本帧是否被点击。
fn render_copy_button(ui: &mut Ui, is_copied: bool) -> bool {
    let (icon, label, fg) = if is_copied {
        (Icon::Check, "已复制", colors::LIVE_GREEN)
    } else {
        (Icon::Copy, "复制", colors::TEXT_MUTED)
    };

    let bg = if is_copied {
        colors::BG_ELEVATED
    } else {
        colors::BG_PILL
    };

    let btn_resp = Frame::none()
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

    if btn_resp.hovered() {
        ui.ctx().set_cursor_icon(egui::CursorIcon::PointingHand);
    }

    btn_resp.on_hover_text("复制代码块内容").clicked()
}

fn compute_code_hash(lang: &str, code: &str) -> u64 {
    let mut hasher = DefaultHasher::new();
    lang.hash(&mut hasher);
    code.hash(&mut hasher);
    hasher.finish()
}

fn push_merged_span(spans: &mut Vec<(String, Color32)>, slice: &str, color: Color32) {
    if slice.is_empty() {
        return;
    }
    if let Some((prev_text, prev_color)) = spans.last_mut() {
        if *prev_color == color {
            prev_text.push_str(slice);
            return;
        }
    }
    spans.push((slice.to_string(), color));
}

fn normalize_lang_alias(lang: &str) -> &str {
    match lang {
        "rs" | "rust" => "rs",
        "py" | "python" | "python3" => "py",
        "js" | "javascript" | "jsx" | "mjs" | "cjs" => "js",
        "ts" | "typescript" | "tsx" => "js",
        "sh" | "bash" | "zsh" | "shell" => "sh",
        "yml" | "yaml" => "yaml",
        "cpp" | "c++" | "cxx" | "cc" => "cpp",
        "md" | "markdown" => "md",
        "tex" | "latex" => "tex",
        other => other,
    }
}

/// 将 `syntect` 的 `ScopeStack` 映射到工程令牌色彩（严禁硬编码颜色）。
fn scope_stack_to_color(stack: &ScopeStack) -> Color32 {
    for scope in stack.scopes.iter().rev() {
        let name = scope.build_string();

        if name.starts_with("comment") {
            return colors::SYNTAX_COMMENT;
        }
        if name.starts_with("string") {
            return colors::SYNTAX_STRING;
        }
        if name.starts_with("constant.numeric")
            || name.starts_with("constant.language")
            || name.starts_with("constant.character")
        {
            return colors::SYNTAX_NUMBER;
        }
        if name.starts_with("keyword.operator") {
            return colors::SYNTAX_OPERATOR;
        }
        if name.starts_with("keyword")
            || name.starts_with("storage.type")
            || name.starts_with("storage.modifier")
        {
            return colors::SYNTAX_KEYWORD;
        }
        if name.starts_with("entity.name.function")
            || name.starts_with("support.function")
            || name.starts_with("variable.function")
        {
            return colors::SYNTAX_FUNC;
        }
        if name.starts_with("entity.name.type")
            || name.starts_with("entity.name.struct")
            || name.starts_with("entity.name.enum")
            || name.starts_with("entity.name.trait")
            || name.starts_with("entity.name.class")
            || name.starts_with("entity.name.interface")
            || name.starts_with("entity.other.inherited-class")
            || name.starts_with("support.type")
            || name.starts_with("support.class")
        {
            return colors::SYNTAX_TYPE;
        }
    }

    colors::TEXT_PRIMARY
}

#[cfg(test)]
mod tests {
    use std::collections::HashSet;

    use super::*;

    #[test]
    fn highlights_rust_code_into_multiple_colored_spans_without_panic() {
        let highlighter = CodeHighlighter::default();
        let rust_code = "\
// 计算平方和
pub fn sum_squares(n: usize) -> usize {
    let label = \"result\";
    let mut acc = 0;
    for i in 1..=n {
        acc += i * i;
    }
    println!(\"{label}: {acc}\");
    acc
}
";
        let spans = highlighter.highlight_spans("rust", rust_code);
        assert!(!spans.is_empty());

        let reconstructed: String = spans.iter().map(|(s, _)| s.as_str()).collect();
        assert_eq!(reconstructed, rust_code);

        let distinct_colors: HashSet<Color32> = spans.iter().map(|(_, c)| *c).collect();
        assert!(
            distinct_colors.len() >= 4,
            "expected multi-color Rust highlighting, got {distinct_colors:?}"
        );
        assert!(distinct_colors.contains(&colors::SYNTAX_COMMENT));
        assert!(distinct_colors.contains(&colors::SYNTAX_KEYWORD));
        assert!(distinct_colors.contains(&colors::SYNTAX_STRING));
    }

    #[test]
    fn highlights_python_code_into_multiple_colored_spans_without_panic() {
        let highlighter = CodeHighlighter::default();
        let py_code = "\
# 斐波那契数列
def fib(n: int) -> int:
    if n <= 1:
        return n
    msg = 'computing'
    return fib(n - 1) + fib(n - 2)
";
        let spans = highlighter.highlight_spans("python", py_code);
        assert!(!spans.is_empty());

        let reconstructed: String = spans.iter().map(|(s, _)| s.as_str()).collect();
        assert_eq!(reconstructed, py_code);

        let distinct_colors: HashSet<Color32> = spans.iter().map(|(_, c)| *c).collect();
        assert!(
            distinct_colors.len() >= 4,
            "expected multi-color Python highlighting, got {distinct_colors:?}"
        );
        assert!(distinct_colors.contains(&colors::SYNTAX_COMMENT));
        assert!(distinct_colors.contains(&colors::SYNTAX_KEYWORD));
        assert!(distinct_colors.contains(&colors::SYNTAX_STRING));
        assert!(distinct_colors.contains(&colors::SYNTAX_NUMBER));
    }

    #[test]
    fn handles_unknown_lang_and_empty_code_gracefully() {
        let highlighter = CodeHighlighter::default();
        assert!(highlighter.highlight_spans("rust", "").is_empty());

        let spans = highlighter.highlight_spans("unknown_lang_xyz", "plain text 123");
        assert!(!spans.is_empty());
        let reconstructed: String = spans.iter().map(|(s, _)| s.as_str()).collect();
        assert_eq!(reconstructed, "plain text 123");
    }
}
