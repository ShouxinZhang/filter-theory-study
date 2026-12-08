pub mod agy_db;
pub mod antigravity;
pub mod claude;
pub mod codex;
pub mod detail_cache;
pub mod lazy_loader;
pub mod timing_cache;

use std::cmp::Reverse;
use std::collections::HashSet;
use std::fs::{self, File};
use std::io::{BufRead, BufReader, Seek, SeekFrom};
use std::path::{Path, PathBuf};
use std::time::SystemTime;

use chrono::{DateTime, FixedOffset, TimeZone};
use serde_json::Value;

use crate::model::{HarnessKind, SessionInfo, TurnSummary, WorkStep};

pub use detail_cache::TurnDetailCache;
pub use lazy_loader::{load_turn_detail, load_turn_detail_with};

const FIRST_LINE_MAX_CHARS: usize = 72;

fn extract_text_from_array(items: &[Value]) -> Option<String> {
    let parts: Vec<String> = items
        .iter()
        .filter_map(extract_text_from_value)
        .filter_map(|text| {
            let trimmed = text.trim();
            (!trimmed.is_empty()).then(|| trimmed.to_string())
        })
        .collect();
    (!parts.is_empty()).then(|| parts.join("\n"))
}

/// Extracts human-readable text from common JSON shapes (string, `{text}`, `{content}`, or array).
pub(crate) fn extract_text_from_value(v: &Value) -> Option<String> {
    match v {
        Value::String(s) => Some(s.clone()),
        Value::Object(map) => {
            if let Some(t) = map.get("text").and_then(Value::as_str) {
                return Some(t.to_string());
            }
            if let Some(c) = map.get("content") {
                return extract_text_from_value(c);
            }
            if let Some(m) = map.get("message") {
                return extract_text_from_value(m);
            }
            None
        }
        Value::Array(items) => extract_text_from_array(items),
        _ => None,
    }
}

/// Formats an RFC3339/ISO8601 or Unix timestamp into Beijing Time (UTC+8) `YYYY-MM-DD HH:MM:SS`.
pub(crate) fn format_timestamp_bj(raw: Option<&str>) -> String {
    let Some(s) = raw.map(str::trim).filter(|s| !s.is_empty()) else {
        return String::new();
    };
    let Some(bj_offset) = FixedOffset::east_opt(8 * 3600) else {
        return s.to_string();
    };

    if let Ok(dt) = DateTime::parse_from_rfc3339(s) {
        return dt.with_timezone(&bj_offset).format("%Y-%m-%d %H:%M:%S").to_string();
    }

    if let Ok(num) = s.parse::<i64>() {
        // Heuristic: > 10^12 is milliseconds, otherwise seconds.
        let dt_utc = if num.abs() > 1_000_000_000_000 {
            chrono::Utc.timestamp_millis_opt(num).single()
        } else {
            chrono::Utc.timestamp_opt(num, 0).single()
        };
        if let Some(dt) = dt_utc {
            return dt.with_timezone(&bj_offset).format("%Y-%m-%d %H:%M:%S").to_string();
        }
    }

    s.to_string()
}

/// Parses an RFC3339 or Unix timestamp string into Unix epoch seconds.
pub(crate) fn parse_timestamp_unix_secs(raw: Option<&str>) -> Option<i64> {
    let s = raw.map(str::trim).filter(|s| !s.is_empty())?;
    if let Ok(dt) = DateTime::parse_from_rfc3339(s) {
        return Some(dt.timestamp());
    }
    if let Ok(num) = s.parse::<i64>() {
        return Some(if num.abs() > 1_000_000_000_000 {
            num / 1000
        } else {
            num
        });
    }
    None
}

/// Extracts the file basename from a path string.
pub(crate) fn path_basename(path: &str) -> String {
    let trimmed = path.trim().trim_end_matches(['/', '\\']);
    Path::new(trimmed)
        .file_name()
        .and_then(|n| n.to_str())
        .filter(|s| !s.is_empty())
        .unwrap_or(trimmed)
        .to_string()
}

/// Builds a `file://` URL with optional `#L{start}-L{end}` anchor.
pub(crate) fn make_file_url(path: &str, start_line: Option<u64>, end_line: Option<u64>) -> String {
    let p = path.trim();
    match (start_line, end_line) {
        (Some(s), Some(e)) if e >= s => format!("file://{p}#L{s}-L{e}"),
        (Some(s), _) => format!("file://{p}#L{s}"),
        _ => format!("file://{p}"),
    }
}

/// Computes `(+added, -removed)` line counts between `target` and `replacement`
/// after stripping identical leading and trailing context lines.
pub(crate) fn compute_diff_stats(target: &str, replacement: &str) -> (usize, usize) {
    let old_lines: Vec<&str> = if target.is_empty() {
        Vec::new()
    } else {
        target.lines().collect()
    };
    let new_lines: Vec<&str> = if replacement.is_empty() {
        Vec::new()
    } else {
        replacement.lines().collect()
    };

    let prefix = old_lines
        .iter()
        .zip(new_lines.iter())
        .take_while(|(a, b)| a == b)
        .count();

    let old_rem = &old_lines[prefix..];
    let new_rem = &new_lines[prefix..];

    let suffix = old_rem
        .iter()
        .rev()
        .zip(new_rem.iter().rev())
        .take_while(|(a, b)| a == b)
        .count();

    let removed = old_rem.len().saturating_sub(suffix);
    let added = new_rem.len().saturating_sub(suffix);
    (added, removed)
}

