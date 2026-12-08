use std::collections::HashMap;
use std::fs::File;
use std::io::{BufRead, BufReader, Seek, SeekFrom};
use std::path::Path;

use serde_json::Value;

use crate::model::{HarnessKind, ReplySegment, TurnDetail, WorkStep, WorkStepKind};

use super::{
    count_tool_calls_for_harness, extract_timestamp_for_harness, extract_work_steps_for_harness,
    format_timestamp_bj, parse_agent_response_for_harness, parse_timestamp_unix_secs,
    parse_user_prompt_for_harness,
};

#[derive(Default)]
struct TurnScanState {
    user_prompt: String,
    timestamp_bj: String,
    agent_response: String,
    tool_call_count: usize,
    work_steps: Vec<WorkStep>,
    segments: Vec<ReplySegment>,
    cur_steps: Vec<WorkStep>,
    cur_start_ts: Option<i64>,
    cur_end_ts: Option<i64>,
    first_ts_secs: Option<i64>,
    last_ts_secs: Option<i64>,
    subagent_roles: Vec<String>,
    sender_role_map: HashMap<String, String>,
    next_role_idx: usize,
    seen_first_user: bool,
}

fn compute_duration(start: Option<i64>, end: Option<i64>) -> Option<u64> {
    match (start, end) {
        (Some(s), Some(e)) if e >= s => Some((e - s) as u64),
        _ => None,
    }
}

impl TurnScanState {
    fn record_turn_ts(&mut self, secs: Option<i64>) {
        let Some(s) = secs else { return };
        if self.first_ts_secs.is_none() {
            self.first_ts_secs = Some(s);
        }
        self.last_ts_secs = Some(s);
    }

    fn record_seg_ts(&mut self, secs: Option<i64>) {
        let Some(s) = secs else { return };
        if self.cur_start_ts.is_none() {
            self.cur_start_ts = Some(s);
        }
        self.cur_end_ts = Some(s);
    }

    fn resolve_work_step(&mut self, mut step: WorkStep) -> WorkStep {
        if step.kind == WorkStepKind::Subagent {
            self.subagent_roles.push(step.target.clone());
            return step;
        }
        if step.kind == WorkStepKind::SubagentMessage {
            if let Some(role) = self.sender_role_map.get(&step.target) {
                step.target = role.clone();
            } else if let Some(role) = self.subagent_roles.get(self.next_role_idx).cloned() {
                self.next_role_idx += 1;
                self.sender_role_map.insert(step.target.clone(), role.clone());
                step.target = role;
            }
        }
        step
    }

    fn push_response_segment(&mut self, response: String) {
        let duration_secs = compute_duration(self.cur_start_ts, self.cur_end_ts);
        self.segments.push(ReplySegment {
            work_steps: std::mem::take(&mut self.cur_steps),
            duration_secs,
            response: response.clone(),
        });
        self.agent_response = response;
        self.cur_start_ts = None;
        self.cur_end_ts = None;
    }

    fn flush_trailing_steps(&mut self) {
        if self.cur_steps.is_empty() {
            return;
        }
        let duration_secs = compute_duration(self.cur_start_ts, self.cur_end_ts);
        self.segments.push(ReplySegment {
            work_steps: std::mem::take(&mut self.cur_steps),
            duration_secs,
            response: String::new(),
        });
    }
}

fn open_reader_at_offset(path: &Path, byte_offset: u64) -> Result<BufReader<File>, String> {
    let mut file = File::open(path)
        .map_err(|e| format!("failed to open transcript {}: {e}", path.display()))?;
    let file_len = file
        .metadata()
        .map_err(|e| format!("failed to stat transcript {}: {e}", path.display()))?
        .len();

    if byte_offset >= file_len {
        return Err(format!(
            "byte_offset {byte_offset} out of range (file size {file_len}) for {}",
            path.display()
        ));
    }

    file.seek(SeekFrom::Start(byte_offset))
        .map_err(|e| format!("failed to seek to {byte_offset} in {}: {e}", path.display()))?;

    Ok(BufReader::new(file))
}

/// Processes a single JSONL line; returns `false` once the next user turn starts.
fn process_turn_line(harness: HarnessKind, trimmed: &str, state: &mut TurnScanState) -> bool {
    let Ok(val) = serde_json::from_str::<Value>(trimmed) else {
        return true;
    };

    if let Some(prompt) = parse_user_prompt_for_harness(harness, &val) {
        if state.seen_first_user {
            return false;
        }
        state.seen_first_user = true;
        state.user_prompt = prompt;
        let ts = extract_timestamp_for_harness(harness, &val);
        state.timestamp_bj = format_timestamp_bj(ts.as_deref());
        let secs = parse_timestamp_unix_secs(ts.as_deref());
        state.record_turn_ts(secs);
        state.record_seg_ts(secs);
        return true;
    }

    let ts = extract_timestamp_for_harness(harness, &val);
    let secs = parse_timestamp_unix_secs(ts.as_deref());
    state.record_turn_ts(secs);

    let tool_calls = count_tool_calls_for_harness(harness, &val);
    state.tool_call_count += tool_calls;

    let steps: Vec<WorkStep> = extract_work_steps_for_harness(harness, &val)
        .into_iter()
        .map(|s| state.resolve_work_step(s))
        .collect();
    let resp = parse_agent_response_for_harness(harness, &val)
        .map(|r| r.trim().to_string())
        .filter(|r| !r.is_empty());

    if tool_calls > 0 || !steps.is_empty() || resp.is_some() {
        state.record_seg_ts(secs);
    }

    for step in steps {
        state.work_steps.push(step.clone());
        state.cur_steps.push(step);
    }

    if let Some(response) = resp {
        state.push_response_segment(response);
    }
    true
}

/// Lazily loads a single turn's full user prompt, segmented agent replies,
/// and tool call count by seeking directly to `byte_offset` without loading the full log.
pub fn load_turn_detail(
    path: &Path,
    harness: HarnessKind,
    byte_offset: u64,
    byte_len: u64,
    turn_index: usize,
) -> Result<TurnDetail, String> {
    let mut reader = open_reader_at_offset(path, byte_offset)?;
    let mut buf = Vec::with_capacity(4096);
    let mut bytes_read: u64 = 0;
    let mut state = TurnScanState::default();

    loop {
        if byte_len > 0 && bytes_read >= byte_len {
            break;
        }

        buf.clear();
        let n = reader
            .read_until(b'\n', &mut buf)
            .map_err(|e| format!("failed to read line in {}: {e}", path.display()))?;
        if n == 0 {
            break;
        }
        bytes_read += n as u64;

        let line = String::from_utf8_lossy(&buf);
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        if !process_turn_line(harness, trimmed, &mut state) {
            break;
        }
    }

    state.flush_trailing_steps();
    let duration_secs = compute_duration(state.first_ts_secs, state.last_ts_secs);

    Ok(TurnDetail {
        turn_index,
        user_prompt: state.user_prompt,
        agent_response: state.agent_response,
        tool_call_count: state.tool_call_count,
        timestamp_bj: state.timestamp_bj,
        work_steps: state.work_steps,
        duration_secs,
        segments: state.segments,
    })
}
