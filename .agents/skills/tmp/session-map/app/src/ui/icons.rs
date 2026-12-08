use egui::{Align2, Color32, FontId, Painter, Rect, Response, Sense, Ui, Vec2};
use egui_phosphor::regular;

/// L1 图标枚举（共 27 枚，全部由开源 Phosphor Icons 矢量字体渲染，高分抗锯齿、零手绘锯齿）。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Icon {
    Logo,
    Menu,
    Tree,
    Branch,
    Prompt,
    Link,
    Eye,
    EyeOff,
    Sparkles,
    ChevronRight,
    ChevronDown,
    Plus,
    Trash,
    Undo,
    Redo,
    Center,
    Reply,
    Close,
    Refresh,
    Search,
    Copy,
    Check,
    Code,
    Settings,
    Minimize,
    Maximize,
    Restore,
}

impl Icon {
    pub fn all() -> [Icon; 27] {
        [
            Icon::Logo,
            Icon::Menu,
            Icon::Tree,
            Icon::Branch,
            Icon::Prompt,
            Icon::Link,
            Icon::Eye,
            Icon::EyeOff,
            Icon::Sparkles,
            Icon::ChevronRight,
            Icon::ChevronDown,
            Icon::Plus,
            Icon::Trash,
            Icon::Undo,
            Icon::Redo,
            Icon::Center,
            Icon::Reply,
            Icon::Close,
            Icon::Refresh,
            Icon::Search,
            Icon::Copy,
            Icon::Check,
            Icon::Code,
            Icon::Settings,
            Icon::Minimize,
            Icon::Maximize,
            Icon::Restore,
        ]
    }

    pub fn name(self) -> &'static str {
        match self {
            Icon::Logo => "Logo",
            Icon::Menu => "Menu",
            Icon::Tree => "Tree",
            Icon::Branch => "Branch",
            Icon::Prompt => "Prompt",
            Icon::Link => "Link",
            Icon::Eye => "Eye",
            Icon::EyeOff => "EyeOff",
            Icon::Sparkles => "Sparkles",
            Icon::ChevronRight => "ChevronRight",
            Icon::ChevronDown => "ChevronDown",
            Icon::Plus => "Plus",
            Icon::Trash => "Trash",
            Icon::Undo => "Undo",
            Icon::Redo => "Redo",
            Icon::Center => "Center",
            Icon::Reply => "Reply",
            Icon::Close => "Close",
            Icon::Refresh => "Refresh",
            Icon::Search => "Search",
            Icon::Copy => "Copy",
            Icon::Check => "Check",
            Icon::Code => "Code",
            Icon::Settings => "Settings",
            Icon::Minimize => "Minimize",
            Icon::Maximize => "Maximize",
            Icon::Restore => "Restore",
        }
    }

    /// 映射到 Phosphor Icons Regular 标准字形。
    pub fn glyph(self) -> &'static str {
        match self {
            Icon::Logo => regular::GRAPH,
            Icon::Menu => regular::TEXT_ALIGN_LEFT,
            Icon::Tree => regular::TREE_STRUCTURE,
            Icon::Branch => regular::GIT_BRANCH,
            Icon::Prompt => regular::CHAT_TEXT,
            Icon::Link => regular::LINK,
            Icon::Eye => regular::EYE,
            Icon::EyeOff => regular::EYE_SLASH,
            Icon::Sparkles => regular::SPARKLE,
            Icon::ChevronRight => regular::CARET_RIGHT,
            Icon::ChevronDown => regular::CARET_DOWN,
            Icon::Plus => regular::PLUS,
            Icon::Trash => regular::TRASH,
            Icon::Undo => regular::ARROW_U_UP_LEFT,
            Icon::Redo => regular::ARROW_U_UP_RIGHT,
            Icon::Center => regular::CROSSHAIR,
            Icon::Reply => regular::ARROW_BEND_UP_LEFT,
            Icon::Close => regular::X,
            Icon::Refresh => regular::ARROWS_CLOCKWISE,
            Icon::Search => regular::MAGNIFYING_GLASS,
            Icon::Copy => regular::COPY,
            Icon::Check => regular::CHECK,
            Icon::Code => regular::CODE,
            Icon::Settings => regular::GEAR_SIX,
            Icon::Minimize => regular::MINUS,
            Icon::Maximize => regular::SQUARE,
            Icon::Restore => regular::CORNERS_IN,
        }
    }
}

/// 在给定矩形区域内绘制 Phosphor 矢量字体图标，抗锯齿且不依赖任何硬编码颜色。
pub fn paint_icon(painter: &Painter, rect: Rect, icon: Icon, color: Color32) {
    let size = rect.width().min(rect.height());
    if size <= 1.0 {
        return;
    }
    let font_size = (size * 1.12).clamp(8.0, 64.0);
    painter.text(
        rect.center(),
        Align2::CENTER_CENTER,
        icon.glyph(),
        FontId::proportional(font_size),
        color,
    );
}

/// 独立图标控件：分配固定 `size x size` 区域并渲染指定图标。
pub fn icon_view(ui: &mut Ui, icon: Icon, size: f32, color: Color32) -> Response {
    let (rect, response) = ui.allocate_exact_size(Vec2::splat(size), Sense::hover());
    if ui.is_rect_visible(rect) {
        paint_icon(ui.painter(), rect, icon, color);
    }
    response
}
