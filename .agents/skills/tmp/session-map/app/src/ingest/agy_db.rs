//! Antigravity 本地会话库（`~/.gemini/antigravity/conversations/<cid>.db`）只读计时读取。
//!
//! 仅以 `SQLITE_OPEN_READ_ONLY` 打开，绝不写入、不触发 checkpoint、不复制原文件；
//! 任何异常（文件缺失、表/字段缺失、protobuf 解码失败、时间值异常）一律返回 `None`，
//! 由调用方静默降级到公开日志计时。

use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::time::Duration;

use rusqlite::{Connection, OpenFlags};

/// 本轮每个 step_index 的 (start_ms, end_ms) 映射。
pub type StepTimings = HashMap<u64, (i64, i64)>;

/// 合理时间下界：2020-01-01T00:00:00Z（毫秒）。
const MIN_VALID_MS: i64 = 1_577_836_800_000;
/// 合理时间上界：2100-01-01T00:00:00Z（毫秒）。
const MAX_VALID_MS: i64 = 4_102_444_800_000;
/// 读取会话库时的忙等待上限。
const BUSY_TIMEOUT: Duration = Duration::from_millis(200);
/// metadata 中「创建时间」Timestamp 的字段号。
const FIELD_CREATED: u64 = 1;
/// metadata 中「完成时间」Timestamp 的字段号。
const FIELD_COMPLETED: u64 = 8;

/// 读取一个 protobuf varint，返回 (值, 新游标)；越界或超长返回 `None`。
fn read_varint(buf: &[u8], mut pos: usize) -> Option<(u64, usize)> {
    let mut value: u64 = 0;
    for shift in (0..64).step_by(7) {
        let byte = *buf.get(pos)?;
        pos += 1;
        value |= u64::from(byte & 0x7f) << shift;
        if byte < 0x80 {
            return Some((value, pos));
        }
    }
    None
}

/// protobuf 单个字段的取值视图（仅保留需要的 varint 与 length-delimited 两类）。
enum WireValue<'a> {
    Varint(u64),
    Bytes(&'a [u8]),
    Fixed,
}

/// 读取一个字段 (field_number, value, 新游标)；格式异常返回 `None`。
fn read_field(buf: &[u8], pos: usize) -> Option<(u64, WireValue<'_>, usize)> {
    let (key, pos) = read_varint(buf, pos)?;
    let field = key >> 3;
    if field == 0 {
        return None;
    }
    match key & 0x7 {
        0 => {
            let (v, pos) = read_varint(buf, pos)?;
            Some((field, WireValue::Varint(v), pos))
        }
        1 => {
            let end = pos.checked_add(8).filter(|&e| e <= buf.len())?;
            Some((field, WireValue::Fixed, end))
        }
        2 => {
            let (len, pos) = read_varint(buf, pos)?;
            let len = usize::try_from(len).ok()?;
            let end = pos.checked_add(len).filter(|&e| e <= buf.len())?;
            Some((field, WireValue::Bytes(&buf[pos..end]), end))
        }
        5 => {
            let end = pos.checked_add(4).filter(|&e| e <= buf.len())?;
            Some((field, WireValue::Fixed, end))
        }
        _ => None,
    }
}

/// 将 `google.protobuf.Timestamp{1: seconds, 2: nanos}` 解码为 Unix 毫秒。
fn decode_timestamp_ms(buf: &[u8]) -> Option<i64> {
    let (mut secs, mut nanos, mut pos) = (None, 0u64, 0usize);
    while pos < buf.len() {
        let (field, value, next) = read_field(buf, pos)?;
        pos = next;
        match (field, value) {
            (1, WireValue::Varint(v)) => secs = Some(v),
            (2, WireValue::Varint(v)) => nanos = v,
            _ => return None,
        }
    }
    let secs = i64::try_from(secs?).ok()?;
    if nanos >= 1_000_000_000 {
        return None;
    }
    let ms = secs.checked_mul(1000)?.checked_add((nanos / 1_000_000) as i64)?;
    (MIN_VALID_MS..=MAX_VALID_MS).contains(&ms).then_some(ms)
}

/// 从 `steps.metadata` 中解析 (start_ms, end_ms, 是否含完成时间)：字段 1 为创建、字段 8 为完成。
///
/// 缺少完成时间时视为瞬时步骤（end = start，第三项为 `false`）；end < start 或解码异常返回 `None`。
pub fn decode_metadata_timing_ex(buf: &[u8]) -> Option<(i64, i64, bool)> {
    let (mut start, mut end, mut pos) = (None, None, 0usize);
    while pos < buf.len() {
        let (field, value, next) = read_field(buf, pos)?;
        pos = next;
        if let WireValue::Bytes(inner) = value {
            if field == FIELD_CREATED {
                start = Some(decode_timestamp_ms(inner)?);
            } else if field == FIELD_COMPLETED {
                end = Some(decode_timestamp_ms(inner)?);
            }
        }
    }
    let start = start?;
    let completed = end.is_some();
    let end = end.unwrap_or(start);
    (end >= start).then_some((start, end, completed))
}

