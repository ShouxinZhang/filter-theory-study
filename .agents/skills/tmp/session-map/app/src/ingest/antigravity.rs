use serde_json::{Map, Value};

use crate::model::{WorkStep, WorkStepKind};

use super::{
    compute_diff_stats, extract_first_line, extract_text_from_value, make_file_url, path_basename,
};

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

fn arg_str<'a>(args: Option<&'a Map<String, Value>>, keys: &[&str]) -> Option<&'a str> {
    let map = args?;
    for key in keys {
        if let Some(s) = map.get(*key).and_then(Value::as_str).map(str::trim) {
            if !s.is_empty() {
                return Some(s);
            }
        }
    }
    None
}

fn arg_str_raw<'a>(args: Option<&'a Map<String, Value>>, keys: &[&str]) -> Option<&'a str> {
    let map = args?;
    for key in keys {
        if let Some(s) = map.get(*key).and_then(Value::as_str) {
            return Some(s);
        }
    }
    None
}

fn arg_u64(args: Option<&Map<String, Value>>, keys: &[&str]) -> Option<u64> {
    let map = args?;
    for key in keys {
        if let Some(n) = map.get(*key).and_then(Value::as_u64) {
            return Some(n);
        }
    }
    None
}

fn build_read_step(args: Option<&Map<String, Value>>) -> WorkStep {
    let path = arg_str(args, &["Path", "path"]);
    let start = arg_u64(args, &["StartLine", "start_line"]);
    let end = arg_u64(args, &["EndLine", "end_line"]);
    let line_hint = match (start, end) {
        (Some(s), Some(e)) if e >= s => Some(format!("#L{s}-{e}")),
        (Some(s), _) => Some(format!("#L{s}")),
        _ => None,
    };
    WorkStep {
        kind: WorkStepKind::Read,
        verb: "Analyzed".to_string(),
        target: path.map(path_basename).unwrap_or_else(|| "file".to_string()),
        line_hint,
        diff_stats: None,
        link_url: path.map(|p| make_file_url(p, start, end)),
        detail: None,
    }
}

fn build_edit_step(args: Option<&Map<String, Value>>) -> WorkStep {
    let path = arg_str(args, &["Path", "path"]);
    let target_str = arg_str_raw(args, &["Target", "target"]);
    let repl_str = arg_str_raw(args, &["Replacement", "replacement"]);
    let diff_stats = if target_str.is_some() || repl_str.is_some() {
        Some(compute_diff_stats(
            target_str.unwrap_or(""),
            repl_str.unwrap_or(""),
        ))
    } else {
        None
    };
    WorkStep {
        kind: WorkStepKind::Edit,
        verb: "Edited".to_string(),
        target: path.map(path_basename).unwrap_or_else(|| "file".to_string()),
        line_hint: None,
        diff_stats,
        link_url: path.map(|p| make_file_url(p, None, None)),
        detail: None,
    }
}

fn build_write_step(args: Option<&Map<String, Value>>) -> WorkStep {
    let path = arg_str(args, &["Path", "path"]);
    WorkStep {
        kind: WorkStepKind::Write,
        verb: "Wrote".to_string(),
        target: path.map(path_basename).unwrap_or_else(|| "file".to_string()),
        line_hint: None,
        diff_stats: None,
        link_url: path.map(|p| make_file_url(p, None, None)),
        detail: None,
    }
}

fn build_command_step(args: Option<&Map<String, Value>>) -> WorkStep {
    let cmd = arg_str(args, &["CommandLine", "command"]);
    let summary = arg_str(args, &["toolSummary", "summary"])
        .map(str::to_string)
        .or_else(|| cmd.map(|c| extract_first_line(c, 56)))
        .unwrap_or_else(|| "command".to_string());
    WorkStep {
        kind: WorkStepKind::Command,
        verb: "Ran".to_string(),
        target: summary,
        line_hint: None,
        diff_stats: None,
        link_url: None,
        detail: cmd.map(str::to_string),
    }
}

fn build_tool_step(tc: &Value) -> Option<WorkStep> {
    let raw_name = tc.get("name").and_then(Value::as_str).unwrap_or("").trim();
    let name = raw_name.strip_prefix("default_api:").unwrap_or(raw_name);
    if name.is_empty() || matches!(name, "update_focus" | "update_steps") {
        return None;
    }
    let args = tc.get("args").and_then(Value::as_object);
    let step = match name {
        "read_file" => build_read_step(args),
        "edit_file" => build_edit_step(args),
        "write_file" => build_write_step(args),
        "run_command" => build_command_step(args),
        "invoke_subagent" => WorkStep {
            kind: WorkStepKind::Subagent,
            verb: "Delegated".to_string(),
            target: arg_str(args, &["Role", "TypeName", "role"])
                .unwrap_or("subagent")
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

/// Extracts structured `WorkStep` entries from an Antigravity `PLANNER_RESPONSE` record.
pub fn extract_work_steps(val: &Value) -> Vec<WorkStep> {
    if val.get("type").and_then(Value::as_str) != Some("PLANNER_RESPONSE") {
        return Vec::new();
    }
    let Some(arr) = val.get("tool_calls").and_then(Value::as_array) else {
        return Vec::new();
    };
    arr.iter().filter_map(build_tool_step).collect()
}

fn unwrap_system_message(raw: &str) -> &str {
    if let Some(start_idx) = raw.find("<SYSTEM_MESSAGE>") {
        let after = &raw[start_idx + "<SYSTEM_MESSAGE>".len()..];
        let body = after
            .find("</SYSTEM_MESSAGE>")
            .map_or(after, |end_idx| &after[..end_idx]);
        return body.trim();
    }
    raw.trim()
}

/// Parses an Antigravity `SYSTEM_MESSAGE` record from a subagent/task into a `WorkStep`.
/// Pure system notifications (`sender=system` or missing sender/content) return `None`.
pub fn parse_system_message_step(val: &Value) -> Option<WorkStep> {
    if val.get("type").and_then(Value::as_str) != Some("SYSTEM_MESSAGE") {
        return None;
    }
    let raw = val
        .get("content")
        .and_then(extract_text_from_value)
        .or_else(|| val.get("text").and_then(extract_text_from_value))?;
    let inner = unwrap_system_message(&raw);
    if inner.is_empty() {
        return None;
    }

    let sender_idx = inner.find("sender=")?;
    let after_sender = &inner[sender_idx + "sender=".len()..];
    let sender_id = after_sender.split_whitespace().next()?.trim();
    if sender_id.is_empty() || sender_id.eq_ignore_ascii_case("system") {
        return None;
    }

    let body = after_sender
        .find(" content=")
        .map(|i| &after_sender[i + " content=".len()..])
        .or_else(|| {
            after_sender
                .find("content=")
                .map(|i| &after_sender[i + "content=".len()..])
        })?
        .trim();
    if body.is_empty() {
        return None;
    }

    let sender_label: String = sender_id.chars().take(8).collect();
    Some(WorkStep {
        kind: WorkStepKind::SubagentMessage,
        verb: "Message from".to_string(),
        target: sender_label,
        line_hint: None,
        diff_stats: None,
        link_url: None,
        detail: Some(body.to_string()),
    })
}
