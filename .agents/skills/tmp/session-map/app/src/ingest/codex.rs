use serde_json::Value;

use crate::model::{WorkStep, WorkStepKind};

use super::{extract_first_line, extract_text_from_value};

fn is_injected_instruction(text: &str) -> bool {
    let t = text.trim_start();
    t.starts_with("# AGENTS.md instructions")
        || t.starts_with("<environment_context>")
        || t.starts_with("<INSTRUCTIONS>")
}

pub fn parse_user_prompt(val: &Value) -> Option<String> {
    let ty = val.get("type").and_then(Value::as_str).unwrap_or("");

    // Format 1: Codex rollout event_msg { payload: { type: "user_message", message: "..." } }
    if ty == "event_msg" {
        let payload = val.get("payload")?;
        if payload.get("type").and_then(Value::as_str) == Some("user_message") {
            let text = payload
                .get("message")
                .and_then(extract_text_from_value)
                .or_else(|| payload.get("text").and_then(extract_text_from_value))
                .or_else(|| payload.get("content").and_then(extract_text_from_value))?;
            let trimmed = text.trim();
            if !trimmed.is_empty() {
                return Some(trimmed.to_string());
            }
        }
        return None;
    }

    // Format 2: Codex response_item { payload: { type: "message", role: "user", content: [...] } }
    if ty == "response_item" {
        let payload = val.get("payload")?;
        if payload.get("role").and_then(Value::as_str) == Some("user") {
            let text = payload.get("content").and_then(extract_text_from_value)?;
            let trimmed = text.trim();
            if !trimmed.is_empty() && !is_injected_instruction(trimmed) {
                return Some(trimmed.to_string());
            }
        }
        return None;
    }

    // Format 3: Direct user message record (role == "user" or type == "user" / "user_message")
    let role = val.get("role").and_then(Value::as_str).unwrap_or("");
    if role == "user" || ty == "user" || ty == "user_message" {
        let text = val
            .get("content")
            .and_then(extract_text_from_value)
            .or_else(|| val.get("message").and_then(extract_text_from_value))
            .or_else(|| val.get("text").and_then(extract_text_from_value))?;
        let trimmed = text.trim();
        if !trimmed.is_empty() && !is_injected_instruction(trimmed) {
            return Some(trimmed.to_string());
        }
    }

    None
}

pub fn is_turn_start(val: &Value) -> bool {
    parse_user_prompt(val).is_some()
}

pub fn extract_timestamp(val: &Value) -> Option<String> {
    val.get("timestamp")
        .or_else(|| val.get("created_at"))
        .or_else(|| val.get("payload").and_then(|p| p.get("timestamp")))
        .and_then(|v| {
            v.as_str()
                .map(str::to_string)
                .or_else(|| v.as_i64().map(|n| n.to_string()))
                .or_else(|| v.as_f64().map(|n| format!("{n:.0}")))
        })
}

pub fn parse_agent_response(val: &Value) -> Option<String> {
    let ty = val.get("type").and_then(Value::as_str).unwrap_or("");

    if ty == "event_msg" {
        let payload = val.get("payload")?;
        if payload.get("type").and_then(Value::as_str) == Some("agent_message") {
            let text = payload
                .get("message")
                .and_then(extract_text_from_value)
                .or_else(|| payload.get("text").and_then(extract_text_from_value))?;
            let trimmed = text.trim();
            if !trimmed.is_empty() {
                return Some(trimmed.to_string());
            }
        }
        return None;
    }

    if ty == "response_item" {
        let payload = val.get("payload")?;
        if payload.get("role").and_then(Value::as_str) == Some("assistant") {
            let text = payload.get("content").and_then(extract_text_from_value)?;
            let trimmed = text.trim();
            if !trimmed.is_empty() {
                return Some(trimmed.to_string());
            }
        }
        return None;
    }

    let role = val.get("role").and_then(Value::as_str).unwrap_or("");
    if role == "assistant" || ty == "assistant" || ty == "agent_message" {
        let text = val
            .get("content")
            .and_then(extract_text_from_value)
            .or_else(|| val.get("message").and_then(extract_text_from_value))
            .or_else(|| val.get("text").and_then(extract_text_from_value))?;
        let trimmed = text.trim();
        if !trimmed.is_empty() {
            return Some(trimmed.to_string());
        }
    }

    None
}

