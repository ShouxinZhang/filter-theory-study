use serde_json::Value;

use super::extract_text_from_value;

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
