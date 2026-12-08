//! L0 多语言 (i18n) 基底模块。
//!
//! 零动态分配静态字典 (`&'static Strings`)，配合轻量动态数字/实体格式化辅助函数，
//! 支持中英双语热切换与 serde 持久化。

pub mod en;
pub mod zh;

use serde::{Deserialize, Serialize};

/// 应用界面语言枚举（默认简体中文，serde 序列化为 `"zh-cn"` / `"en-us"`）。
#[derive(Copy, Clone, Debug, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum Locale {
    #[default]
    ZhCn,
    EnUs,
}

/// 全应用静态 UI 文案字典。
#[derive(Debug, Clone, Copy)]
pub struct Strings {
    // ── App Window ──
    pub app_window_title: &'static str,

    // ── Top Bar ──
    pub menu_file: &'static str,
    pub menu_file_open_jsonl: &'static str,
    pub menu_file_refresh_sessions: &'static str,
    pub menu_file_settings: &'static str,
    pub menu_file_exit: &'static str,
    pub top_bar_toggle_outline_tip: &'static str,
    pub top_bar_toggle_graph_tip: &'static str,
    pub top_bar_no_sessions: &'static str,
    pub top_bar_no_sessions_hint: &'static str,
    pub top_bar_refresh_tip: &'static str,
    pub top_bar_open_jsonl: &'static str,
    pub top_bar_open_jsonl_tip: &'static str,
    pub top_bar_not_watching: &'static str,
    pub top_bar_demo_status: &'static str,
    pub top_bar_layout_horizontal: &'static str,
    pub top_bar_layout_horizontal_tip: &'static str,
    pub top_bar_layout_vertical: &'static str,
    pub top_bar_layout_vertical_tip: &'static str,
    pub top_bar_fit_canvas_tip: &'static str,
    pub top_bar_cross_links: &'static str,
    pub top_bar_hide_cross_links_tip: &'static str,
    pub top_bar_show_cross_links_tip: &'static str,
    pub top_bar_exit_link_mode_tip: &'static str,
    pub top_bar_enter_link_mode_tip: &'static str,
    pub top_bar_undo_tip: &'static str,
    pub top_bar_redo_tip: &'static str,
    pub top_bar_proposals_tip: &'static str,
    pub top_bar_settings_tip: &'static str,
    pub window_minimize_tip: &'static str,
    pub window_maximize_tip: &'static str,
    pub window_restore_tip: &'static str,
    pub window_close_tip: &'static str,

    // ── Graph Hidden Empty State ──
    pub graph_hidden_title: &'static str,
    pub graph_hidden_desc: &'static str,
    pub graph_hidden_expand_btn: &'static str,

    // ── Tree Outline ──
    pub outline_title: &'static str,
    pub outline_collapse_top_tip: &'static str,
    pub outline_search_hint: &'static str,
    pub outline_new_branch: &'static str,
    pub outline_new_branch_tip: &'static str,
    pub outline_cancel: &'static str,
    pub outline_create: &'static str,
    pub outline_empty_tree: &'static str,
    pub outline_no_matches: &'static str,
    pub outline_delete_topic_tip: &'static str,
    pub outline_link_complete_tip: &'static str,
    pub outline_link_start_tip: &'static str,
    pub outline_rename: &'static str,
    pub outline_add_child_tip: &'static str,
    pub outline_inspect_reply: &'static str,
    pub outline_active_badge: &'static str,
    pub outline_rename_hint: &'static str,
    pub outline_empty_prompt: &'static str,
    pub outline_ctx_is_active: &'static str,
    pub outline_ctx_set_active: &'static str,
    pub outline_ctx_move_to: &'static str,
    pub outline_new_topic_hint: &'static str,
    pub outline_move_picker_title: &'static str,
    pub outline_move_cancel_tip: &'static str,
    pub outline_move_current_suffix: &'static str,
    pub outline_default_link_label: &'static str,