/// Extracts the first non-empty line and truncates safely on UTF-8 char boundaries to `max_chars`.
pub(crate) fn extract_first_line(text: &str, max_chars: usize) -> String {
    let first = text
        .lines()
        .map(str::trim)
        .find(|line| !line.is_empty())
        .unwrap_or("");

    if max_chars == 0 {
        return String::new();
    }

    let char_count = first.chars().count();
    if char_count <= max_chars {
        first.to_string()
    } else if max_chars > 1 {
        let mut out: String = first.chars().take(max_chars - 1).collect();
        out.push('…');
        out
    } else {
        first.chars().take(1).collect()
    }
}

pub(crate) fn parse_user_prompt_for_harness(harness: HarnessKind, val: &Value) -> Option<String> {
    match harness {
        HarnessKind::Antigravity => antigravity::parse_user_prompt(val),
        HarnessKind::Codex => codex::parse_user_prompt(val),
        HarnessKind::ClaudeCode => claude::parse_user_prompt(val),
        HarnessKind::Unknown => antigravity::parse_user_prompt(val)
            .or_else(|| claude::parse_user_prompt(val))
            .or_else(|| codex::parse_user_prompt(val)),
    }
}

pub(crate) fn extract_timestamp_for_harness(harness: HarnessKind, val: &Value) -> Option<String> {
    match harness {
        HarnessKind::Antigravity => antigravity::extract_timestamp(val),
        HarnessKind::Codex => codex::extract_timestamp(val),
        HarnessKind::ClaudeCode => claude::extract_timestamp(val),
        HarnessKind::Unknown => antigravity::extract_timestamp(val)
            .or_else(|| claude::extract_timestamp(val))
            .or_else(|| codex::extract_timestamp(val)),
    }
}

pub(crate) fn parse_agent_response_for_harness(
    harness: HarnessKind,
    val: &Value,
) -> Option<String> {
    match harness {
        HarnessKind::Antigravity => antigravity::parse_agent_response(val),
        HarnessKind::Codex => codex::parse_agent_response(val),
        HarnessKind::ClaudeCode => claude::parse_agent_response(val),
        HarnessKind::Unknown => antigravity::parse_agent_response(val)
            .or_else(|| claude::parse_agent_response(val))
            .or_else(|| codex::parse_agent_response(val)),
    }
}

pub(crate) fn count_tool_calls_for_harness(harness: HarnessKind, val: &Value) -> usize {
    match harness {
        HarnessKind::Antigravity => antigravity::count_tool_calls(val),
        HarnessKind::Codex => codex::count_tool_calls(val),
        HarnessKind::ClaudeCode => claude::count_tool_calls(val),
        HarnessKind::Unknown => {
            antigravity::count_tool_calls(val)
                + claude::count_tool_calls(val)
                + codex::count_tool_calls(val)
        }
    }
}

pub(crate) fn extract_work_steps_for_harness(harness: HarnessKind, val: &Value) -> Vec<WorkStep> {
    match harness {
        HarnessKind::Antigravity => {
            if let Some(step) = antigravity::parse_system_message_step(val) {
                return vec![step];
            }
            antigravity::extract_work_steps(val)
        }
        HarnessKind::Codex => codex::extract_work_steps(val),
        HarnessKind::ClaudeCode => claude::extract_work_steps(val),
        HarnessKind::Unknown => {
            if let Some(step) = antigravity::parse_system_message_step(val) {
                return vec![step];
            }
            let ag = antigravity::extract_work_steps(val);
            if !ag.is_empty() {
                return ag;
            }
            let cl = claude::extract_work_steps(val);
            if !cl.is_empty() {
                return cl;
            }
            codex::extract_work_steps(val)
        }
    }
}

fn infer_harness_from_path(path: &Path) -> HarnessKind {
    let s = path.to_string_lossy();
    if s.contains("antigravity") || s.contains("transcript_full.jsonl") {
        HarnessKind::Antigravity
    } else if s.contains(".codex") || s.contains("rollout-") {
        HarnessKind::Codex
    } else if s.contains(".claude") {
        HarnessKind::ClaudeCode
    } else {
        HarnessKind::Unknown
    }
}

fn short_id(id: &str) -> String {
    id.chars().take(8).collect()
}

fn file_mtime(path: &Path) -> SystemTime {
    fs::metadata(path)
        .and_then(|m| m.modified())
        .unwrap_or(SystemTime::UNIX_EPOCH)
}

fn format_short_bj(mtime: SystemTime) -> String {
    let Some(bj_offset) = FixedOffset::east_opt(8 * 3600) else {
        return String::new();
    };
    let dt: DateTime<chrono::Utc> = mtime.into();
    dt.with_timezone(&bj_offset).format("%m-%d %H:%M").to_string()
}

fn default_session_title(session_id: &str, latest_mtime: SystemTime) -> String {
    let ts = format_short_bj(latest_mtime);
    if ts.is_empty() {
        short_id(session_id)
    } else {
        format!("{ts} · {}", short_id(session_id))
    }
}

