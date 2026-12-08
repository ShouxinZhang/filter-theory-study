use std::fs::File;
use std::io::{BufRead, BufReader, Seek, SeekFrom};
use std::path::Path;

use serde_json::Value;

use crate::model::{HarnessKind, TurnDetail};

use super::{
    count_tool_calls_for_harness, extract_timestamp_for_harness, format_timestamp_bj,
    parse_agent_response_for_harness, parse_user_prompt_for_harness,
};

#[derive(Default)]
struct TurnScanState {
    user_prompt: String,
    timestamp_bj: String,
    agent_response: String,
    tool_call_count: usize,
    seen_first_user: bool,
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
        return true;
    }

    state.tool_call_count += count_tool_calls_for_harness(harness, &val);
    if let Some(resp) = parse_agent_response_for_harness(harness, &val) {
        if !resp.trim().is_empty() {
            state.agent_response = resp;
        }
    }
    true
}

/// Lazily loads a single turn's full user prompt, final non-empty agent response,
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

    Ok(TurnDetail {
        turn_index,
        user_prompt: state.user_prompt,
        agent_response: state.agent_response,
        tool_call_count: state.tool_call_count,
        timestamp_bj: state.timestamp_bj,
    })
}