    // ── Graph Canvas ──
    pub canvas_empty_hint: &'static str,
    pub canvas_default_link_label: &'static str,
    pub canvas_delete_link_tip: &'static str,
    pub canvas_delete_link_pill_tip: &'static str,
    pub canvas_inspect_reply_tip: &'static str,
    pub canvas_expand_branch_tip: &'static str,
    pub canvas_collapse_branch_tip: &'static str,
    pub canvas_unnamed_topic: &'static str,
    pub canvas_empty_input: &'static str,
    pub canvas_link_label_hint: &'static str,
    pub canvas_confirm: &'static str,
    pub canvas_cancel: &'static str,
    pub canvas_hud_zoom_out_tip: &'static str,
    pub canvas_hud_zoom_reset_tip: &'static str,
    pub canvas_hud_zoom_in_tip: &'static str,
    pub canvas_hud_fit_tip: &'static str,
    pub canvas_hud_reset_pos_tip: &'static str,

    // ── Detail Drawer ──
    pub detail_title: &'static str,
    pub detail_close_tip: &'static str,
    pub detail_mode_preview: &'static str,
    pub detail_mode_preview_tip: &'static str,
    pub detail_mode_raw: &'static str,
    pub detail_mode_raw_tip: &'static str,
    pub detail_user_prompt: &'static str,
    pub detail_agent_reply: &'static str,
    pub detail_empty_reply: &'static str,
    pub detail_node_summary: &'static str,
    pub detail_load_error_title: &'static str,
    pub detail_copied: &'static str,
    pub detail_copy_raw: &'static str,
    pub detail_copy_raw_tip: &'static str,
    pub detail_demo_reply: &'static str,
    pub detail_worked_open_file_tip: &'static str,
    pub detail_worked_toggle_cmd_tip: &'static str,
    pub detail_worked_timing_db_tip: &'static str,
    pub detail_worked_timing_log_tip: &'static str,

    // ── File Viewer Drawer ──
    pub file_viewer_no_history_tip: &'static str,
    pub file_viewer_close_tip: &'static str,
    pub file_viewer_mode_preview: &'static str,
    pub file_viewer_mode_raw: &'static str,
    pub file_viewer_raw_tip: &'static str,
    pub file_viewer_md_raw_tip: &'static str,
    pub file_viewer_md_preview_tip: &'static str,
    pub file_viewer_code_preview_tip: &'static str,
    pub file_viewer_truncated_badge: &'static str,
    pub file_viewer_error_title: &'static str,
    pub file_viewer_copied: &'static str,
    pub file_viewer_copy: &'static str,
    pub file_viewer_copy_tip: &'static str,
    pub file_viewer_save: &'static str,
    pub file_viewer_saved: &'static str,
    pub file_viewer_save_tip: &'static str,

    // ── Proposal Drawer & Card ──
    pub proposal_drawer_title: &'static str,
    pub proposal_close_tip: &'static str,
    pub proposal_empty_title: &'static str,
    pub proposal_empty_desc: &'static str,
    pub proposal_batch_title: &'static str,
    pub proposal_batch_desc: &'static str,
    pub proposal_accept_all_tip: &'static str,
    pub proposal_badge_create_topic: &'static str,
    pub proposal_badge_move_nodes: &'static str,
    pub proposal_badge_add_link: &'static str,
    pub proposal_badge_rename: &'static str,
    pub proposal_accept: &'static str,
    pub proposal_accept_tip: &'static str,
    pub proposal_reject: &'static str,
    pub proposal_reject_tip: &'static str,

    // ── Settings Modal ──
    pub settings_title: &'static str,
    pub settings_close_tip: &'static str,
    pub settings_nav_general: &'static str,
    pub settings_nav_appearance: &'static str,
    pub settings_section_general: &'static str,
    pub settings_section_appearance: &'static str,
    pub settings_language_label: &'static str,
    pub settings_language_desc: &'static str,
    pub settings_lang_zh: &'static str,
    pub settings_lang_en: &'static str,
    pub settings_shape_label: &'static str,
    pub settings_shape_desc: &'static str,
    pub settings_shape_pill: &'static str,
    pub settings_shape_rounded: &'static str,
    pub settings_shape_sharp: &'static str,
    pub settings_shape_preview_label: &'static str,
    pub settings_shape_preview_primary: &'static str,
    pub settings_shape_preview_action: &'static str,
    pub settings_colors_label: &'static str,
    pub settings_colors_desc: &'static str,
    pub settings_color_title_bar: &'static str,
    pub settings_color_activity_bar: &'static str,
    pub settings_color_surface: &'static str,
    pub settings_color_canvas: &'static str,
    pub settings_color_accent: &'static str,
    pub settings_presets_label: &'static str,
    pub settings_presets_desc: &'static str,
    pub settings_preset_x_dark: &'static str,
    pub settings_preset_linear_slate: &'static str,
    pub settings_preset_obsidian: &'static str,
    pub settings_reset_defaults: &'static str,
}

