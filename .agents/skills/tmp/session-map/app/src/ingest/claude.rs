use serde_json::{Map, Value};

use crate::model::{WorkStep, WorkStepKind};

use super::{
    compute_diff_stats, extract_first_line, extract_text_from_value, make_file_url, path_basename,
};

fn trim_non_empty(s: &str) -> Option<&str> {
    let trimmed = s.trim();
    (!trimmed.is_empty()).then_some(trimmed)
}

fn join_non_empty<'a>(parts: impl Iterator<Item = &'a str>) -> Option<String> {
    let collected: Vec<&str> = parts.collect();
    (!collected.is_empty()).then(|| collected.join("\n"))
}

fn extract_claude_user_block(item: &Value) -> Option<&str> {
    if let Some(s) = item.as_str() {
        return trim_non_empty(s);
    }
    let obj = item.as_object()?;
    let block_type = obj.get("type").and_then(Value::as_str).unwrap_or("");
    if block_type == "tool_result" {
        return None;
    }
    if block_type != "text" && !block_type.is_empty() {
        return None;
    }
    obj.get("text").and_then(Value::as_str).and_then(trim_non_empty)
}

fn extract_claude_assistant_block(item: &Value) -> Option<&str> {
    if let Some(s) = item.as_str() {
        return trim_non_empty(s);
    }
    let obj = item.as_object()?;
    if obj.get("type").and_then(Value::as_str) != Some("text") {
        return None;
    }
    obj.get("text").and_then(Value::as_str).and_then(trim_non_empty)
}

/// Extract only human text from Claude's `message.content`, ignoring `tool_result` blocks.
fn extract_claude_user_content(content: &Value) -> Option<String> {
    match content {
        Value::String(s) => trim_non_empty(s).map(str::to_string),
        Value::Array(items) => join_non_empty(items.iter().filter_map(extract_claude_user_block)),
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
        Value::String(s) => trim_non_empty(s).map(str::to_string),
        Value::Array(items) => {
            join_non_empty(items.iter().filter_map(extract_claude_assistant_block))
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

fn input_str<'a>(input: Option<&'a Map<String, Value>>, key: &str) -> Option<&'a str> {
    input?
        .get(key)
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|s| !s.is_empty())
}

fn build_claude_file_step(
    kind: WorkStepKind,
    verb: &str,
    input: Option<&Map<String, Value>>,
    with_diff: bool,
) -> WorkStep {
    let path = input_str(input, "file_path");
    let diff_stats = if with_diff {
        let old_s = input.and_then(|m| m.get("old_string")).and_then(Value::as_str);
        let new_s = input.and_then(|m| m.get("new_string")).and_then(Value::as_str);
        (old_s.is_some() || new_s.is_some())
            .then(|| compute_diff_stats(old_s.unwrap_or(""), new_s.unwrap_or("")))
    } else {
        None
    };
    WorkStep {
        kind,
        verb: verb.to_string(),
        target: path.map(path_basename).unwrap_or_else(|| "file".to_string()),
        line_hint: None,
        diff_stats,
        link_url: path.map(|p| make_file_url(p, None, None)),
        detail: None,
    }
}

fn build_claude_tool_step(item: &Value) -> Option<WorkStep> {
    if item.get("type").and_then(Value::as_str) != Some("tool_use") {
        return None;
    }
    let name = item.get("name").and_then(Value::as_str).unwrap_or("tool");
    let input = item.get("input").and_then(Value::as_object);
    let step = match name {
        "Read" => build_claude_file_step(WorkStepKind::Read, "Analyzed", input, false),
        "Edit" | "MultiEdit" => build_claude_file_step(WorkStepKind::Edit, "Edited", input, true),
        "Write" => build_claude_file_step(WorkStepKind::Write, "Wrote", input, false),
        "Bash" => {
            let cmd = input_str(input, "command");
            let target = input_str(input, "description")
                .map(str::to_string)
                .or_else(|| cmd.map(|c| extract_first_line(c, 56)))
                .unwrap_or_else(|| "Bash".to_string());
            WorkStep {
                kind: WorkStepKind::Command,
                verb: "Ran".to_string(),
                target,
                line_hint: None,
                diff_stats: None,
                link_url: None,
                detail: cmd.map(str::to_string),
            }
        }
        "Task" | "Agent" => WorkStep {
            kind: WorkStepKind::Subagent,
            verb: "Delegated".to_string(),
            target: input_str(input, "description")
                .or_else(|| input_str(input, "subagent_type"))
                .unwrap_or(name)
                .to_string(),
            line_hint: None,
            diff_stats: None,
            link_url: None,
            detail: None,
        },
        other => WorkStep {
            kind: WorkStepKind::Other,
            verb: "Called".to_string(),
            target: other.to_string(),
            line_hint: None,
            diff_stats: None,
            link_url: None,
            detail: None,
        },
    };
    Some(step)
}

/// Extracts structured `WorkStep` entries from a Claude Code assistant record.
pub fn extract_work_steps(val: &Value) -> Vec<WorkStep> {
    let ty = val.get("type").and_then(Value::as_str).unwrap_or("");
    let role = val.get("role").and_then(Value::as_str).unwrap_or("");
    if ty != "assistant" && role != "assistant" {
        return Vec::new();
    }
    let Some(items) = val
        .get("message")
        .and_then(|m| m.get("content"))
        .or_else(|| val.get("content"))
        .and_then(Value::as_array)
    else {
        return Vec::new();
    };
    items.iter().filter_map(build_claude_tool_step).collect()
}
