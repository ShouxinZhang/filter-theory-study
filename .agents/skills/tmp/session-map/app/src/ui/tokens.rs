use std::sync::{OnceLock, RwLock};

use egui::{
    Color32, FontData, FontDefinitions, FontFamily, FontId, Rounding, Stroke, TextStyle, Vec2,
};

use crate::store::{ButtonShape, ThemeConfig};

/// 全工程唯一允许出现 `Color32::from_*` 的色彩令牌模块。
/// 严格遵循 X Dark 纯黑高对比极简美学与思维导图语义分层。
pub mod colors {
    use egui::Color32;

    // ── 背景层级（纯黑到深炭灰） ──
    pub const BG_VOID: Color32 = Color32::from_rgb(0x00, 0x00, 0x00);
    pub const BG_SURFACE: Color32 = Color32::from_rgb(0x12, 0x12, 0x12);
    pub const TITLE_BAR_BG: Color32 = Color32::from_rgb(0x1A, 0x1B, 0x20);
    pub const ACTIVITY_BAR_BG: Color32 = Color32::from_rgb(0x0E, 0x0F, 0x13);
    pub const BG_CANVAS: Color32 = Color32::from_rgb(0x0B, 0x0B, 0x0D);
    pub const BG_ELEVATED: Color32 = Color32::from_rgb(0x1C, 0x1C, 0x20);
    pub const BG_HOVER: Color32 = Color32::from_rgb(0x24, 0x24, 0x29);
    pub const BG_PRESS: Color32 = Color32::from_rgb(0x17, 0x17, 0x1B);
    pub const BG_PILL: Color32 = Color32::from_rgb(0x22, 0x22, 0x26);
    pub const BG_ACTIVE_ROW: Color32 = Color32::from_rgb(0x1E, 0x1F, 0x24);
    pub const TOOLBAR_GROUP_BG: Color32 = Color32::from_rgb(0x18, 0x18, 0x1C);

    // ── 光影与精细结构线 ──
    pub const CARD_SHADOW: Color32 = Color32::from_rgba_premultiplied(0x00, 0x00, 0x00, 0x70);
    pub const TOP_HIGHLIGHT: Color32 = Color32::from_rgba_premultiplied(0x10, 0x10, 0x10, 0x10);
    pub const INDENT_GUIDE: Color32 = Color32::from_rgb(0x2A, 0x2C, 0x34);
    pub const PORT_DOT_FILL: Color32 = Color32::from_rgb(0x5E, 0x64, 0x74);

    // ── 分割线与画布网格 ──
    pub const DIVIDER: Color32 = Color32::from_rgb(0x26, 0x26, 0x2A);
    pub const CANVAS_GRID_DOT: Color32 = Color32::from_rgb(0x1F, 0x20, 0x26);

    // ── 高对比通透文字 ──
    pub const TEXT_PRIMARY: Color32 = Color32::from_rgb(0xFF, 0xFF, 0xFF);
    pub const TEXT_SECONDARY: Color32 = Color32::from_rgb(0xC8, 0xC8, 0xD0);
    pub const TEXT_MUTED: Color32 = Color32::from_rgb(0x90, 0x94, 0x9E);

    // ── 纯白反色焦点（X Dark 标志性高对比胶囊） ──
    pub const PILL_ACTIVE_BG: Color32 = Color32::from_rgb(0xFF, 0xFF, 0xFF);
    pub const PILL_ACTIVE_HOVER: Color32 = Color32::from_rgb(0xE8, 0xE8, 0xEB);
    pub const PILL_ACTIVE_PRESS: Color32 = Color32::from_rgb(0xD4, 0xD4, 0xD8);
    pub const PILL_ACTIVE_FG: Color32 = Color32::from_rgb(0x00, 0x00, 0x00);
    pub const PILL_INACTIVE_FG: Color32 = Color32::from_rgb(0xE4, 0xE4, 0xE7);