/// 根据当前语言返回对应的只读静态文案表。
pub const fn strings(locale: Locale) -> &'static Strings {
    match locale {
        Locale::ZhCn => &zh::ZH_CN,
        Locale::EnUs => &en::EN_US,
    }
}

/// 顶栏「AI 提案 (N)」按钮文案。
pub fn fmt_proposal_btn(locale: Locale, n: usize) -> String {
    match locale {
        Locale::ZhCn => format!("AI 提案 ({n})"),
        Locale::EnUs => format!("AI Proposals ({n})"),
    }
}

/// 提案抽屉标题栏「N 待审批」徽章文案。
pub fn fmt_pending_proposals(locale: Locale, n: usize) -> String {
    match locale {
        Locale::ZhCn => format!("{n} 待审批"),
        Locale::EnUs => format!("{n} pending"),
    }
}

/// 提案抽屉「全部采纳 (N)」按钮文案。
pub fn fmt_accept_all(locale: Locale, n: usize) -> String {
    match locale {
        Locale::ZhCn => format!("全部采纳 ({n})"),
        Locale::EnUs => format!("Accept All ({n})"),
    }
}

/// 轮次详情抽屉「N 次工具调用」徽章文案。
pub fn fmt_tool_calls(locale: Locale, n: usize) -> String {
    match locale {
        Locale::ZhCn => format!("{n} 次工具调用"),
        Locale::EnUs => {
            if n == 1 {
                "1 tool call".to_string()
            } else {
                format!("{n} tool calls")
            }
        }
    }
}

/// 文件预览侧边栏「返回上一个文件（历史 N 条）」悬停提示。
pub fn fmt_history_back(locale: Locale, n: usize) -> String {
    match locale {
        Locale::ZhCn => format!("返回上一个文件（历史 {n} 条）"),
        Locale::EnUs => {
            if n == 1 {
                "Back to previous file (1 in history)".to_string()
            } else {
                format!("Back to previous file ({n} in history)")
            }
        }
    }
}

/// 通用节点计数「N 节点 / N nodes」。
pub fn fmt_node_count(locale: Locale, n: usize) -> String {
    match locale {
        Locale::ZhCn => format!("{n} 节点"),
        Locale::EnUs => {
            if n == 1 {
                "1 node".to_string()
            } else {
                format!("{n} nodes")
            }
        }
    }
}

/// 提案卡片元信息栏「· N 节点 / · N nodes」。
pub fn fmt_proposal_node_count(locale: Locale, n: usize) -> String {
    match locale {
        Locale::ZhCn => format!("· {n} 节点"),
        Locale::EnUs => {
            if n == 1 {
                "· 1 node".to_string()
            } else {
                format!("· {n} nodes")
            }
        }
    }
}

/// 左侧大纲顶栏「M 分支 · N 轮」。
pub fn fmt_outline_counts(locale: Locale, topics: usize, prompts: usize) -> String {
    match locale {
        Locale::ZhCn => format!("{topics} 分支 · {prompts} 轮"),
        Locale::EnUs => {
            let t = if topics == 1 { "topic" } else { "topics" };
            let p = if prompts == 1 { "turn" } else { "turns" };
            format!("{topics} {t} · {prompts} {p}")
        }
    }
}

/// 左侧大纲连线模式横幅「连线起点: X」。
pub fn fmt_outline_link_source(locale: Locale, src_label: &str) -> String {
    match locale {
        Locale::ZhCn => format!("连线起点: {src_label}"),
        Locale::EnUs => format!("Link from: {src_label}"),
    }
}

/// 画布顶部连线模式引导横幅。
pub fn fmt_canvas_link_banner(locale: Locale, src_title: &str) -> String {
    match locale {
        Locale::ZhCn => format!("跨枝连线中（起点：{src_title}）· 点击目标节点 · Esc 取消"),
        Locale::EnUs => format!("Linking from \"{src_title}\" · Click target node · Esc to cancel"),
    }
}

