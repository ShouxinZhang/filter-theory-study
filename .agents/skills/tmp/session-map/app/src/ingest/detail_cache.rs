//! 轮次详情（TurnDetail）缓存：已结束轮次只解析一次，进行中的最后一轮每次增量重解析。
//!
//! - 键：`(transcript 路径, turn_index)`，并校验 `(byte_offset, byte_len)` 未变；
//! - 只缓存 `byte_len > 0`（其后已出现下一条用户输入）的已结束轮次；
//! - 进行中的 open turn 每次重新读取 transcript，db 计时经由 [`StepTimingCache`] 增量补读；
//! - 切换会话（transcript 路径变化）时整体清空；容量满时淘汰最久未访问的条目（LRU）。

use std::collections::HashMap;
use std::path::{Path, PathBuf};

use crate::model::{HarnessKind, TurnDetail};

use super::agy_db::StepTimings;
use super::lazy_loader::{load_turn_detail_with, TimingProvider};
use super::timing_cache::{query_for_session, StepTimingCache};

/// 默认缓存的已结束轮次上限。
pub const DEFAULT_TURN_CAPACITY: usize = 256;

impl TimingProvider for StepTimingCache {
    fn step_timings(&mut self, session_id: &str, idx_range: (u64, u64)) -> Option<StepTimings> {
        query_for_session(self, session_id, idx_range)
    }
}

struct Entry {
    span: (u64, u64),
    detail: TurnDetail,
    last_used: u64,
}

/// 缓存命中情况（供测试与基准观测）。
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct CacheStats {
    pub hits: u64,
    pub misses: u64,
}

/// 挂在应用顶层的轮次详情缓存（含会话级 db 计时缓存）。
pub struct TurnDetailCache {
    source: PathBuf,
    capacity: usize,
    entries: HashMap<usize, Entry>,
    clock: u64,
    timings: StepTimingCache,
    pub stats: CacheStats,
}

impl Default for TurnDetailCache {
    fn default() -> Self {
        Self::with_capacity(DEFAULT_TURN_CAPACITY)
    }
}

impl TurnDetailCache {
    pub fn with_capacity(capacity: usize) -> Self {
        Self {
            source: PathBuf::new(),
            capacity: capacity.max(1),
            entries: HashMap::new(),
            clock: 0,
            timings: StepTimingCache::default(),
            stats: CacheStats::default(),
        }
    }

    /// 已缓存的轮次数。
    pub fn len(&self) -> usize {
        self.entries.len()
    }