    // ── 思维节点语义色 ──
    pub const NODE_TOPIC_BG: Color32 = Color32::from_rgb(0x1B, 0x1D, 0x24);
    pub const NODE_TOPIC_BORDER: Color32 = Color32::from_rgb(0x3A, 0x3E, 0x4C);
    pub const NODE_PROMPT_BG: Color32 = Color32::from_rgb(0x15, 0x15, 0x18);
    pub const NODE_PROMPT_BORDER: Color32 = Color32::from_rgb(0x2B, 0x2D, 0x33);
    pub const NODE_SELECTED_BORDER: Color32 = Color32::from_rgb(0xFF, 0xFF, 0xFF);
    pub const NODE_ACTIVE_TOPIC: Color32 = Color32::from_rgb(0x38, 0xBD, 0xF8);
    pub const NODE_ACTIVE_TOPIC_BG: Color32 = Color32::from_rgba_premultiplied(0x08, 0x1B, 0x23, 0x24);

    // ── 6 色克制高雅分支色带（暗黑底通透） ──
    pub const BRANCH_PALETTE: [Color32; 6] = [
        Color32::from_rgb(0x38, 0xBD, 0xF8), // 冰蓝 #38BDF8
        Color32::from_rgb(0x34, 0xD3, 0x99), // 薄荷青 #34D399
        Color32::from_rgb(0xA7, 0x8B, 0xFA), // 柔紫 #A78BFA
        Color32::from_rgb(0xFB, 0xBF, 0x24), // 暖琥珀 #FBBF24
        Color32::from_rgb(0xFB, 0x71, 0x85), // 珊瑚粉 #FB7185
        Color32::from_rgb(0x81, 0x8C, 0xF8), // 靛蓝 #818CF8
    ];

    // ── 连线与状态语义色 ──
    pub const TREE_EDGE: Color32 = Color32::from_rgb(0x3B, 0x3F, 0x4A);
    pub const CROSS_LINK: Color32 = Color32::from_rgb(0xF5, 0x9E, 0x0B);
    pub const CROSS_LINK_BG: Color32 = Color32::from_rgba_premultiplied(0x2A, 0x1B, 0x02, 0x2C);
    pub const PROPOSAL_ACCENT: Color32 = Color32::from_rgb(0xA7, 0x8B, 0xFA);
    pub const PROPOSAL_BG: Color32 = Color32::from_rgba_premultiplied(0x18, 0x14, 0x23, 0x24);
    pub const LIVE_GREEN: Color32 = Color32::from_rgb(0x22, 0xC5, 0x5E);
    pub const DANGER: Color32 = Color32::from_rgb(0xEF, 0x5F, 0x5F);

    // ── Markdown 代码语法高亮与 Eq 公式卡片语义色 ──
    pub const SYNTAX_KEYWORD: Color32 = Color32::from_rgb(0xC0, 0x84, 0xFC); // 紫罗兰关键字
    pub const SYNTAX_STRING: Color32 = Color32::from_rgb(0x6E, 0xE7, 0xB7); // 薄荷字符串
    pub const SYNTAX_COMMENT: Color32 = Color32::from_rgb(0x78, 0x7D, 0x8C); // 柔灰注释
    pub const SYNTAX_NUMBER: Color32 = Color32::from_rgb(0xFB, 0xBF, 0x24); // 暖琥珀数字/常量
    pub const SYNTAX_TYPE: Color32 = Color32::from_rgb(0x38, 0xBD, 0xF8); // 冰蓝类型
    pub const SYNTAX_FUNC: Color32 = Color32::from_rgb(0x93, 0xC5, 0xFD); // 浅天蓝函数
    pub const SYNTAX_OPERATOR: Color32 = Color32::from_rgb(0xF4, 0x72, 0xB6); // 粉红运算符
    pub const MATH_BLOCK_BG: Color32 = Color32::from_rgb(0x10, 0x12, 0x18);
    pub const MATH_BLOCK_BORDER: Color32 = Color32::from_rgb(0x2B, 0x30, 0x40);
    pub const INLINE_CODE_BG: Color32 = Color32::from_rgb(0x20, 0x22, 0x2B);
    pub const QUOTE_BAR: Color32 = Color32::from_rgb(0x4B, 0x52, 0x66);