/// 提案卡片：`CreateTopicAndGroup` 操作详情副文本。
pub fn fmt_proposal_create_topic_detail(
    locale: Locale,
    parent_id: &str,
    title: &str,
    n: usize,
) -> String {
    match locale {
        Locale::ZhCn => format!("在 {parent_id} 下新建主题「{title}」并归入 {n} 个节点"),
        Locale::EnUs => {
            let unit = if n == 1 { "node" } else { "nodes" };
            format!("Create topic \"{title}\" under {parent_id} and group {n} {unit}")
        }
    }
}

/// 提案卡片：`MoveNodes` 操作详情副文本。
pub fn fmt_proposal_move_nodes_detail(
    locale: Locale,
    n: usize,
    target_parent_id: &str,
) -> String {
    match locale {
        Locale::ZhCn => format!("将 {n} 个节点移动至 {target_parent_id}"),
        Locale::EnUs => {
            let unit = if n == 1 { "node" } else { "nodes" };
            format!("Move {n} {unit} to {target_parent_id}")
        }
    }
}

/// 提案卡片：`AddLink` 操作详情副文本。
pub fn fmt_proposal_add_link_detail(
    locale: Locale,
    from: &str,
    to: &str,
    label: &str,
) -> String {
    let trimmed = label.trim();
    match locale {
        Locale::ZhCn => {
            if trimmed.is_empty() {
                format!("建立跨枝连线：{from} → {to}")
            } else {
                format!("建立跨枝连线：{from} → {to}（{trimmed}）")
            }
        }
        Locale::EnUs => {
            if trimmed.is_empty() {
                format!("Add cross-branch link: {from} → {to}")
            } else {
                format!("Add cross-branch link: {from} → {to} ({trimmed})")
            }
        }
    }
}

/// 提案卡片：`RenameTopic` 操作详情副文本。
pub fn fmt_proposal_rename_detail(locale: Locale, node_id: &str, new_title: &str) -> String {
    match locale {
        Locale::ZhCn => format!("将 {node_id} 重命名为「{new_title}」"),
        Locale::EnUs => format!("Rename {node_id} to \"{new_title}\""),
    }
}

/// 顶栏热同步增量状态文案。
pub fn fmt_live_hot_sync(locale: Locale, added: usize, total: usize) -> String {
    match locale {
        Locale::ZhCn => format!("热同步 +{added} 轮 · p{total}"),
        Locale::EnUs => format!("Synced +{added} · p{total}"),
    }
}

/// 顶栏离线状态文案。
pub fn fmt_live_offline(locale: Locale, err: &str) -> String {
    match locale {
        Locale::ZhCn => format!("离线 · {err}"),
        Locale::EnUs => format!("Offline · {err}"),
    }
}

/// 轮次详情抽屉「Worked 过程折叠栏」一级标题文案。
pub fn fmt_worked_header(locale: Locale, duration_secs: Option<u64>, step_count: usize) -> String {
    match (locale, duration_secs.filter(|&s| s > 0)) {
        (Locale::EnUs, Some(s)) if s >= 60 => {
            let (m, rem) = (s / 60, s % 60);
            if rem == 0 {
                format!("Worked for {m}m")
            } else {
                format!("Worked for {m}m {rem}s")
            }
        }
        (Locale::EnUs, Some(s)) => format!("Worked for {s}s"),
        (Locale::EnUs, None) => {
            let unit = if step_count == 1 { "step" } else { "steps" };
            format!("Worked · {step_count} {unit}")
        }
        (Locale::ZhCn, Some(s)) if s >= 60 => {
            let (m, rem) = (s / 60, s % 60);
            if rem == 0 {
                format!("已工作 {m} 分钟 · {step_count} 步")
            } else {
                format!("已工作 {m} 分 {rem} 秒 · {step_count} 步")
            }
        }
        (Locale::ZhCn, Some(s)) => format!("已工作 {s} 秒 · {step_count} 步"),
        (Locale::ZhCn, None) => format!("工作过程 · {step_count} 步"),
    }
}

/// 轮次详情抽屉「Worked 过程折叠栏」动词本地化标签。
pub fn fmt_work_verb(
    locale: Locale,
    kind: crate::model::WorkStepKind,
    fallback: &str,
) -> &str {
    use crate::model::WorkStepKind;
    match locale {
        Locale::EnUs => fallback,
        Locale::ZhCn => match kind {
            WorkStepKind::Read => "查阅",
            WorkStepKind::Edit => "编辑",
            WorkStepKind::Write => "写入",
            WorkStepKind::Command => "执行",
            WorkStepKind::Subagent => "委派",
            WorkStepKind::SubagentMessage => "来自",
            WorkStepKind::Other => "调用",
        },
    }
}

