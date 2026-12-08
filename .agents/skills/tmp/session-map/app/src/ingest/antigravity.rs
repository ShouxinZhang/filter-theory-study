use serde_json::Value;

use super::extract_text_from_value;

/// Unwraps `<USER_REQUEST>...</USER_REQUEST>` if present in Antigravity user prompts.
fn unwrap_user_request(raw: &str) -> String {
    if let Some(start_idx) = raw.find("<USER_REQUEST>") {
        let after_tag = &raw[start_idx + "<USER_REQUEST>".len()..];
        if let Some(end_idx) = after_tag.find("</USER_REQUEST>") {
            let inner = after_tag[..end_idx].trim();
            if !inner.is_empty() {
                return inner.to_string();
            }
        }
    }
    raw.trim().to_string()
}

pub fn is_turn_start(val: &Value) -> bool {
    val.get("type").and_then(Value::as_str) == Some("USER_INPUT")
}

pub fn parse_user_prompt(val: &Value) -> Option<String> {
    if !is_turn_start(val) {
        return None;
    }
    let text = val
        .get("content")
        .and_then(extract_text_from_value)
        .or_else(|| val.get("text").and_then(extract_text_from_value))
        .or_else(|| val.get("prompt").and_then(extract_text_from_value))
        .unwrap_or_default();
    let cleaned = unwrap_user_request(&text);
    Some(cleaned)
}

pub fn extract_timestamp(val: &Value) -> Option<String> {
    val.get("timestamp")
        .or_else(|| val.get("created_at"))
        .and_then(|v| {
            v.as_str()
                .map(str::to_string)
                .or_else(|| v.as_i64().map(|n| n.to_string()))
                .or_else(|| v.as_f64().map(|n| format!("{n:.0}")))
        })
}

pub fn parse_agent_response(val: &Value) -> Option<String> {
    let ty = val.get("type").and_then(Value::as_str)?;
    if ty != "PLANNER_RESPONSE" {
        return None;
    }
    let text = val
        .get("response")
        .and_then(extract_text_from_value)
        .or_else(|| val.get("content").and_then(extract_text_from_value))?;
    let trimmed = text.trim();
    if trimmed.is_empty() {
        None
    } else {
        Some(trimmed.to_string())
    }
}

pub fn count_tool_calls(val: &Value) -> usize {
    let ty = val.get("type").and_then(Value::as_str).unwrap_or("");
    if ty == "PLANNER_RESPONSE" {
        if let Some(arr) = val.get("tool_calls").and_then(Value::as_array) {
            return arr.len();
        }
        return 0;
    }
    if ty == "TOOL_CALL" || ty == "FUNCTION_CALL" {
        return 1;
    }
    0
}
