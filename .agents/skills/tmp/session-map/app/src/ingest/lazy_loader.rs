use std::collections::HashMap;
use std::fs::File;
use std::io::{BufRead, BufReader, Seek, SeekFrom};
use std::path::Path;

use serde_json::Value;

use crate::model::{HarnessKind, ReplySegment, TimingSource, TurnDetail, WorkStep, WorkStepKind};

use super::agy_db::{self, StepTimings};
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
    turn_db_secs: Option<u64>,
    cur_idxs: Vec<u64>,
    cur_generic_end: Option<i64>,
    turn_generic_end: Option<i64>,
    seg_idxs: Vec<Vec<u64>>,
    idx_range: Option<(u64, u64)>,
}

fn compute_duration(start: Option<i64>, end: Option<i64>) -> Option<u64> {
    match (start, end) {
        (Some(s), Some(e)) if e >= s => Some((e - s) as u64),
        _ => None,
    }
}

/// 从 GENERIC 工具返回记录 `content` 头部的 `Completed At: <RFC3339>` 行解析完成时刻（Unix 秒）。
///
/// 头部可能重复出现多组 `Created At` / `Completed At`，取其中最大的完成时刻。
pub fn parse_generic_completed_at(content: &str) -> Option<i64> {
    content
        .lines()
        .take_while(|l| l.starts_with("Created At:") || l.starts_with("Completed At:"))
        .filter_map(|l| l.strip_prefix("Completed At:"))
        .filter_map(|v| parse_timestamp_unix_secs(Some(v)))
        .max()
}

fn max_opt(a: Option<i64>, b: Option<i64>) -> Option<i64> {
    a.max(b).or(a).or(b)
}

/// 段内全部 step 均有 db 计时时，返回 (max end − min start) 四舍五入秒数。
fn db_span_secs(idxs: &[u64], map: &StepTimings) -> Option<u64> {
    let mut span: Option<(i64, i64)> = None;
    for idx in idxs {
        let &(s, e) = map.get(idx)?;
        span = Some(span.map_or((s, e), |(lo, hi)| (lo.min(s), hi.max(e))));
    }
    let (lo, hi) = span?;
    u64::try_from(hi - lo).ok().map(|ms| (ms + 500) / 1000)
}

impl TurnScanState {
    /// 记录一条属于本段的 transcript 记录（step_index 与 GENERIC 完成时刻）。
    fn track_record(&mut self, val: &Value, active: bool) {
        let is_generic = val.get("type").and_then(Value::as_str) == Some("GENERIC");
        if is_generic {
            let done = val
                .get("content")
                .and_then(Value::as_str)
                .and_then(parse_generic_completed_at);
            self.cur_generic_end = max_opt(self.cur_generic_end, done);
            self.turn_generic_end = max_opt(self.turn_generic_end, done);
        }
        let Some(idx) = val.get("step_index").and_then(Value::as_u64) else { return };
        if active || is_generic {
            self.cur_idxs.push(idx);
        }
        self.idx_range = Some(self.idx_range.map_or((idx, idx), |(lo, hi)| (lo.min(idx), hi.max(idx))));
    }

    /// 公开日志降级计时：段首记录起点 → max(段尾记录, 段内 GENERIC 完成时刻)。
    fn take_segment_public_duration(&mut self) -> Option<u64> {
        let end = max_opt(self.cur_end_ts, self.cur_generic_end);
        let duration = compute_duration(self.cur_start_ts, end);
        self.seg_idxs.push(std::mem::take(&mut self.cur_idxs));
        self.cur_start_ts = None;
        self.cur_end_ts = None;
        self.cur_generic_end = None;
        duration
    }