pub fn count_tool_calls(val: &Value) -> usize {
    let ty = val.get("type").and_then(Value::as_str).unwrap_or("");
    if ty == "response_item" {
        if let Some(pt) = val
            .get("payload")
            .and_then(|p| p.get("type"))
            .and_then(Value::as_str)
        {
            if matches!(
                pt,
                "function_call" | "custom_tool_call" | "local_shell_call" | "web_search_call"
            ) {
                return 1;
            }
        }
    }
    if ty == "event_msg" {
        if let Some(pt) = val
            .get("payload")
            .and_then(|p| p.get("type"))
            .and_then(Value::as_str)
        {
            if matches!(
                pt,
                "exec_command_begin" | "mcp_tool_call_begin" | "tool_call"
            ) {
                return 1;
            }
        }
    }
    if let Some(arr) = val.get("tool_calls").and_then(Value::as_array) {
        return arr.len();
    }
    0
}

fn codex_step_from_name(name: &str, detail: Option<String>) -> WorkStep {
    let lower = name.to_ascii_lowercase();
    let is_cmd = matches!(
        lower.as_str(),
        "shell" | "exec_command" | "local_shell_call" | "exec_command_begin" | "bash"
    );
    if is_cmd {
        let target = detail
            .as_deref()
            .map(|c| extract_first_line(c, 56))
            .filter(|s| !s.is_empty())
            .unwrap_or_else(|| name.to_string());
        return WorkStep {
            kind: WorkStepKind::Command,
            verb: "Ran".to_string(),
            target,
            line_hint: None,
            diff_stats: None,
            link_url: None,
            detail,
        };
    }
    let (kind, verb) = if lower.contains("patch") || lower.contains("edit") {
        (WorkStepKind::Edit, "Edited")
    } else if lower.contains("read") {
        (WorkStepKind::Read, "Analyzed")
    } else if lower.contains("write") {
        (WorkStepKind::Write, "Wrote")
    } else {
        (WorkStepKind::Other, "Called")
    };
    WorkStep {
        kind,
        verb: verb.to_string(),
        target: name.to_string(),
        line_hint: None,
        diff_stats: None,
        link_url: None,
        detail,
    }
}

fn extract_codex_detail(payload: &Value) -> Option<String> {
    if let Some(cmd) = payload.get("command").and_then(Value::as_str) {
        return Some(cmd.to_string());
    }
    if let Some(arr) = payload.get("command").and_then(Value::as_array) {
        let joined: Vec<&str> = arr.iter().filter_map(Value::as_str).collect();
        if !joined.is_empty() {
            return Some(joined.join(" "));
        }
    }
    payload
        .get("arguments")
        .and_then(Value::as_str)
        .filter(|s| !s.trim().is_empty())
        .map(str::to_string)
}

/// Extracts structured `WorkStep` entries from a Codex transcript record.
pub fn extract_work_steps(val: &Value) -> Vec<WorkStep> {
    let ty = val.get("type").and_then(Value::as_str).unwrap_or("");
    let Some(payload) = val.get("payload") else {
        return Vec::new();
    };
    let pt = payload.get("type").and_then(Value::as_str).unwrap_or("");
    let is_resp = ty == "response_item"
        && matches!(
            pt,
            "function_call" | "custom_tool_call" | "local_shell_call" | "web_search_call"
        );
    let is_evt = ty == "event_msg"
        && matches!(pt, "exec_command_begin" | "mcp_tool_call_begin" | "tool_call");
    if !is_resp && !is_evt {
        return Vec::new();
    }
    let name = payload
        .get("name")
        .or_else(|| payload.get("tool_name"))
        .and_then(Value::as_str)
        .unwrap_or(pt);
    vec![codex_step_from_name(name, extract_codex_detail(payload))]
}