    pub fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }

    /// 底层 db 计时缓存（只读视图）。
    pub fn timing_cache(&self) -> &StepTimingCache {
        &self.timings
    }

    /// 替换底层 db 计时缓存（测试中可绑定临时 SQLite 文件）。
    pub fn set_timing_cache(&mut self, timings: StepTimingCache) {
        self.timings = timings;
    }

    /// 清空全部轮次与 db 计时缓存。
    pub fn clear(&mut self) {
        self.entries.clear();
        self.timings = StepTimingCache::default();
    }

    fn switch_source(&mut self, path: &Path) {
        if self.source != path {
            self.entries.clear();
            self.source = path.to_path_buf();
        }
    }

    fn evict_if_full(&mut self) {
        if self.entries.len() < self.capacity {
            return;
        }
        let oldest = self.entries.iter().min_by_key(|(_, e)| e.last_used).map(|(&k, _)| k);
        if let Some(k) = oldest {
            self.entries.remove(&k);
        }
    }

    /// 读取一轮详情：已结束轮次命中缓存直接复用；否则解析 transcript 并增量查询 db 计时。
    pub fn load(
        &mut self,
        path: &Path,
        harness: HarnessKind,
        span: (u64, u64),
        turn_index: usize,
    ) -> Result<TurnDetail, String> {
        self.switch_source(path);
        self.clock += 1;
        if let Some(e) = self.entries.get_mut(&turn_index).filter(|e| e.span == span) {
            e.last_used = self.clock;
            self.stats.hits += 1;
            return Ok(e.detail.clone());
        }
        self.stats.misses += 1;
        let detail = load_turn_detail_with(path, harness, span, turn_index, &mut self.timings)?;
        if span.1 > 0 {
            self.evict_if_full();
            let entry = Entry { span, detail: detail.clone(), last_used: self.clock };
            self.entries.insert(turn_index, entry);
        } else {
            self.entries.remove(&turn_index);
        }
        Ok(detail)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ingest::timing_cache::test_support::{create_db, upsert};
    use crate::model::TimingSource;

    const SID: &str = "0000aaaa-1111";
    const T0: u64 = 1_796_724_000;

    fn line(idx: u64, kind: &str, body: &str) -> String {
        format!(r#"{{"step_index":{idx},"type":"{kind}","created_at":"2026-12-08T10:00:{idx:02}Z",{body}}}"#)
    }

    /// 两轮 transcript：轮 0 = idx 0..2（已结束），轮 1 = idx 3..（进行中）。
    fn setup(tag: &str) -> (PathBuf, PathBuf, Vec<u64>) {
        let root = std::env::temp_dir().join(format!("pg_dc_{tag}_{}", std::process::id()));
        let logs = root.join("brain").join(SID).join(".system_generated/logs");
        std::fs::create_dir_all(&logs).unwrap();
        let lines = [
            line(0, "USER_INPUT", r#""content":"<USER_REQUEST>\na\n</USER_REQUEST>""#),
            line(1, "PLANNER_RESPONSE", r#""tool_calls":[{"name":"run_command","args":{"CommandLine":"ls"}}]"#),
            line(2, "PLANNER_RESPONSE", r#""content":"done""#),
            line(3, "USER_INPUT", r#""content":"<USER_REQUEST>\nb\n</USER_REQUEST>""#),
            line(4, "PLANNER_RESPONSE", r#""content":"working""#),
        ];
        let mut offsets = Vec::new();
        let mut text = String::new();
        for l in &lines {
            offsets.push(text.len() as u64);
            text.push_str(l);
            text.push('\n');
        }
        let path = logs.join("transcript_full.jsonl");
        std::fs::write(&path, text).unwrap();
        (root, path, offsets)
    }

    #[test]
    fn closed_turn_hits_cache_and_open_turn_is_reparsed() {
        let (root, path, off) = setup("hit");
        let db = root.join("s.db");
        let conn = create_db(&db);
        for i in 0..4 {
            upsert(&conn, i, T0 + i as u64 * 10, Some(T0 + i as u64 * 10 + 5));
        }
        upsert(&conn, 4, T0 + 40, None); // 进行中：尚无完成时间
        let mut cache = TurnDetailCache::with_capacity(4);
        cache.set_timing_cache(StepTimingCache::for_db_file(SID, db.clone()));
        let closed = (off[0], off[3] - off[0]);
        let d0 = cache.load(&path, HarnessKind::Antigravity, closed, 0).unwrap();
        assert_eq!(d0.timing_source, TimingSource::AgyDb);
        assert_eq!(d0.duration_secs, Some(25));
        let q = cache.timing_cache().sql_queries;
        let again = cache.load(&path, HarnessKind::Antigravity, closed, 0).unwrap();
        assert_eq!(again.duration_secs, d0.duration_secs);
        assert_eq!(cache.stats, CacheStats { hits: 1, misses: 1 });
        assert_eq!(cache.timing_cache().sql_queries, q, "命中不触库");
        // open turn：不缓存，每次重解析并看到 db 增量
        let open = (off[3], 0);
        let d1 = cache.load(&path, HarnessKind::Antigravity, open, 1).unwrap();
        assert_eq!(d1.duration_secs, Some(10));
        upsert(&conn, 4, T0 + 40, Some(T0 + 90));
        let d1b = cache.load(&path, HarnessKind::Antigravity, open, 1).unwrap();
        assert_eq!(d1b.duration_secs, Some(60));
        assert_eq!(cache.len(), 1);
        assert_eq!(cache.stats.misses, 3);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn span_change_session_switch_and_lru_eviction() {
        let (root, path, off) = setup("lru");
        let mut cache = TurnDetailCache::with_capacity(1);
        let closed = (off[0], off[3] - off[0]);
        cache.load(&path, HarnessKind::Antigravity, closed, 0).unwrap();
        // 同一轮跨度变化 → 重新解析
        cache.load(&path, HarnessKind::Antigravity, (off[0], off[2] - off[0]), 0).unwrap();
        assert_eq!(cache.stats.misses, 2);
        // 容量 1：缓存轮 1 时淘汰轮 0
        cache.load(&path, HarnessKind::Antigravity, (off[3], off[4] - off[3]), 1).unwrap();
        assert_eq!(cache.len(), 1);
        cache.load(&path, HarnessKind::Antigravity, closed, 0).unwrap();
        assert_eq!(cache.stats.hits, 0);
        // 切换会话（不同路径）→ 清空
        let other = path.with_file_name("transcript.jsonl");
        std::fs::copy(&path, &other).unwrap();
        cache.load(&other, HarnessKind::Antigravity, (off[3], 0), 1).unwrap();
        assert!(cache.is_empty());
        let _ = std::fs::remove_dir_all(&root);
    }
}