    /// 以 db 毫秒计时覆盖各段与整轮时长；任一段可用即视为 db 来源。
    fn apply_db_timings(&mut self, map: &StepTimings) -> TimingSource {
        let mut used = false;
        for (seg, idxs) in self.segments.iter_mut().zip(&self.seg_idxs) {
            if let Some(secs) = db_span_secs(idxs, map) {
                seg.duration_secs = Some(secs);
                used = true;
            }
        }
        if !used {
            return TimingSource::PublicLog;
        }
        let all: Vec<u64> = map.keys().copied().collect();
        if let Some(secs) = db_span_secs(&all, map) {
            self.turn_db_secs = Some(secs);
        }
        TimingSource::AgyDb
    }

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
        let duration_secs = self.take_segment_public_duration();
        self.segments.push(ReplySegment {
            work_steps: std::mem::take(&mut self.cur_steps),
            duration_secs,
            response: response.clone(),
        });
        self.agent_response = response;
    }

    fn flush_trailing_steps(&mut self) {
        if self.cur_steps.is_empty() {
            return;
        }
        let duration_secs = self.take_segment_public_duration();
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
        state.track_record(&val, true);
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

    let active = tool_calls > 0 || !steps.is_empty() || resp.is_some();
    if active {
        state.record_seg_ts(secs);
    }
    state.track_record(&val, active);

    for step in steps {
        state.work_steps.push(step.clone());
        state.cur_steps.push(step);
    }

    if let Some(response) = resp {
        state.push_response_segment(response);
    }
    true
}

/// AGY 计时提供者：给定 (会话 ID, idx 闭区间) 返回步骤计时；失败返回 `None`。
pub trait TimingProvider {
    fn step_timings(&mut self, session_id: &str, idx_range: (u64, u64)) -> Option<StepTimings>;
}

/// 无缓存提供者：每次新开只读连接查询（原始行为）。
pub struct DirectDb;

impl TimingProvider for DirectDb {
    fn step_timings(&mut self, session_id: &str, idx_range: (u64, u64)) -> Option<StepTimings> {
        agy_db::load_step_timings(session_id, idx_range)
    }
}

/// 不读 db 的提供者：恒用公开日志计时（基准中用于单测 transcript 解析耗时）。
pub struct NoDb;

impl TimingProvider for NoDb {
    fn step_timings(&mut self, _: &str, _: (u64, u64)) -> Option<StepTimings> {
        None
    }
}

/// 默认读取 AGY 本地会话库毫秒计时；任何失败静默保留公开日志计时。
fn load_db_timings(
    path: &Path,
    harness: HarnessKind,
    state: &mut TurnScanState,
    provider: &mut dyn TimingProvider,
) -> TimingSource {
    if harness != HarnessKind::Antigravity {
        return TimingSource::PublicLog;
    }
    let map = state.idx_range.and_then(|range| {
        let sid = agy_db::session_id_from_transcript_path(path)?;
        provider.step_timings(&sid, range)
    });
    match map {
        Some(map) => state.apply_db_timings(&map),
        None => TimingSource::PublicLog,
    }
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
    load_turn_detail_with(path, harness, (byte_offset, byte_len), turn_index, &mut DirectDb)
}

