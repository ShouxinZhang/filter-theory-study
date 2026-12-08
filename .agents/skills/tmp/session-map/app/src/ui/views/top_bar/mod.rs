mod window_chrome;

use egui::{Align, Layout, Ui};

use crate::ui::atoms::{icon_button, live_dot_badge, toolbar_divider, toolbar_group};
use crate::ui::i18n::{strings, Locale};
use crate::ui::icons::Icon;
use crate::ui::tokens::spacing;
use crate::ui::views::AppAction;

use self::window_chrome::{handle_title_bar_drag, render_file_menu, render_window_controls};

/// 顶栏渲染所需的只读视图状态快照。
pub struct TopBarProps<'a> {
    pub can_undo: bool,
    pub can_redo: bool,
    pub live_status: &'a str,
    pub locale: Locale,
}

fn is_live_status(status: &str) -> bool {
    let trimmed = status.trim();
    if trimmed.is_empty() {
        return false;
    }
    let lower = trimmed.to_ascii_lowercase();
    !(trimmed.contains("离线")
        || trimmed.contains("断开")
        || trimmed.contains("暂停")
        || trimmed.contains("错误")
        || trimmed.contains("失败")
        || trimmed.contains("未连接")
        || trimmed.contains("未监听")
        || lower.contains("offline")
        || lower.contains("not watching")
        || lower.contains("error"))
}

/// VS Code 风格无边框合并标题栏与视图控制条。
pub fn render_top_bar(ui: &mut Ui, props: &TopBarProps<'_>, actions: &mut Vec<AppAction>) {
    handle_title_bar_drag(ui);

    ui.horizontal_centered(|ui| {
        ui.spacing_mut().item_spacing.x = spacing::XS;
        render_left_controls(ui, props, actions);
        render_right_controls(ui, props);
    });
}

fn render_left_controls(ui: &mut Ui, props: &TopBarProps<'_>, actions: &mut Vec<AppAction>) {
    let s = strings(props.locale);

    render_file_menu(ui, props.locale, actions);
    toolbar_divider(ui);

    toolbar_group(ui, |ui| {
        ui.add_enabled_ui(props.can_undo, |ui| {
            if icon_button(ui, Icon::Undo, s.top_bar_undo_tip, false).clicked() {
                actions.push(AppAction::Undo);
            }
        });
        ui.add_enabled_ui(props.can_redo, |ui| {
            if icon_button(ui, Icon::Redo, s.top_bar_redo_tip, false).clicked() {
                actions.push(AppAction::Redo);
            }
        });
    });
    toolbar_divider(ui);

    let status_text = if props.live_status.trim().is_empty() {
        s.top_bar_not_watching
    } else {
        props.live_status.trim()
    };
    live_dot_badge(ui, status_text, is_live_status(status_text));
}

fn render_right_controls(ui: &mut Ui, props: &TopBarProps<'_>) {
    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
        ui.spacing_mut().item_spacing.x = spacing::XS;
        render_window_controls(ui, props.locale);
    });
}