    /// 按分支序号循环获取分支强调色。
    #[inline]
    pub fn branch_color(idx: usize) -> Color32 {
        BRANCH_PALETTE[idx % BRANCH_PALETTE.len()]
    }

    /// 按指定不透明度派生颜色，避免在业务组件中直接构造裸色。
    #[inline]
    pub fn with_alpha(c: Color32, alpha: u8) -> Color32 {
        Color32::from_rgba_unmultiplied(c.r(), c.g(), c.b(), alpha)
    }
}

pub use colors::branch_color;

/// 圆角规范。
pub mod radii {
    pub const SM: f32 = 6.0;
    pub const MD: f32 = 8.0;
    pub const LG: f32 = 12.0;
    pub const PILL: f32 = 999.0;
}

/// 布局尺寸与间距规范。
pub mod spacing {
    pub const ACTIVITY_BAR_WIDTH: f32 = 44.0;
    pub const OUTLINE_WIDTH: f32 = 286.0;
    pub const DRAWER_WIDTH: f32 = 440.0;
    pub const TOP_BAR_HEIGHT: f32 = 46.0;
    pub const XS: f32 = 4.0;
    pub const SM: f32 = 8.0;
    pub const MD: f32 = 12.0;
    pub const LG: f32 = 16.0;
}

/// 中文字体配置：优先加载 NotoSansCJK-Medium，保证高分屏与暗色背景下的汉字清晰锐利。
pub fn configure_fonts(ctx: &egui::Context) {
    let mut fonts = FontDefinitions::default();

    let candidates = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/truetype/arphic/uming.ttc",
    ];

    for path in candidates {
        if let Ok(bytes) = std::fs::read(path) {
            let font_name = "cjk_primary".to_owned();
            fonts
                .font_data
                .insert(font_name.clone(), FontData::from_owned(bytes));

            if let Some(family) = fonts.families.get_mut(&FontFamily::Proportional) {
                family.insert(0, font_name.clone());
            }
            if let Some(family) = fonts.families.get_mut(&FontFamily::Monospace) {
                family.push(font_name);
            }
            break;
        }
    }

    egui_phosphor::add_to_fonts(&mut fonts, egui_phosphor::Variant::Regular);

    ctx.set_fonts(fonts);
}