/// 从 `steps.metadata` 中解析 (start_ms, end_ms)；语义同 [`decode_metadata_timing_ex`]。
pub fn decode_metadata_timing(buf: &[u8]) -> Option<(i64, i64)> {
    decode_metadata_timing_ex(buf).map(|(s, e, _)| (s, e))
}

/// 定位 Antigravity 会话库路径：`$HOME/.gemini/antigravity/conversations/<cid>.db`。
pub fn conversation_db_path(session_id: &str) -> Option<PathBuf> {
    let valid_id = !session_id.is_empty()
        && session_id.chars().all(|c| c.is_ascii_hexdigit() || c == '-');
    if !valid_id {
        return None;
    }
    let home = std::env::var_os("HOME")?;
    Some(
        Path::new(&home)
            .join(".gemini/antigravity/conversations")
            .join(format!("{session_id}.db")),
    )
}

/// 从 Antigravity transcript 路径（`brain/<cid>/.system_generated/logs/*.jsonl`）推断会话 ID。
pub fn session_id_from_transcript_path(path: &Path) -> Option<String> {
    let parts: Vec<&str> = path.iter().filter_map(|p| p.to_str()).collect();
    let pos = parts.iter().rposition(|p| *p == "brain")?;
    parts.get(pos + 1).map(|s| s.to_string())
}

/// 以 `SQLITE_OPEN_READ_ONLY` 打开会话库；文件缺失或打开失败返回 `None`。
pub fn open_readonly(db_path: &Path) -> Option<Connection> {
    if !db_path.is_file() {
        return None;
    }
    let flags = OpenFlags::SQLITE_OPEN_READ_ONLY | OpenFlags::SQLITE_OPEN_NO_MUTEX;
    let conn = Connection::open_with_flags(db_path, flags).ok()?;
    conn.busy_timeout(BUSY_TIMEOUT).ok()?;
    Some(conn)
}

/// 一行原始计时：(idx, 解码结果 (start, end, 是否已完成))；metadata 缺失或损坏时为 `None`。
pub type RawTimingRow = (u64, Option<(i64, i64, bool)>);

/// 在已打开连接上执行 `sql`（两个 i64 参数）并解码每行 metadata。
pub fn query_raw_rows(conn: &Connection, sql: &str, a: i64, b: i64) -> Option<Vec<RawTimingRow>> {
    let mut stmt = conn.prepare_cached(sql).ok()?;
    let rows = stmt
        .query_map([a, b], |row| {
            Ok((row.get::<_, i64>(0)?, row.get::<_, Option<Vec<u8>>>(1)?))
        })
        .ok()?;
    let mut out = Vec::new();
    for row in rows {
        let (idx, meta) = row.ok()?;
        let Ok(idx) = u64::try_from(idx) else { continue };
        out.push((idx, meta.as_deref().and_then(decode_metadata_timing_ex)));
    }
    Some(out)
}

/// 在已打开连接上查询 idx 闭区间内的计时（无缓存路径）。
pub fn query_step_timings(conn: &Connection, idx_range: (u64, u64)) -> Option<StepTimings> {
    if idx_range.0 > idx_range.1 {
        return None;
    }
    let lo = i64::try_from(idx_range.0).ok()?;
    let hi = i64::try_from(idx_range.1).ok()?;
    let sql = "SELECT idx, metadata FROM steps WHERE idx BETWEEN ?1 AND ?2";
    let out: StepTimings = query_raw_rows(conn, sql, lo, hi)?
        .into_iter()
        .filter_map(|(idx, t)| t.map(|(s, e, _)| (idx, (s, e))))
        .collect();
    (!out.is_empty()).then_some(out)
}

/// 以只读方式打开指定会话库文件并查询 idx 区间内的计时。
pub fn load_step_timings_from_file(db_path: &Path, idx_range: (u64, u64)) -> Option<StepTimings> {
    if idx_range.0 > idx_range.1 {
        return None;
    }
    query_step_timings(&open_readonly(db_path)?, idx_range)
}

