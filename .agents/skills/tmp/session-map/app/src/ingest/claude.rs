use serde_json::Value;

use super::extract_text_from_value;

/// Extract only human text from Claude's `message.content`, ignoring `tool_result` blocks.
fn extract_claude_user_content(content: &Value) -> Option<String> {
    match content {
        Value::String(s) => {
            let trimmed = s.trim();
            if trimmed.is_empty() {
                None
            } else {
                Some(trimmed.to_string())
            }
        }
        Value::Array(items) => {
            let mut parts = Vec::new();
            for item in items {
                if let Some(obj) = item.as_object() {
                    let block_type = obj.get("type").and_then(Value::as_str).unwrap_or("");
                    if block_type == "tool_result" {
                        continue;
                    }
                    if block_type == "text" || block_type.is_empty() {
                        if let Some(t) = obj.get("text").and_then(Value::as_str) {
                            let trimmed = t.trim();
                            if !trimmed.is_empty() {
                                parts.push(trimmed.to_string());
                            }
                        }
                    }
                } else if let Some(s) = item.as_str() {
                    let trimmed = s.trim();
                    if !trimmed.is_empty() {
                        parts.push(trimmed.to_string());
                    }
                }
            }
            if parts.is_empty() {
                None
            } else {
                Some(parts.join("\n"))
            }
        }
        other => extract_text_from_value(other),
    }
}

pub fn parse_user_prompt(val: &Value) -> Option<String> {
    let ty = val.get("type").and_then(Value::as_str).unwrap_or("");
    let role = val.get("role").and_then(Value::as_str).unwrap_or("");
    if ty != "user" && role != "user" {
        return None;
    }
    if val.get("isMeta").and_then(Value::as_bool) == Some(true) {
        return None;
    }

    if let Some(msg) = val.get("message") {
        if let Some(content) = msg.get("content") {
            return extract_claude_user_content(content);
        }
    }
    if let Some(content) = val.get("content") {
        return extract_claude_user_content(content);
    }
    val.get("text").and_then(extract_text_from_value)
}

pub fn is_turn_start(val: &Value) -> bool {
    parse_user_prompt(val).is_some()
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
    let ty = val.get("type").and_then(Value::as_str).unwrap_or("");
    let role = val.get("role").and_then(Value::as_str).unwrap_or("");
    if ty != "assistant" && role != "assistant" {
        return None;
    }

    let content = val
        .get("message")
        .and_then(|m| m.get("content"))
        .or_else(|| val.get("content"))?;

    match content {
        Value::String(s) => {
            let trimmed = s.trim();
            if trimmed.is_empty() {
                None
            } else {
                Some(trimmed.to_string())
            }
        }
        Value::Array(items) => {
            let mut parts = Vec::new();
            for item in items {
                if let Some(obj) = item.as_object() {
                    if obj.get("type").and_then(Value::as_str) == Some("text") {
                        if let Some(t) = obj.get("text").and_then(Value::as_str) {
                            let trimmed = t.trim();
                            if !trimmed.is_empty() {
                                parts.push(trimmed.to_string());
                            }
                        }
                    }
                } else if let Some(s) = item.as_str() {
                    let trimmed = s.trim();
                    if !trimmed.is_empty() {
                        parts.push(trimmed.to_string());
                    }
                }
            }
            if parts.is_empty() {
                None
            } else {
                Some(parts.join("\n"))
            }
        }
        other => extract_text_from_value(other),
    }
}

pub fn count_tool_calls(val: &Value) -> usize {
    let ty = val.get("type").and_then(Value::as_str).unwrap_or("");
    let role = val.get("role").and_then(Value::as_str).unwrap_or("");
    if ty != "assistant" && role != "assistant" {
        return 0;
    }

    let Some(content) = val
        .get("message")
        .and_then(|m| m.get("content"))
        .or_else(|| val.get("content"))
    else {
        return 0;
    };

    if let Some(items) = content.as_array() {
        items
            .iter()
            .filter(|item| item.get("type").and_then(Value::as_str) == Some("tool_use"))
            .count()
    } else {
        0
    }
}