/// 应用 X Dark 纯黑极简主题到 egui 0.29 上下文。
pub fn apply_theme(ctx: &egui::Context) {
    let mut style = (*ctx.style()).clone();

    style.text_styles = [
        (TextStyle::Heading, FontId::new(18.0, FontFamily::Proportional)),
        (TextStyle::Body, FontId::new(13.5, FontFamily::Proportional)),
        (TextStyle::Button, FontId::new(13.0, FontFamily::Proportional)),
        (TextStyle::Small, FontId::new(11.5, FontFamily::Proportional)),
        (TextStyle::Monospace, FontId::new(12.5, FontFamily::Monospace)),
    ]
    .into();

    style.spacing.item_spacing = Vec2::new(spacing::SM, 6.0);
    style.spacing.window_margin = egui::Margin::same(spacing::MD);
    style.spacing.menu_margin = egui::Margin::same(6.0);
    style.spacing.button_padding = Vec2::new(10.0, 5.5);
    style.spacing.indent = 16.0;
    style.spacing.scroll = egui::style::ScrollStyle::thin();

    let mut visuals = egui::Visuals::dark();
    visuals.dark_mode = true;
    visuals.override_text_color = Some(colors::TEXT_PRIMARY);
    visuals.panel_fill = colors::BG_SURFACE;
    visuals.window_fill = colors::BG_ELEVATED;
    visuals.extreme_bg_color = colors::BG_VOID;
    visuals.faint_bg_color = colors::BG_CANVAS;
    visuals.code_bg_color = colors::BG_ELEVATED;

    visuals.window_rounding = Rounding::same(radii::LG);
    visuals.window_stroke = Stroke::new(1.0, colors::NODE_TOPIC_BORDER);
    visuals.window_shadow = egui::epaint::Shadow {
        offset: Vec2::new(0.0, 8.0),
        blur: 20.0,
        spread: 0.0,
        color: colors::CARD_SHADOW,
    };
    visuals.popup_shadow = egui::epaint::Shadow {
        offset: Vec2::new(0.0, 6.0),
        blur: 16.0,
        spread: 0.0,
        color: colors::CARD_SHADOW,
    };
    visuals.menu_rounding = Rounding::same(radii::MD);
    visuals.resize_corner_size = 10.0;
    visuals.clip_rect_margin = 4.0;

    visuals.selection.bg_fill = colors::NODE_ACTIVE_TOPIC_BG;
    visuals.selection.stroke = Stroke::new(1.0, colors::NODE_ACTIVE_TOPIC);
    visuals.hyperlink_color = colors::NODE_ACTIVE_TOPIC;
    visuals.warn_fg_color = colors::CROSS_LINK;
    visuals.error_fg_color = colors::DANGER;

    configure_widget_visuals(&mut visuals.widgets);

    style.visuals = visuals;
    ctx.set_style(style);
}

fn configure_widget_visuals(widgets: &mut egui::style::Widgets) {
    // Non-interactive
    widgets.noninteractive.bg_fill = colors::BG_SURFACE;
    widgets.noninteractive.weak_bg_fill = colors::BG_SURFACE;
    widgets.noninteractive.bg_stroke = Stroke::new(1.0, colors::DIVIDER);
    widgets.noninteractive.fg_stroke = Stroke::new(1.0, colors::TEXT_SECONDARY);
    widgets.noninteractive.rounding = Rounding::same(radii::MD);

    // Inactive
    widgets.inactive.bg_fill = colors::BG_PILL;
    widgets.inactive.weak_bg_fill = colors::BG_ELEVATED;
    widgets.inactive.bg_stroke = Stroke::new(1.0, colors::DIVIDER);
    widgets.inactive.fg_stroke = Stroke::new(1.0, colors::TEXT_PRIMARY);
    widgets.inactive.rounding = Rounding::same(radii::MD);

    // Hovered
    widgets.hovered.bg_fill = colors::BG_HOVER;
    widgets.hovered.weak_bg_fill = colors::BG_HOVER;
    widgets.hovered.bg_stroke = Stroke::new(1.0, colors::NODE_TOPIC_BORDER);
    widgets.hovered.fg_stroke = Stroke::new(1.0, colors::TEXT_PRIMARY);
    widgets.hovered.rounding = Rounding::same(radii::MD);
    widgets.hovered.expansion = 0.0;

    // Active
    widgets.active.bg_fill = colors::PILL_ACTIVE_BG;
    widgets.active.weak_bg_fill = colors::BG_ACTIVE_ROW;
    widgets.active.bg_stroke = Stroke::new(1.0, colors::NODE_SELECTED_BORDER);
    widgets.active.fg_stroke = Stroke::new(1.0, colors::PILL_ACTIVE_FG);
    widgets.active.rounding = Rounding::same(radii::MD);
    widgets.active.expansion = 0.0;

    // Open (dropdowns / menus)
    widgets.open.bg_fill = colors::BG_ELEVATED;
    widgets.open.weak_bg_fill = colors::BG_ELEVATED;
    widgets.open.bg_stroke = Stroke::new(1.0, colors::NODE_TOPIC_BORDER);
    widgets.open.fg_stroke = Stroke::new(1.0, colors::TEXT_PRIMARY);
    widgets.open.rounding = Rounding::same(radii::MD);
}