/// 读取 Antigravity 会话 `session_id` 在 `idx_range`（闭区间）内每个步骤的毫秒级起止时间。
///
/// 单轮按主键区间查询，毫秒级完成；只在用户点开轮次详情时懒加载调用。失败一律返回 `None`。
pub fn load_step_timings(session_id: &str, idx_range: (u64, u64)) -> Option<StepTimings> {
    let db_path = conversation_db_path(session_id)?;
    load_step_timings_from_file(&db_path, idx_range)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn varint(mut v: u64, out: &mut Vec<u8>) {
        while v >= 0x80 {
            out.push((v as u8 & 0x7f) | 0x80);
            v >>= 7;
        }
        out.push(v as u8);
    }

    fn timestamp_msg(secs: u64, nanos: u64) -> Vec<u8> {
        let mut m = vec![0x08];
        varint(secs, &mut m);
        m.push(0x10);
        varint(nanos, &mut m);
        m
    }

    fn len_field(field: u64, payload: &[u8], out: &mut Vec<u8>) {
        varint((field << 3) | 2, out);
        varint(payload.len() as u64, out);
        out.extend_from_slice(payload);
    }

    fn sample_metadata() -> Vec<u8> {
        let mut m = Vec::new();
        len_field(1, &timestamp_msg(1_796_727_787, 506_000_000), &mut m);
        m.extend_from_slice(&[0x18, 0x02]); // field 3 varint
        len_field(6, &timestamp_msg(1_796_727_790, 0), &mut m); // unrelated ts
        m.extend_from_slice(&[0x2d, 1, 2, 3, 4]); // field 5 fixed32
        m.extend_from_slice(&[0x39, 1, 2, 3, 4, 5, 6, 7, 8]); // field 7 fixed64
        len_field(8, &timestamp_msg(1_796_727_812, 291_000_000), &mut m);
        len_field(9, b"opaque-bytes", &mut m);
        m
    }

    #[test]
    fn decodes_created_and_completed_fields() {
        let timing = decode_metadata_timing(&sample_metadata()).unwrap();
        assert_eq!(timing, (1_796_727_787_506, 1_796_727_812_291));
    }

    #[test]
    fn missing_completed_is_instant_and_reversed_is_invalid() {
        let mut m = Vec::new();
        len_field(1, &timestamp_msg(1_796_727_787, 0), &mut m);
        assert_eq!(decode_metadata_timing(&m), Some((1_796_727_787_000, 1_796_727_787_000)));
        len_field(8, &timestamp_msg(1_796_727_700, 0), &mut m);
        assert_eq!(decode_metadata_timing(&m), None);
    }

    #[test]
    fn malformed_bytes_never_panic() {
        let full = sample_metadata();
        for cut in 0..full.len() {
            let _ = decode_metadata_timing(&full[..cut]);
        }
        let garbage: [&[u8]; 6] = [
            &[0xff; 12],
            &[0x0a, 0xff, 0xff, 0xff, 0xff, 0x0f],
            &[0x0b, 0x00],
            &[0x00],
            &[0x0a, 0x02, 0x08],
            &[],
        ];
        for g in garbage {
            assert_eq!(decode_metadata_timing(g), None);
        }
        let mut too_old = Vec::new();
        len_field(1, &timestamp_msg(1_000, 0), &mut too_old);
        assert_eq!(decode_metadata_timing(&too_old), None);
    }

    #[test]
    fn session_id_and_db_path_resolution() {
        let p = Path::new("/h/.gemini/antigravity/brain/408b68f1-3f05/.system_generated/logs/t.jsonl");
        assert_eq!(session_id_from_transcript_path(p).as_deref(), Some("408b68f1-3f05"));
        assert!(session_id_from_transcript_path(Path::new("/tmp/a.jsonl")).is_none());
        assert!(conversation_db_path("../etc").is_none());
        assert!(conversation_db_path("").is_none());
    }

    #[test]
    fn loads_timings_from_temp_sqlite() {
        let dir = std::env::temp_dir().join(format!("pg_agy_db_{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let db = dir.join("steps.db");
        let _ = std::fs::remove_file(&db);
        {
            let conn = Connection::open(&db).unwrap();
            conn.execute_batch(
                "CREATE TABLE steps (idx integer PRIMARY KEY, step_type integer, metadata blob);",
            )
            .unwrap();
            let rows: [(i64, Option<Vec<u8>>); 4] = [
                (4, Some(sample_metadata())),
                (5, Some(vec![0xff, 0xff])),
                (6, None),
                (9, Some(sample_metadata())),
            ];
            for (idx, meta) in rows {
                conn.execute("INSERT INTO steps VALUES (?1, 0, ?2)", rusqlite::params![idx, meta])
                    .unwrap();
            }
        }
        let map = load_step_timings_from_file(&db, (3, 6)).unwrap();
        assert_eq!(map.len(), 1);
        assert_eq!(map[&4], (1_796_727_787_506, 1_796_727_812_291));
        assert!(load_step_timings_from_file(&db, (10, 20)).is_none());
        assert!(load_step_timings_from_file(&db, (6, 3)).is_none());
        assert!(load_step_timings_from_file(&dir.join("missing.db"), (0, 9)).is_none());
        let _ = std::fs::remove_dir_all(&dir);
    }
}