/// 同 [`load_turn_detail`]，但 db 计时经由 `provider`（可为增量缓存）获取。
pub fn load_turn_detail_with(
    path: &Path,
    harness: HarnessKind,
    (byte_offset, byte_len): (u64, u64),
    turn_index: usize,
    provider: &mut dyn TimingProvider,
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
    let timing_source = load_db_timings(path, harness, &mut state, provider);
    let public_end = max_opt(state.last_ts_secs, state.turn_generic_end);
    let duration_secs = state
        .turn_db_secs
        .or_else(|| compute_duration(state.first_ts_secs, public_end));

    Ok(TurnDetail {
        turn_index,
        user_prompt: state.user_prompt,
        agent_response: state.agent_response,
        tool_call_count: state.tool_call_count,
        timestamp_bj: state.timestamp_bj,
        work_steps: state.work_steps,
        duration_secs,
        segments: state.segments,
        timing_source,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn scan(lines: &[&str]) -> TurnScanState {
        let mut state = TurnScanState::default();
        for l in lines {
            if !process_turn_line(HarnessKind::Antigravity, l, &mut state) {
                break;
            }
        }
        state.flush_trailing_steps();
        state
    }

    const LINES: [&str; 5] = [
        r#"{"step_index":10,"type":"USER_INPUT","created_at":"2026-12-08T10:00:00Z","content":"<USER_REQUEST>\n跑测试\n</USER_REQUEST>"}"#,
        r#"{"step_index":11,"type":"PLANNER_RESPONSE","created_at":"2026-12-08T10:00:05Z","tool_calls":[{"name":"run_command","args":{"CommandLine":"cargo test"}}]}"#,
        r#"{"step_index":12,"type":"GENERIC","created_at":"2026-12-08T10:00:06Z","content":"Created At: 2026-12-08T18:00:06+08:00\nCompleted At: 2026-12-08T18:00:50+08:00\nok"}"#,
        r#"{"step_index":13,"type":"PLANNER_RESPONSE","created_at":"2026-12-08T10:00:20Z","content":"测试全绿"}"#,
        r#"{"step_index":14,"type":"USER_INPUT","created_at":"2026-12-08T10:05:00Z","content":"<USER_REQUEST>\n下一轮\n</USER_REQUEST>"}"#,
    ];

    #[test]
    fn parses_generic_completed_at_header() {
        let c = "Created At: 2026-12-08T21:44:01+08:00\nCompleted At: 2026-12-08T21:44:03+08:00\n\
                 Created At: 2026-12-08T21:44:01+08:00\nCompleted At: 2026-12-08T21:44:09+08:00\nCompleted At: 2026-12-08T23:00:00+08:00 body";
        let expect = chrono::DateTime::parse_from_rfc3339("2026-12-08T21:44:09+08:00").unwrap().timestamp();
        assert_eq!(parse_generic_completed_at(c), Some(expect));
        assert_eq!(parse_generic_completed_at("Completed At: garbage"), None);
        assert_eq!(parse_generic_completed_at("body\nCompleted At: 2026-12-08T21:44:09+08:00"), None);
    }

    #[test]
    fn public_fallback_uses_generic_completed_at() {
        let state = scan(&LINES);
        assert_eq!(state.segments.len(), 1);
        assert_eq!(state.segments[0].duration_secs, Some(50));
        assert_eq!(state.seg_idxs, vec![vec![10, 11, 12, 13]]);
        assert_eq!(state.idx_range, Some((10, 13)));
    }

    #[test]
    fn db_timings_override_and_partial_fallback() {
        let mut state = scan(&LINES);
        let base = 1_796_724_000_000_i64;
        let mut map: StepTimings = [(10, (base, base)), (11, (base + 4_200, base + 5_000))].into();
        map.insert(12, (base + 5_100, base + 41_600));
        // 段内 idx 13 缺失 → 该段保留公开计时
        assert_eq!(state.apply_db_timings(&map), TimingSource::PublicLog);
        assert_eq!(state.segments[0].duration_secs, Some(50));
        map.insert(13, (base + 42_000, base + 47_499));
        assert_eq!(state.apply_db_timings(&map), TimingSource::AgyDb);
        assert_eq!(state.segments[0].duration_secs, Some(47));
        assert_eq!(state.turn_db_secs, Some(47));
    }

    #[test]
    fn non_brain_path_falls_back_to_public_log() {
        let dir = std::env::temp_dir().join(format!("pg_lazy_fb_{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("t.jsonl");
        std::fs::write(&path, LINES.join("\n")).unwrap();
        let d = load_turn_detail(&path, HarnessKind::Antigravity, 0, 0, 0).unwrap();
        assert_eq!(d.timing_source, TimingSource::PublicLog);
        assert_eq!(d.segments[0].duration_secs, Some(50));
        assert_eq!(d.duration_secs, Some(50));
        let _ = std::fs::remove_dir_all(&dir);
    }
}