fn load_session_entry(
    dir_path: &Path,
    seen_ids: &mut HashSet<String>,
) -> Option<(bool, SystemTime, SessionInfo)> {
    if !dir_path.is_dir() {
        return None;
    }
    let source_json = dir_path.join(".source.json");
    if !source_json.is_file() {
        return None;
    }
    let raw = fs::read_to_string(&source_json).ok()?;
    let val = serde_json::from_str::<Value>(&raw).ok()?;

    let fallback_id = dir_path
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("unknown")
        .to_string();

    let session_id = val
        .get("session_id")
        .or_else(|| val.get("sid"))
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(str::to_string)
        .unwrap_or(fallback_id);

    if !seen_ids.insert(session_id.clone()) {
        return None;
    }

    let source_path_str = val
        .get("source_path")
        .or_else(|| val.get("path"))
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|s| !s.is_empty())?;
    let source_path = PathBuf::from(source_path_str);

    let harness = val
        .get("harness")
        .and_then(Value::as_str)
        .map(HarnessKind::from_str_loose)
        .filter(|h| *h != HarnessKind::Unknown)
        .unwrap_or_else(|| infer_harness_from_path(&source_path));

    let map_dir = dir_path.join("map");
    let graph_file = map_dir.join("graph.json");
    let proposals_file = map_dir.join("agent-proposals.json");
    let has_graph = graph_file.is_file() || proposals_file.is_file();

    let latest_mtime = file_mtime(&source_path)
        .max(file_mtime(&graph_file))
        .max(file_mtime(&proposals_file));

    let title = val
        .get("title")
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(str::to_string)
        .unwrap_or_else(|| default_session_title(&session_id, latest_mtime));

    let info = SessionInfo {
        session_id,
        harness,
        title,
        source_path,
        map_dir,
    };
    Some((has_graph, latest_mtime, info))
}

/// Discovers sessions tracked in `<workspace>/.agents/.tmp/session/*/.source.json`.
///
/// Only sessions with an AI/user synced graph (`map/graph.json` or `map/agent-proposals.json`)
/// are shown by default (falling back to all `.source.json` sessions if none have a graph yet),
/// sorted by latest activity timestamp descending (newest first).
pub fn discover_sessions(workspace_root: Option<&Path>) -> Vec<SessionInfo> {
    let mut graph_synced: Vec<(SystemTime, SessionInfo)> = Vec::new();
    let mut all_subscribed: Vec<(SystemTime, SessionInfo)> = Vec::new();
    let mut seen_ids: HashSet<String> = HashSet::new();

    if let Some(ws) = workspace_root {
        let sessions_dir = ws.join(".agents").join(".tmp").join("session");
        if let Ok(entries) = fs::read_dir(&sessions_dir) {
            for entry in entries.flatten() {
                let Some((has_graph, latest_mtime, info)) =
                    load_session_entry(&entry.path(), &mut seen_ids)
                else {
                    continue;
                };
                if has_graph {
                    graph_synced.push((latest_mtime, info));
                } else {
                    all_subscribed.push((latest_mtime, info));
                }
            }
        }
    }

    let mut results = if !graph_synced.is_empty() {
        graph_synced
    } else {
        all_subscribed
    };

    results.sort_by(|(mtime_a, info_a), (mtime_b, info_b)| {
        Reverse(mtime_a)
            .cmp(&Reverse(mtime_b))
            .then_with(|| info_a.session_id.cmp(&info_b.session_id))
    });

    results.into_iter().map(|(_, info)| info).collect()
}

fn record_turn_if_prompt(
    harness: HarnessKind,
    val: &Value,
    line_start: u64,
    existing_turns: usize,
    new_turns: &mut Vec<TurnSummary>,
) {
    let Some(prompt_text) = parse_user_prompt_for_harness(harness, val) else {
        return;
    };
    if let Some(prev) = new_turns.last_mut() {
        prev.byte_len = line_start.saturating_sub(prev.byte_offset);
    }
    let ts = extract_timestamp_for_harness(harness, val);
    new_turns.push(TurnSummary {
        turn_index: existing_turns + new_turns.len(),
        first_line: extract_first_line(&prompt_text, FIRST_LINE_MAX_CHARS),
        timestamp_bj: format_timestamp_bj(ts.as_deref()),
        byte_offset: line_start,
        byte_len: 0,
    });
}