fn push_en_part(parts: &mut Vec<String>, count: usize, verb: &str, singular: &str, plural: &str) {
    if count > 0 {
        let unit = if count == 1 { singular } else { plural };
        parts.push(format!("{verb} {count} {unit}"));
    }
}

fn push_zh_part(parts: &mut Vec<String>, count: usize, verb: &str, unit: &str) {
    if count > 0 {
        parts.push(format!("{verb} {count} {unit}"));
    }
}

/// 轮次详情抽屉「Worked 过程折叠栏」展开后的二级分组汇总文案。
pub fn fmt_worked_summary(locale: Locale, steps: &[crate::model::WorkStep]) -> String {
    use crate::model::WorkStepKind;
    let (mut reads, mut edits, mut writes, mut cmds, mut subs, mut msgs, mut others) =
        (0, 0, 0, 0, 0, 0, 0);
    for step in steps {
        match step.kind {
            WorkStepKind::Read => reads += 1,
            WorkStepKind::Edit => edits += 1,
            WorkStepKind::Write => writes += 1,
            WorkStepKind::Command => cmds += 1,
            WorkStepKind::Subagent => subs += 1,
            WorkStepKind::SubagentMessage => msgs += 1,
            WorkStepKind::Other => others += 1,
        }
    }
    let mut parts = Vec::new();
    match locale {
        Locale::EnUs => {
            push_en_part(&mut parts, reads, "explored", "file", "files");
            push_en_part(&mut parts, edits, "edited", "file", "files");
            push_en_part(&mut parts, writes, "wrote", "file", "files");
            push_en_part(&mut parts, cmds, "ran", "command", "commands");
            push_en_part(&mut parts, subs, "delegated", "task", "tasks");
            push_en_part(&mut parts, msgs, "received", "message", "messages");
            push_en_part(&mut parts, others, "called", "tool", "tools");
            let joined = parts.join(", ");
            let mut chars = joined.chars();
            match chars.next() {
                Some(first) => first.to_uppercase().collect::<String>() + chars.as_str(),
                None => String::new(),
            }
        }
        Locale::ZhCn => {
            push_zh_part(&mut parts, reads, "查阅", "个文件");
            push_zh_part(&mut parts, edits, "编辑", "个文件");
            push_zh_part(&mut parts, writes, "写入", "个文件");
            push_zh_part(&mut parts, cmds, "执行", "条命令");
            push_zh_part(&mut parts, subs, "委派", "个子代理");
            push_zh_part(&mut parts, msgs, "收到", "条子代理回报");
            push_zh_part(&mut parts, others, "调用", "次工具");
            parts.join("，")
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_locale_default_and_serde_roundtrip() {
        assert_eq!(Locale::default(), Locale::ZhCn);

        let zh_json = serde_json::to_string(&Locale::ZhCn).expect("serialize ZhCn");
        assert_eq!(zh_json, "\"zh-cn\"");
        let zh_back: Locale = serde_json::from_str(&zh_json).expect("deserialize ZhCn");
        assert_eq!(zh_back, Locale::ZhCn);

        let en_json = serde_json::to_string(&Locale::EnUs).expect("serialize EnUs");
        assert_eq!(en_json, "\"en-us\"");
        let en_back: Locale = serde_json::from_str(&en_json).expect("deserialize EnUs");
        assert_eq!(en_back, Locale::EnUs);
    }

    #[test]
    fn test_zh_and_en_key_fields_non_empty_and_distinct() {
        let zh = strings(Locale::ZhCn);
        let en = strings(Locale::EnUs);

        let pairs: [(&str, &str); 41] = [
            (zh.app_window_title, en.app_window_title),
            (zh.menu_file, en.menu_file),
            (zh.menu_file_open_jsonl, en.menu_file_open_jsonl),
            (zh.menu_file_refresh_sessions, en.menu_file_refresh_sessions),
            (zh.menu_file_settings, en.menu_file_settings),
            (zh.menu_file_exit, en.menu_file_exit),
            (zh.top_bar_toggle_graph_tip, en.top_bar_toggle_graph_tip),
            (zh.window_minimize_tip, en.window_minimize_tip),
            (zh.window_maximize_tip, en.window_maximize_tip),
            (zh.window_close_tip, en.window_close_tip),
            (zh.graph_hidden_title, en.graph_hidden_title),
            (zh.graph_hidden_expand_btn, en.graph_hidden_expand_btn),
            (zh.top_bar_open_jsonl, en.top_bar_open_jsonl),
            (zh.top_bar_layout_horizontal, en.top_bar_layout_horizontal),
            (zh.top_bar_layout_vertical, en.top_bar_layout_vertical),
            (zh.top_bar_cross_links, en.top_bar_cross_links),
            (zh.top_bar_settings_tip, en.top_bar_settings_tip),
            (zh.outline_title, en.outline_title),
            (zh.outline_new_branch, en.outline_new_branch),
            (zh.outline_rename, en.outline_rename),
            (zh.outline_active_badge, en.outline_active_badge),
            (zh.canvas_empty_hint, en.canvas_empty_hint),
            (zh.canvas_hud_fit_tip, en.canvas_hud_fit_tip),
            (zh.detail_title, en.detail_title),
            (zh.detail_mode_preview, en.detail_mode_preview),
            (zh.detail_mode_raw, en.detail_mode_raw),
            (zh.detail_user_prompt, en.detail_user_prompt),
            (zh.detail_agent_reply, en.detail_agent_reply),
            (zh.file_viewer_truncated_badge, en.file_viewer_truncated_badge),
            (zh.file_viewer_error_title, en.file_viewer_error_title),
            (zh.proposal_drawer_title, en.proposal_drawer_title),
            (zh.proposal_accept, en.proposal_accept),
            (zh.proposal_reject, en.proposal_reject),
            (zh.settings_title, en.settings_title),
            (zh.settings_language_label, en.settings_language_label),
            (zh.settings_nav_appearance, en.settings_nav_appearance),
            (zh.settings_shape_label, en.settings_shape_label),
            (zh.settings_shape_pill, en.settings_shape_pill),
            (zh.settings_colors_label, en.settings_colors_label),
            (zh.settings_presets_label, en.settings_presets_label),
            (zh.settings_reset_defaults, en.settings_reset_defaults),
        ];

        for (z, e) in pairs {
            assert!(!z.trim().is_empty(), "ZH_CN field must not be empty");
            assert!(!e.trim().is_empty(), "EN_US field must not be empty");
            assert_ne!(z, e, "ZH_CN and EN_US fields should differ: {z}");
        }
    }

    #[test]
    fn test_dynamic_format_helpers() {
        assert_eq!(fmt_proposal_btn(Locale::ZhCn, 3), "AI 提案 (3)");
        assert_eq!(fmt_proposal_btn(Locale::EnUs, 3), "AI Proposals (3)");
        assert_eq!(fmt_pending_proposals(Locale::ZhCn, 2), "2 待审批");
        assert_eq!(fmt_pending_proposals(Locale::EnUs, 2), "2 pending");
        assert_eq!(fmt_accept_all(Locale::ZhCn, 4), "全部采纳 (4)");
        assert_eq!(fmt_accept_all(Locale::EnUs, 4), "Accept All (4)");
        assert_eq!(fmt_tool_calls(Locale::ZhCn, 1), "1 次工具调用");
        assert_eq!(fmt_tool_calls(Locale::EnUs, 1), "1 tool call");
        assert_eq!(fmt_tool_calls(Locale::EnUs, 5), "5 tool calls");
        assert_eq!(fmt_history_back(Locale::ZhCn, 2), "返回上一个文件（历史 2 条）");
        assert_eq!(fmt_history_back(Locale::EnUs, 1), "Back to previous file (1 in history)");
        assert_eq!(fmt_node_count(Locale::ZhCn, 3), "3 节点");
        assert_eq!(fmt_node_count(Locale::EnUs, 1), "1 node");
        assert_eq!(fmt_proposal_node_count(Locale::ZhCn, 3), "· 3 节点");
        assert_eq!(fmt_proposal_node_count(Locale::EnUs, 2), "· 2 nodes");
        assert_eq!(fmt_worked_header(Locale::EnUs, Some(60), 4), "Worked for 1m");
        assert_eq!(fmt_worked_header(Locale::EnUs, Some(18), 2), "Worked for 18s");
        assert_eq!(fmt_worked_header(Locale::ZhCn, None, 5), "工作过程 · 5 步");
    }
}