#[derive(Debug, Clone, Copy)]
struct RuntimeTheme {
    button_shape: ButtonShape,
    title_bar_bg: Color32,
    activity_bar_bg: Color32,
    surface_bg: Color32,
    canvas_bg: Color32,
    accent_color: Color32,
}

impl Default for RuntimeTheme {
    fn default() -> Self {
        Self::from_config(&ThemeConfig::default())
    }
}

impl RuntimeTheme {
    fn from_config(cfg: &ThemeConfig) -> Self {
        let to_c32 = |rgb: [u8; 3]| Color32::from_rgb(rgb[0], rgb[1], rgb[2]);
        Self {
            button_shape: cfg.button_shape,
            title_bar_bg: to_c32(cfg.title_bar_bg),
            activity_bar_bg: to_c32(cfg.activity_bar_bg),
            surface_bg: to_c32(cfg.surface_bg),
            canvas_bg: to_c32(cfg.canvas_bg),
            accent_color: to_c32(cfg.accent_color),
        }
    }
}

static RUNTIME_THEME: OnceLock<RwLock<RuntimeTheme>> = OnceLock::new();

#[inline]
fn runtime_theme_lock() -> &'static RwLock<RuntimeTheme> {
    RUNTIME_THEME.get_or_init(|| RwLock::new(RuntimeTheme::default()))
}

#[inline]
fn read_runtime_theme() -> RuntimeTheme {
    runtime_theme_lock()
        .read()
        .map(|guard| *guard)
        .unwrap_or_default()
}

#[inline]
fn derive_accent_bg(accent: Color32) -> Color32 {
    colors::with_alpha(accent, 36)
}

/// 将 `ThemeConfig` 同步到进程级运行时主题令牌，并即时刷新 egui 上下文视觉样式。
pub fn sync_runtime_theme(ctx: &egui::Context, cfg: &ThemeConfig) {
    let next = RuntimeTheme::from_config(cfg);
    if let Ok(mut guard) = runtime_theme_lock().write() {
        *guard = next;
    }

    let mut style = (*ctx.style()).clone();
    style.visuals.panel_fill = next.surface_bg;
    style.visuals.faint_bg_color = next.canvas_bg;
    style.visuals.selection.bg_fill = derive_accent_bg(next.accent_color);
    style.visuals.selection.stroke = Stroke::new(1.0, next.accent_color);
    style.visuals.hyperlink_color = next.accent_color;
    style.visuals.widgets.noninteractive.bg_fill = next.surface_bg;
    style.visuals.widgets.noninteractive.weak_bg_fill = next.surface_bg;
    ctx.set_style(style);
}

/// 按当前运行时按钮形状计算圆角半径。
#[inline]
pub fn button_rounding(height: f32) -> Rounding {
    match read_runtime_theme().button_shape {
        ButtonShape::Pill => Rounding::same((height * 0.5).max(1.0)),
        ButtonShape::Rounded => Rounding::same(radii::MD),
        ButtonShape::Sharp => Rounding::same(3.0),
    }
}

#[inline]
pub fn title_bar_bg() -> Color32 {
    read_runtime_theme().title_bar_bg
}

#[inline]
pub fn activity_bar_bg() -> Color32 {
    read_runtime_theme().activity_bar_bg
}

#[inline]
pub fn surface_bg() -> Color32 {
    read_runtime_theme().surface_bg
}

#[inline]
pub fn canvas_bg() -> Color32 {
    read_runtime_theme().canvas_bg
}

#[inline]
pub fn accent_color() -> Color32 {
    read_runtime_theme().accent_color
}

#[inline]
pub fn accent_bg() -> Color32 {
    derive_accent_bg(read_runtime_theme().accent_color)
}