/// Incrementally parses newly appended JSONL lines starting at `from_offset`,
/// returning newly discovered `TurnSummary` entries and the new file offset.
pub fn parse_turns_incremental(
    path: &Path,
    harness: HarnessKind,
    from_offset: u64,
    existing_turns: usize,
) -> Result<(Vec<TurnSummary>, u64), String> {
    let mut file = File::open(path)
        .map_err(|e| format!("failed to open transcript {}: {e}", path.display()))?;
    let file_len = file
        .metadata()
        .map_err(|e| format!("failed to stat transcript {}: {e}", path.display()))?
        .len();

    if file_len == 0 || from_offset >= file_len {
        return Ok((Vec::new(), file_len));
    }

    file.seek(SeekFrom::Start(from_offset))
        .map_err(|e| format!("failed to seek to {from_offset} in {}: {e}", path.display()))?;

    let mut reader = BufReader::new(file);
    let mut buf = Vec::with_capacity(4096);
    let mut cursor = from_offset;
    let mut new_turns: Vec<TurnSummary> = Vec::new();

    loop {
        buf.clear();
        let line_start = cursor;
        let n = reader
            .read_until(b'\n', &mut buf)
            .map_err(|e| format!("failed to read line in {}: {e}", path.display()))?;
        if n == 0 {
            break;
        }

        let ended_with_newline = buf.ends_with(b"\n");
        let line = String::from_utf8_lossy(&buf);
        let trimmed = line.trim();

        if trimmed.is_empty() {
            cursor += n as u64;
            continue;
        }

        let Ok(val) = serde_json::from_str::<Value>(trimmed) else {
            // If an incomplete trailing line without '\n' is being written right now,
            // stop before advancing cursor so the next poll can parse it cleanly.
            if !ended_with_newline {
                break;
            }
            cursor += n as u64;
            continue;
        };

        record_turn_if_prompt(harness, &val, line_start, existing_turns, &mut new_turns);
        cursor += n as u64;
    }

    // Keep the trailing turn's `byte_len == 0` because it is still open at EOF and
    // subsequent agent responses may continue appending to it; `lazy_loader` safely
    // scans until the next USER_INPUT or EOF when `byte_len == 0`.

    Ok((new_turns, cursor))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn make_temp_file(name: &str, content: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let dir = std::env::temp_dir().join(format!("prompt_graph_ingest_test_{nanos}"));
        fs::create_dir_all(&dir).unwrap();
        let path = dir.join(name);
        fs::write(&path, content).unwrap();
        path
    }

    #[test]
    fn test_antigravity_multi_turn_and_lazy_load() {
        let jsonl = concat!(
            "{\"type\":\"USER_INPUT\",\"created_at\":\"2026-11-15T07:57:54Z\",\"content\":\"<USER_REQUEST>\\n第一轮问题：请分析系统黑屏\\n补充细节\\n</USER_REQUEST>\"}\n",
            "{\"type\":\"PLANNER_RESPONSE\",\"created_at\":\"2026-11-15T07:57:55Z\",\"tool_calls\":[{\"name\":\"run_command\"},{\"name\":\"read_file\"}]}\n",
            "{\"type\":\"PLANNER_RESPONSE\",\"created_at\":\"2026-11-15T07:58:00Z\",\"content\":\"已定位：GPU 驱动死锁\"}\n",
            "{\"type\":\"USER_INPUT\",\"timestamp\":\"2026-11-15T08:00:00Z\",\"content\":[{\"text\":\"第二轮问题：如何修复？\"}]}\n",
            "{\"type\":\"PLANNER_RESPONSE\",\"timestamp\":\"2026-11-15T08:00:05Z\",\"tool_calls\":[{\"name\":\"edit_file\"}],\"response\":\"重启并升级驱动\"}\n"
        );
        let path = make_temp_file("ag_multi.jsonl", jsonl);

        let (turns, end_offset) =
            parse_turns_incremental(&path, HarnessKind::Antigravity, 0, 0).unwrap();
        assert_eq!(turns.len(), 2);
        assert_eq!(end_offset, jsonl.len() as u64);

        assert_eq!(turns[0].turn_index, 0);
        assert_eq!(turns[0].first_line, "第一轮问题：请分析系统黑屏");
        assert_eq!(turns[0].timestamp_bj, "2026-11-15 15:57:54");
        assert_eq!(turns[0].byte_offset, 0);
        assert_eq!(turns[0].byte_offset + turns[0].byte_len, turns[1].byte_offset);

        assert_eq!(turns[1].turn_index, 1);
        assert_eq!(turns[1].first_line, "第二轮问题：如何修复？");
        assert_eq!(turns[1].timestamp_bj, "2026-11-15 16:00:00");
        assert_eq!(turns[1].byte_len, 0);

        let d0 = load_turn_detail(
            &path,
            HarnessKind::Antigravity,
            turns[0].byte_offset,
            turns[0].byte_len,
            0,
        )
        .unwrap();
        assert_eq!(d0.user_prompt, "第一轮问题：请分析系统黑屏\n补充细节");
        assert_eq!(d0.agent_response, "已定位：GPU 驱动死锁");
        assert_eq!(d0.tool_call_count, 2);
        assert_eq!(d0.timestamp_bj, "2026-11-15 15:57:54");

        // Also test byte_len == 0 mode (stops cleanly at next USER_INPUT)
        let d0_unbounded = load_turn_detail(
            &path,
            HarnessKind::Antigravity,
            turns[0].byte_offset,
            0,
            0,
        )
        .unwrap();
        assert_eq!(d0_unbounded.agent_response, "已定位：GPU 驱动死锁");
        assert_eq!(d0_unbounded.tool_call_count, 2);

        let d1 = load_turn_detail(
            &path,
            HarnessKind::Antigravity,
            turns[1].byte_offset,
            turns[1].byte_len,
            1,
        )
        .unwrap();
        assert_eq!(d1.user_prompt, "第二轮问题：如何修复？");
        assert_eq!(d1.agent_response, "重启并升级驱动");
        assert_eq!(d1.tool_call_count, 1);

        let _ = fs::remove_dir_all(path.parent().unwrap());
    }

    #[test]
    fn test_incremental_append_does_not_reread_history() {
        let initial = concat!(
            "{\"type\":\"USER_INPUT\",\"created_at\":\"2026-12-01T00:00:00Z\",\"content\":\"Turn A\"}\n",
            "{\"type\":\"PLANNER_RESPONSE\",\"created_at\":\"2026-12-01T00:00:02Z\",\"content\":\"Resp A\"}\n"
        );
        let path = make_temp_file("ag_inc.jsonl", initial);

        let (turns1, off1) =
            parse_turns_incremental(&path, HarnessKind::Antigravity, 0, 0).unwrap();
        assert_eq!(turns1.len(), 1);
        assert_eq!(turns1[0].turn_index, 0);
        assert_eq!(off1, initial.len() as u64);

        // No new data yet
        let (turns_empty, off_same) =
            parse_turns_incremental(&path, HarnessKind::Antigravity, off1, turns1.len()).unwrap();
        assert!(turns_empty.is_empty());
        assert_eq!(off_same, off1);

        // Append a second turn
        let appended = concat!(
            "{\"type\":\"USER_INPUT\",\"created_at\":\"2026-12-01T01:00:00Z\",\"content\":\"Turn B\"}\n",
            "{\"type\":\"PLANNER_RESPONSE\",\"created_at\":\"2026-12-01T01:00:05Z\",\"content\":\"Resp B\"}\n"
        );
        {
            let mut f = fs::OpenOptions::new().append(true).open(&path).unwrap();
            f.write_all(appended.as_bytes()).unwrap();
        }

        let (turns2, off2) =
            parse_turns_incremental(&path, HarnessKind::Antigravity, off1, turns1.len()).unwrap();
        assert_eq!(turns2.len(), 1);
        assert_eq!(turns2[0].turn_index, 1);
        assert_eq!(turns2[0].first_line, "Turn B");
        assert_eq!(turns2[0].byte_offset, off1);
        assert_eq!(off2, (initial.len() + appended.len()) as u64);

        let d1 = load_turn_detail(
            &path,
            HarnessKind::Antigravity,
            turns2[0].byte_offset,
            turns2[0].byte_len,
            1,
        )
        .unwrap();
        assert_eq!(d1.user_prompt, "Turn B");
        assert_eq!(d1.agent_response, "Resp B");

        let _ = fs::remove_dir_all(path.parent().unwrap());
    }

    #[test]
    fn test_hot_append_last_turn_lazy_load_sees_new_reply() {
        let initial_user_only = "{\"type\":\"USER_INPUT\",\"created_at\":\"2026-12-07T10:00:00Z\",\"content\":\"热更新测试：请给出修复方案\"}\n";
        let path = make_temp_file("ag_hot_reply.jsonl", initial_user_only);

        let (turns1, off1) =
            parse_turns_incremental(&path, HarnessKind::Antigravity, 0, 0).unwrap();
        assert_eq!(turns1.len(), 1);
        assert_eq!(turns1[0].turn_index, 0);
        assert_eq!(turns1[0].byte_offset, 0);
        assert_eq!(turns1[0].byte_len, 0);
        assert_eq!(off1, initial_user_only.len() as u64);

        let before = load_turn_detail(
            &path,
            HarnessKind::Antigravity,
            turns1[0].byte_offset,
            turns1[0].byte_len,
            0,
        )
        .unwrap();
        assert_eq!(before.user_prompt, "热更新测试：请给出修复方案");
        assert!(before.agent_response.is_empty());

        // Simulate agent appending PLANNER_RESPONSE after initial ingest
        let reply = concat!(
            "{\"type\":\"PLANNER_RESPONSE\",\"created_at\":\"2026-12-07T10:00:02Z\",\"tool_calls\":[{\"name\":\"read_file\"}]}\n",
            "{\"type\":\"PLANNER_RESPONSE\",\"created_at\":\"2026-12-07T10:00:05Z\",\"content\":\"已追加完整 Agent 回复内容\"}\n"
        );
        {
            let mut f = fs::OpenOptions::new().append(true).open(&path).unwrap();
            f.write_all(reply.as_bytes()).unwrap();
        }

        let (turns2, off2) =
            parse_turns_incremental(&path, HarnessKind::Antigravity, off1, turns1.len()).unwrap();
        assert!(turns2.is_empty());
        assert_eq!(off2, (initial_user_only.len() + reply.len()) as u64);

        // Using the originally ingested TurnSummary (byte_len == 0) must read the appended reply
        let after = load_turn_detail(
            &path,
            HarnessKind::Antigravity,
            turns1[0].byte_offset,
            turns1[0].byte_len,
            0,
        )
        .unwrap();
        assert_eq!(after.user_prompt, "热更新测试：请给出修复方案");
        assert_eq!(after.agent_response, "已追加完整 Agent 回复内容");
        assert_eq!(after.tool_call_count, 1);

        let _ = fs::remove_dir_all(path.parent().unwrap());
    }

    #[test]
    fn test_codex_parse_and_lazy_load() {
        let jsonl = concat!(
            "{\"type\":\"event_msg\",\"timestamp\":\"2026-11-04T07:44:06Z\",\"payload\":{\"type\":\"user_message\",\"message\":\"实现增量解析器\"}}\n",
            "{\"type\":\"response_item\",\"timestamp\":\"2026-11-04T07:44:07Z\",\"payload\":{\"type\":\"function_call\",\"name\":\"shell\"}}\n",
            "{\"type\":\"event_msg\",\"timestamp\":\"2026-11-04T07:44:10Z\",\"payload\":{\"type\":\"agent_message\",\"message\":\"已完成 Codex 增量解析\"}}\n",
            "{\"type\":\"response_item\",\"timestamp\":\"2026-11-04T07:45:00Z\",\"payload\":{\"type\":\"message\",\"role\":\"user\",\"content\":[{\"type\":\"input_text\",\"text\":\"补充单元测试\"}]}}\n",
            "{\"type\":\"response_item\",\"timestamp\":\"2026-11-04T07:45:10Z\",\"payload\":{\"type\":\"message\",\"role\":\"assistant\",\"content\":[{\"type\":\"output_text\",\"text\":\"测试全部通过\"}]}}\n"
        );
        let path = make_temp_file("codex.jsonl", jsonl);

        let (turns, _) = parse_turns_incremental(&path, HarnessKind::Codex, 0, 0).unwrap();
        assert_eq!(turns.len(), 2);
        assert_eq!(turns[0].first_line, "实现增量解析器");
        assert_eq!(turns[0].timestamp_bj, "2026-11-04 15:44:06");
        assert_eq!(turns[1].first_line, "补充单元测试");

        let d0 = load_turn_detail(
            &path,
            HarnessKind::Codex,
            turns[0].byte_offset,
            turns[0].byte_len,
            0,
        )
        .unwrap();
        assert_eq!(d0.user_prompt, "实现增量解析器");
        assert_eq!(d0.agent_response, "已完成 Codex 增量解析");
        assert_eq!(d0.tool_call_count, 1);

        let d1 = load_turn_detail(
            &path,
            HarnessKind::Codex,
            turns[1].byte_offset,
            turns[1].byte_len,
            1,
        )
        .unwrap();
        assert_eq!(d1.agent_response, "测试全部通过");

        let _ = fs::remove_dir_all(path.parent().unwrap());
    }

    #[test]
    fn test_claude_code_parse_skips_tool_results() {
        let jsonl = concat!(
            "{\"type\":\"user\",\"timestamp\":\"2026-11-14T22:59:06.246Z\",\"message\":{\"role\":\"user\",\"content\":\"研究仓库结构\"}}\n",
            "{\"type\":\"assistant\",\"timestamp\":\"2026-11-14T22:59:10Z\",\"message\":{\"role\":\"assistant\",\"content\":[{\"type\":\"tool_use\",\"name\":\"Bash\"},{\"type\":\"text\",\"text\":\"正在查看目录\"}]}}\n",
            "{\"type\":\"user\",\"timestamp\":\"2026-11-14T22:59:12Z\",\"message\":{\"role\":\"user\",\"content\":[{\"type\":\"tool_result\",\"content\":\"src/ Cargo.toml\"}]}}\n",
            "{\"type\":\"assistant\",\"timestamp\":\"2026-11-14T22:59:15Z\",\"message\":{\"role\":\"assistant\",\"content\":[{\"type\":\"text\",\"text\":\"仓库包含 Rust 模块\"}]}}\n"
        );
        let path = make_temp_file("claude.jsonl", jsonl);

        let (turns, _) = parse_turns_incremental(&path, HarnessKind::ClaudeCode, 0, 0).unwrap();
        // Pure tool_result user record must NOT create a new turn
        assert_eq!(turns.len(), 1);
        assert_eq!(turns[0].first_line, "研究仓库结构");
        assert_eq!(turns[0].timestamp_bj, "2026-11-15 06:59:06");

        let d0 = load_turn_detail(
            &path,
            HarnessKind::ClaudeCode,
            turns[0].byte_offset,
            turns[0].byte_len,
            0,
        )
        .unwrap();
        assert_eq!(d0.user_prompt, "研究仓库结构");
        assert_eq!(d0.agent_response, "仓库包含 Rust 模块");
        assert_eq!(d0.tool_call_count, 1);

        let _ = fs::remove_dir_all(path.parent().unwrap());
    }

    #[test]
    fn test_utf8_chinese_first_line_truncation() {
        let long_cn = "\n   \n这是一段非常长的中文提示词用于验证按字符边界安全截断而不是按字节截断导致panic的问题，这里继续补充更多汉字确保总长度远远超过七十二个字符限制！\n第二行内容";
        let truncated = extract_first_line(long_cn, 72);
        assert_eq!(truncated.chars().count(), 72);
        assert!(truncated.ends_with('…'));
        assert!(truncated.starts_with("这是一段非常长的中文提示词"));
    }

    #[test]
    fn test_empty_and_missing_file_resilience() {
        let empty_path = make_temp_file("empty.jsonl", "");
        let (turns, off) =
            parse_turns_incremental(&empty_path, HarnessKind::Antigravity, 0, 0).unwrap();
        assert!(turns.is_empty());
        assert_eq!(off, 0);

        let detail_err = load_turn_detail(&empty_path, HarnessKind::Antigravity, 0, 0, 0);
        assert!(detail_err.is_err());

        let missing_path = empty_path.parent().unwrap().join("does_not_exist.jsonl");
        assert!(parse_turns_incremental(&missing_path, HarnessKind::Antigravity, 0, 0).is_err());
        assert!(load_turn_detail(&missing_path, HarnessKind::Antigravity, 0, 0, 0).is_err());

        let _ = fs::remove_dir_all(empty_path.parent().unwrap());
    }

    #[test]
    fn test_discover_sessions_from_workspace_source_json() {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let ws = std::env::temp_dir().join(format!("prompt_graph_ws_test_{nanos}"));
        let sess_dir = ws.join(".agents").join(".tmp").join("session").join("test-sid-001");
        fs::create_dir_all(&sess_dir).unwrap();

        let log_file = ws.join("sample_transcript.jsonl");
        fs::write(&log_file, "{\"type\":\"USER_INPUT\",\"content\":\"hi\"}\n").unwrap();

        let source_json = serde_json::json!({
            "sid": "test-sid-001",
            "harness": "antigravity",
            "path": log_file.to_string_lossy(),
            "title": "自定义会话标题"
        });
        fs::write(
            sess_dir.join(".source.json"),
            serde_json::to_string_pretty(&source_json).unwrap(),
        )
        .unwrap();

        let sessions = discover_sessions(Some(&ws));
        let found = sessions.iter().find(|s| s.session_id == "test-sid-001");
        assert!(found.is_some());
        let found = found.unwrap();
        assert_eq!(found.harness, HarnessKind::Antigravity);
        assert_eq!(found.title, "自定义会话标题");
        assert_eq!(found.source_path, log_file);
        assert_eq!(found.map_dir, sess_dir.join("map"));

        let _ = fs::remove_dir_all(&ws);
    }

    #[test]
    fn test_discover_sessions_filters_graph_synced_and_sorts_by_time() {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let ws = std::env::temp_dir().join(format!("prompt_graph_filter_test_{nanos}"));
        let root = ws.join(".agents").join(".tmp").join("session");

        // 1. Subscribed session WITHOUT graph/proposals (should be excluded once graph sessions exist)
        let plain_dir = root.join("sess-plain");
        fs::create_dir_all(&plain_dir).unwrap();
        let plain_log = ws.join("plain.jsonl");
        fs::write(&plain_log, "{}\n").unwrap();
        fs::write(
            plain_dir.join(".source.json"),
            serde_json::json!({ "sid": "sess-plain", "harness": "codex", "path": plain_log }).to_string(),
        )
        .unwrap();

        // 2. Older graph-synced session
        let older_dir = root.join("sess-older");
        fs::create_dir_all(older_dir.join("map")).unwrap();
        let older_log = ws.join("older.jsonl");
        fs::write(&older_log, "{}\n").unwrap();
        fs::write(
            older_dir.join(".source.json"),
            serde_json::json!({ "sid": "sess-older", "harness": "antigravity", "path": older_log }).to_string(),
        )
        .unwrap();
        fs::write(older_dir.join("map").join("graph.json"), "{}").unwrap();

        std::thread::sleep(std::time::Duration::from_millis(20));

        // 3. Newer proposal-synced session
        let newer_dir = root.join("sess-newer");
        fs::create_dir_all(newer_dir.join("map")).unwrap();
        let newer_log = ws.join("newer.jsonl");
        fs::write(&newer_log, "{}\n").unwrap();
        fs::write(
            newer_dir.join(".source.json"),
            serde_json::json!({ "sid": "sess-newer", "harness": "antigravity", "path": newer_log }).to_string(),
        )
        .unwrap();
        fs::write(newer_dir.join("map").join("agent-proposals.json"), "{\"proposals\":[]}").unwrap();

        // 4. Orphan subagent directory WITHOUT .source.json (must be ignored)
        let orphan_dir = root.join("sess-orphan");
        fs::create_dir_all(orphan_dir.join("map")).unwrap();
        fs::write(orphan_dir.join("map").join("graph.json"), "{}").unwrap();

        let sessions = discover_sessions(Some(&ws));
        let ids: Vec<&str> = sessions.iter().map(|s| s.session_id.as_str()).collect();
        assert_eq!(ids, vec!["sess-newer", "sess-older"]);
        assert!(sessions[0].title.contains(" · sess-new"));

        let _ = fs::remove_dir_all(&ws);
    }

    #[test]
    fn test_model_serde_roundtrip() {
        use crate::model::{AgentProposal, ProposalOp, ProposalQueue};

        let q = ProposalQueue {
            proposals: vec![AgentProposal {
                id: "p1".into(),
                summary: "归组两个节点".into(),
                created_at: "2026-12-07 18:00:00".into(),
                op: ProposalOp::CreateTopicAndGroup {
                    parent_id: "root".into(),
                    title: "主题 A".into(),
                    node_ids: vec!["n1".into(), "n2".into()],
                },
            }],
        };
        let json = serde_json::to_string(&q).unwrap();
        assert!(json.contains("\"op\":\"create_topic_and_group\""));
        let decoded: ProposalQueue = serde_json::from_str(&json).unwrap();
        assert_eq!(decoded.proposals.len(), 1);
        assert_eq!(HarnessKind::ClaudeCode.label(), "Claude Code");
    }

    #[test]
    fn test_antigravity_extract_work_steps_and_diff_stats() {
        use crate::model::WorkStepKind;

        let val = serde_json::json!({
            "type": "PLANNER_RESPONSE",
            "tool_calls": [
                {
                    "name": "update_focus",
                    "args": { "focus": "Inspecting code" }
                },
                {
                    "name": "read_file",
                    "args": {
                        "Path": "/repo/src/model/mod.rs",
                        "StartLine": 35,
                        "EndLine": 175
                    }
                },
                {
                    "name": "edit_file",
                    "args": {
                        "Path": "/repo/src/ui/detail.rs",
                        "Target": "line1\nold_a\nold_b\nline4",
                        "Replacement": "line1\nnew_a\nnew_b\nnew_c\nline4"
                    }
                },
                {
                    "name": "write_file",
                    "args": {
                        "Path": "/repo/src/ui/worked.rs"
                    }
                },
                {
                    "name": "run_command",
                    "args": {
                        "toolSummary": "Run cargo test",
                        "CommandLine": "cargo test --all-targets"
                    }
                },
                {
                    "name": "invoke_subagent",
                    "args": {
                        "Role": "Codebase Researcher"
                    }
                },
                {
                    "name": "update_steps",
                    "args": {}
                }
            ]
        });

        let steps = antigravity::extract_work_steps(&val);
        assert_eq!(steps.len(), 5);

        assert_eq!(steps[0].kind, WorkStepKind::Read);
        assert_eq!(steps[0].verb, "Analyzed");
        assert_eq!(steps[0].target, "mod.rs");
        assert_eq!(steps[0].line_hint.as_deref(), Some("#L35-175"));
        assert_eq!(
            steps[0].link_url.as_deref(),
            Some("file:///repo/src/model/mod.rs#L35-L175")
        );

        assert_eq!(steps[1].kind, WorkStepKind::Edit);
        assert_eq!(steps[1].verb, "Edited");
        assert_eq!(steps[1].target, "detail.rs");
        assert_eq!(steps[1].diff_stats, Some((3, 2)));
        assert_eq!(
            steps[1].link_url.as_deref(),
            Some("file:///repo/src/ui/detail.rs")
        );

        assert_eq!(steps[2].kind, WorkStepKind::Write);
        assert_eq!(steps[2].verb, "Wrote");
        assert_eq!(steps[2].target, "worked.rs");
        assert_eq!(
            steps[2].link_url.as_deref(),
            Some("file:///repo/src/ui/worked.rs")
        );

        assert_eq!(steps[3].kind, WorkStepKind::Command);
        assert_eq!(steps[3].verb, "Ran");
        assert_eq!(steps[3].target, "Run cargo test");
        assert_eq!(steps[3].detail.as_deref(), Some("cargo test --all-targets"));

        assert_eq!(steps[4].kind, WorkStepKind::Subagent);
        assert_eq!(steps[4].verb, "Delegated");
        assert_eq!(steps[4].target, "Codebase Researcher");
    }

    #[test]
    fn test_lazy_loader_duration_and_work_steps() {
        let jsonl = concat!(
            "{\"type\":\"USER_INPUT\",\"created_at\":\"2026-12-08T10:00:00Z\",\"content\":\"优化抽屉\"}\n",
            "{\"type\":\"PLANNER_RESPONSE\",\"created_at\":\"2026-12-08T10:00:45Z\",\"tool_calls\":[{\"name\":\"read_file\",\"args\":{\"Path\":\"/a/b.rs\",\"StartLine\":1,\"EndLine\":20}},{\"name\":\"run_command\",\"args\":{\"CommandLine\":\"cargo clippy\"}}]}\n",
            "{\"type\":\"PLANNER_RESPONSE\",\"created_at\":\"2026-12-08T10:01:18Z\",\"content\":\"已完成优化\"}\n"
        );
        let path = make_temp_file("ag_worked.jsonl", jsonl);

        let detail = load_turn_detail(&path, HarnessKind::Antigravity, 0, 0, 0).unwrap();
        assert_eq!(detail.duration_secs, Some(78));
        assert_eq!(detail.tool_call_count, 2);
        assert_eq!(detail.work_steps.len(), 2);
        assert_eq!(detail.work_steps[0].target, "b.rs");
        assert_eq!(detail.work_steps[1].target, "cargo clippy");
        assert_eq!(detail.work_steps[1].detail.as_deref(), Some("cargo clippy"));

        let _ = fs::remove_dir_all(path.parent().unwrap());
    }

    #[test]
    fn test_parse_system_message_step() {
        use crate::model::WorkStepKind;

        let subagent_msg = serde_json::json!({
            "type": "SYSTEM_MESSAGE",
            "created_at": "2026-12-08T13:30:59Z",
            "content": "<SYSTEM_MESSAGE>\n[Message] timestamp=2026-12-08T13:30:59Z sender=408b68f1-3f05-4700-84c5-5f8db2e2b997 priority=MESSAGE_PRIORITY_HIGH content=## 交付报告\n- 全部门禁已通过\n</SYSTEM_MESSAGE>"
        });
        let step = antigravity::parse_system_message_step(&subagent_msg).expect("should parse");
        assert_eq!(step.kind, WorkStepKind::SubagentMessage);
        assert_eq!(step.verb, "Message from");
        assert_eq!(step.target, "408b68f1");
        assert_eq!(step.detail.as_deref(), Some("## 交付报告\n- 全部门禁已通过"));

        let system_notice = serde_json::json!({
            "type": "SYSTEM_MESSAGE",
            "created_at": "2026-12-08T13:31:00Z",
            "content": "<SYSTEM_MESSAGE>\n[Message] timestamp=2026-12-08T13:31:00Z sender=system priority=MESSAGE_PRIORITY_LOW content=Subagent went idle\n</SYSTEM_MESSAGE>"
        });
        assert!(antigravity::parse_system_message_step(&system_notice).is_none());
    }

    #[test]
    fn test_lazy_loader_segments_with_subagent_message() {
        use crate::model::WorkStepKind;

        let jsonl = concat!(
            "{\"type\":\"USER_INPUT\",\"created_at\":\"2026-12-08T10:00:00Z\",\"content\":\"请复刻分段时间轴\"}\n",
            "{\"type\":\"PLANNER_RESPONSE\",\"created_at\":\"2026-12-08T10:00:12Z\",\"tool_calls\":[{\"name\":\"invoke_subagent\",\"args\":{\"Role\":\"AGY-Style Collapsible Worked Timeline Builder\"}}],\"response\":\"已委派子代理执行，等待回报。\"}\n",
            "{\"type\":\"SYSTEM_MESSAGE\",\"created_at\":\"2026-12-08T10:05:00Z\",\"content\":\"<SYSTEM_MESSAGE>\\n[Message] timestamp=2026-12-08T10:05:00Z sender=9f8e7d6c-1111-2222-3333-444455556666 priority=MESSAGE_PRIORITY_HIGH content=### 子代理完成\\n全部通过\\n</SYSTEM_MESSAGE>\"}\n",
            "{\"type\":\"PLANNER_RESPONSE\",\"created_at\":\"2026-12-08T10:05:18Z\",\"response\":\"全部 4 道门禁已绿，交付完成！\"}\n"
        );
        let path = make_temp_file("ag_segments.jsonl", jsonl);

        let detail = load_turn_detail(&path, HarnessKind::Antigravity, 0, 0, 0).unwrap();
        assert_eq!(detail.segments.len(), 2);

        let seg0 = &detail.segments[0];
        assert_eq!(seg0.duration_secs, Some(12));
        assert_eq!(seg0.work_steps.len(), 1);
        assert_eq!(seg0.work_steps[0].kind, WorkStepKind::Subagent);
        assert_eq!(seg0.response, "已委派子代理执行，等待回报。");

        let seg1 = &detail.segments[1];
        assert_eq!(seg1.duration_secs, Some(18));
        assert_eq!(seg1.work_steps.len(), 1);
        assert_eq!(seg1.work_steps[0].kind, WorkStepKind::SubagentMessage);
        assert_eq!(seg1.work_steps[0].verb, "Message from");
        assert_eq!(
            seg1.work_steps[0].target,
            "AGY-Style Collapsible Worked Timeline Builder"
        );
        assert_eq!(
            seg1.work_steps[0].detail.as_deref(),
            Some("### 子代理完成\n全部通过")
        );
        assert_eq!(seg1.response, "全部 4 道门禁已绿，交付完成！");

        let _ = fs::remove_dir_all(path.parent().unwrap());
    }
}
