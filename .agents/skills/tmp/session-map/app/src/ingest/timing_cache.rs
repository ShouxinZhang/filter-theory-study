//! AGY 会话库步骤计时的会话级增量缓存。
//!
//! 静态行（已带完成时间 f8 的步骤）只读一次；之后每次查询只补读：
//! 1. 查询上界超出已覆盖上界时，`idx > max_idx` 的新行（尾部增量；首次只读查询区间）；
//! 2. 区间下界低于已覆盖下界的历史行（一次性回填）；
//! 3. 落在查询区间内、尚无完成时间的 `pending` 行。
//!
//! 复用一个只读连接；db 指纹（dev + inode）变化或 `MAX(idx)` 回退时清空重建。
//! 任何 SQL 错误都丢弃连接并返回 `None`，由调用方降级到公开日志计时。

use std::collections::{BTreeSet, HashMap};
use std::path::{Path, PathBuf};

use rusqlite::Connection;

use super::agy_db::{self, RawTimingRow, StepTimings};

/// db 文件指纹：(设备号, inode)。文件被删除重建时变化。
pub type DbFingerprint = (u64, u64);

const SQL_RANGE: &str = "SELECT idx, metadata FROM steps WHERE idx BETWEEN ?1 AND ?2";
const SQL_MAX: &str = "SELECT COALESCE(MAX(idx), -1) FROM steps";

#[cfg(unix)]
fn fingerprint_of(path: &Path) -> Option<DbFingerprint> {
    use std::os::unix::fs::MetadataExt;
    let meta = std::fs::metadata(path).ok()?;
    Some((meta.dev(), meta.ino()))
}

#[cfg(not(unix))]
fn fingerprint_of(path: &Path) -> Option<DbFingerprint> {
    let meta = std::fs::metadata(path).ok()?;
    let created = meta
        .created()
        .ok()
        .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
        .map_or(0, |d| d.as_nanos() as u64);
    Some((created, 0))
}

/// 单个会话的步骤计时缓存。
#[derive(Default)]
pub struct StepTimingCache {
    session_id: String,
    db_path: PathBuf,
    conn: Option<Connection>,
    fingerprint: Option<DbFingerprint>,
    timings: StepTimings,
    /// 已覆盖区间 `[low_idx, max_idx]`；`None` 表示尚未读过任何行。
    covered: Option<(u64, u64)>,
    /// 已读到但尚无完成时间（或 metadata 暂不可解码）的 idx。
    pending: BTreeSet<u64>,
    /// 累计执行的 SQL 查询次数（供测试与基准观测）。
    pub sql_queries: u64,
}

impl StepTimingCache {
    /// 绑定会话 `session_id` 的默认 db 路径；非法 ID 时路径为空，查询恒返回 `None`。
    pub fn for_session(session_id: &str) -> Self {
        let db_path = agy_db::conversation_db_path(session_id).unwrap_or_default();
        Self::for_db_file(session_id, db_path)
    }

    /// 绑定指定 db 文件（测试与基准使用）。
    pub fn for_db_file(session_id: &str, db_path: PathBuf) -> Self {
        Self { session_id: session_id.to_string(), db_path, ..Self::default() }
    }

    pub fn session_id(&self) -> &str {
        &self.session_id
    }

    pub fn cached_rows(&self) -> usize {
        self.timings.len()
    }

    pub fn pending_count(&self) -> usize {
        self.pending.len()
    }

    /// 清空全部缓存与连接（db 重建、行数回退或错误时调用）。
    pub fn reset(&mut self) {
        self.conn = None;
        self.fingerprint = None;
        self.timings.clear();
        self.covered = None;
        self.pending.clear();
    }

    /// 确保连接可用且指纹未变；指纹变化则清空重建。
    fn ensure_conn(&mut self) -> Option<()> {
        let fp = fingerprint_of(&self.db_path)?;
        if self.fingerprint != Some(fp) {
            self.reset();
        }
        if self.conn.is_none() {
            self.conn = Some(agy_db::open_readonly(&self.db_path)?);
            self.fingerprint = Some(fp);
        }
        Some(())
    }

    fn run_range(&mut self, lo: u64, hi: u64) -> Option<Vec<RawTimingRow>> {
        let conn = self.conn.as_ref()?;
        self.sql_queries += 1;
        let lo = i64::try_from(lo).ok()?;
        let hi = i64::try_from(hi).ok()?;
        agy_db::query_raw_rows(conn, SQL_RANGE, lo, hi)
    }

    fn db_max_idx(&mut self) -> Option<Option<u64>> {
        let conn = self.conn.as_ref()?;
        self.sql_queries += 1;
        let max: i64 = conn.query_row(SQL_MAX, [], |r| r.get(0)).ok()?;
        Some(u64::try_from(max).ok())
    }

    fn absorb(&mut self, rows: Vec<RawTimingRow>) {
        for (idx, timing) in rows {
            match timing {
                Some((s, e, completed)) => {
                    self.timings.insert(idx, (s, e));
                    if completed {
                        self.pending.remove(&idx);
                    } else {
                        self.pending.insert(idx);
                    }
                }
                None => {
                    self.timings.remove(&idx);
                    self.pending.insert(idx);
                }
            }
        }
    }

    fn read_range(&mut self, lo: u64, hi: u64, fresh: &mut Vec<(u64, u64)>) -> Option<()> {
        let rows = self.run_range(lo, hi)?;
        self.absorb(rows);
        fresh.push((lo, hi));
        Some(())
    }

    /// 首次只读查询区间；之后仅在 `hi` 超出已覆盖上界时补读 `idx > max_idx` 的尾部新行，
    /// 在 `lo` 低于已覆盖下界时一次性回填。返回本次新读的 idx 区间。
    ///
    /// `MAX(idx)` 回退视为 db 被重写，清空后重读。
    fn sync_coverage(&mut self, lo: u64, hi: u64) -> Option<Vec<(u64, u64)>> {
        let mut fresh = Vec::new();
        let Some(db_max) = self.db_max_idx()? else {
            self.timings.clear();
            self.pending.clear();
            self.covered = None;
            return Some(fresh);
        };
        if self.covered.is_some_and(|(_, cached_max)| db_max < cached_max) {
            self.reset();
            self.ensure_conn()?;
        }
        let hi = hi.min(db_max);
        let lo = lo.min(hi);
        let (low, max) = match self.covered {
            None => {
                self.read_range(lo, hi, &mut fresh)?;
                (lo, hi)
            }
            Some((low, max)) => {
                let mut new_max = max;
                if hi > max {
                    self.read_range(max + 1, db_max, &mut fresh)?;
                    new_max = db_max;
                }
                if lo < low {
                    self.read_range(lo, low - 1, &mut fresh)?;
                }
                (low.min(lo), new_max)
            }
        };
        self.covered = Some((low, max));
        Some(fresh)
    }

    /// 重新读取区间内此前已缓存的 pending 行（只读其最小..最大 idx 子区间）。
    fn refresh_pending(&mut self, lo: u64, hi: u64, fresh: &[(u64, u64)]) -> Option<()> {
        let stale: BTreeSet<u64> = self
            .pending
            .range(lo..=hi)
            .copied()
            .filter(|idx| !fresh.iter().any(|&(a, b)| (a..=b).contains(idx)))
            .collect();
        let (Some(&first), Some(&last)) = (stale.first(), stale.last()) else { return Some(()) };
        let rows = self.run_range(first, last)?;
        self.absorb(rows.into_iter().filter(|(idx, _)| stale.contains(idx)).collect());
        Some(())
    }

    /// 返回 `None` 表示出错（调用方清空缓存并降级）；`Some(空表)` 表示区间内无计时。
    fn query_inner(&mut self, lo: u64, hi: u64) -> Option<StepTimings> {
        self.ensure_conn()?;
        let fresh = self.sync_coverage(lo, hi)?;
        self.refresh_pending(lo, hi, &fresh)?;
        Some(
            self.timings
                .iter()
                .filter(|(idx, _)| (lo..=hi).contains(*idx))
                .map(|(&idx, &t)| (idx, t))
                .collect(),
        )
    }

    /// 查询 idx 闭区间内的计时：缓存命中部分不触库，只补读增量与 pending 行。
    pub fn query(&mut self, idx_range: (u64, u64)) -> Option<StepTimings> {
        let (lo, hi) = idx_range;
        if lo > hi {
            return None;
        }
        match self.query_inner(lo, hi) {
            Some(map) => (!map.is_empty()).then_some(map),
            None => {
                self.reset();
                None
            }
        }
    }

    /// 区间内是否仍有尚未完成的步骤。
    pub fn has_pending_in(&self, idx_range: (u64, u64)) -> bool {
        idx_range.0 <= idx_range.1 && self.pending.range(idx_range.0..=idx_range.1).next().is_some()
    }

    /// 基准辅助：丢弃覆盖区间尾部 `n` 个 idx 并回退上界，使下次查询把它们当作「新增行」补读。
    pub fn rewind_tail(&mut self, n: u64) {
        let Some((low, max)) = self.covered else { return };
        let new_max = max.saturating_sub(n).max(low);
        self.timings.retain(|&idx, _| idx <= new_max);
        self.pending.retain(|&idx| idx <= new_max);
        self.covered = Some((low, new_max));
    }

    /// 缓存内已覆盖的 idx 区间。
    pub fn covered(&self) -> Option<(u64, u64)> {
        self.covered
    }

    /// 缓存内全部计时（只读视图）。
    pub fn timings(&self) -> &HashMap<u64, (i64, i64)> {
        &self.timings
    }
}

/// 以会话 ID 为键在单个缓存实例上查询；会话切换时自动清空重建。
pub fn query_for_session(
    cache: &mut StepTimingCache,
    session_id: &str,
    idx_range: (u64, u64),
) -> Option<StepTimings> {
    if cache.session_id() != session_id {
        *cache = StepTimingCache::for_session(session_id);
    }
    cache.query(idx_range)
}

#[cfg(test)]
pub(crate) mod test_support {
    use std::path::Path;

    use rusqlite::{params, Connection};

    fn varint(mut v: u64, out: &mut Vec<u8>) {
        while v >= 0x80 {
            out.push((v as u8 & 0x7f) | 0x80);
            v >>= 7;
        }
        out.push(v as u8);
    }

    fn ts_field(field: u64, secs: u64, out: &mut Vec<u8>) {
        let mut ts = vec![0x08];
        varint(secs, &mut ts);
        varint((field << 3) | 2, out);
        varint(ts.len() as u64, out);
        out.extend_from_slice(&ts);
    }

    /// 构造 metadata：字段 1 = start 秒；`end` 为 `Some` 时写入字段 8。
    pub fn meta(start: u64, end: Option<u64>) -> Vec<u8> {
        let mut m = Vec::new();
        ts_field(1, start, &mut m);
        if let Some(e) = end {
            ts_field(8, e, &mut m);
        }
        m
    }

    pub fn create_db(path: &Path) -> Connection {
        let _ = std::fs::remove_file(path);
        let conn = Connection::open(path).unwrap();
        conn.execute_batch("CREATE TABLE steps (idx integer PRIMARY KEY, metadata blob);").unwrap();
        conn
    }

    pub fn upsert(conn: &Connection, idx: i64, start: u64, end: Option<u64>) {
        conn.execute("INSERT OR REPLACE INTO steps VALUES (?1, ?2)", params![idx, meta(start, end)])
            .unwrap();
    }
}

#[cfg(test)]
mod tests {
    use super::test_support::{create_db, upsert};
    use super::*;

    const T0: u64 = 1_796_727_000;

    fn temp_dir(tag: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("pg_tc_{tag}_{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn static_rows_read_once_and_tail_is_incremental() {
        let dir = temp_dir("inc");
        let db = dir.join("s.db");
        let conn = create_db(&db);
        for i in 0..5 {
            upsert(&conn, i, T0 + i as u64, Some(T0 + i as u64 + 1));
        }
        let mut cache = StepTimingCache::for_db_file("s", db.clone());
        assert_eq!(cache.query((1, 3)).unwrap().len(), 3);
        assert_eq!(cache.covered(), Some((1, 3)));
        let q1 = cache.sql_queries;
        // 无新行：只跑一次 MAX(idx)，不再读任何行
        assert_eq!(cache.query((1, 3)).unwrap().len(), 3);
        assert_eq!(cache.sql_queries, q1 + 1);
        upsert(&conn, 5, T0 + 9, Some(T0 + 10));
        let map = cache.query((3, 5)).unwrap();
        assert_eq!(map[&5], (((T0 + 9) * 1000) as i64, ((T0 + 10) * 1000) as i64));
        assert_eq!(cache.sql_queries, q1 + 3, "MAX + 尾部增量各一次");
        // 下界回填
        assert_eq!(cache.query((0, 1)).unwrap().len(), 2);
        assert_eq!(cache.covered(), Some((0, 5)));
        assert!(cache.query((7, 9)).is_none());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn pending_rows_are_requeried_until_completed() {
        let dir = temp_dir("pend");
        let db = dir.join("s.db");
        let conn = create_db(&db);
        upsert(&conn, 0, T0, Some(T0 + 1));
        upsert(&conn, 1, T0 + 2, None);
        let mut cache = StepTimingCache::for_db_file("s", db.clone());
        let map = cache.query((0, 1)).unwrap();
        assert_eq!(map[&1].0, map[&1].1, "无完成时间视为瞬时");
        assert!(cache.has_pending_in((0, 1)));
        assert!(!cache.has_pending_in((0, 0)));
        upsert(&conn, 1, T0 + 2, Some(T0 + 30));
        let q = cache.sql_queries;
        let map = cache.query((0, 1)).unwrap();
        assert_eq!(map[&1].1, ((T0 + 30) * 1000) as i64);
        assert_eq!(cache.sql_queries, q + 2, "MAX + pending 补查");
        assert_eq!(cache.pending_count(), 0);
        let q = cache.sql_queries;
        cache.query((0, 1)).unwrap();
        assert_eq!(cache.sql_queries, q + 1, "已完成后不再补查");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn rebuilt_or_shrunk_db_invalidates_cache() {
        let dir = temp_dir("inv");
        let db = dir.join("s.db");
        {
            let conn = create_db(&db);
            for i in 0..4 {
                upsert(&conn, i, T0 + i as u64, Some(T0 + 100));
            }
        }
        let mut cache = StepTimingCache::for_db_file("s", db.clone());
        assert_eq!(cache.query((0, 3)).unwrap().len(), 4);
        // 行数回退（MAX 下降）→ 清空重建
        Connection::open(&db).unwrap().execute("DELETE FROM steps WHERE idx >= 2", []).unwrap();
        assert_eq!(cache.query((0, 3)).unwrap().len(), 2);
        assert_eq!(cache.cached_rows(), 2);
        // 文件重建（inode 变化）→ 清空重建
        let tmp = dir.join("new.db");
        {
            let conn = create_db(&tmp);
            upsert(&conn, 0, T0 + 50, Some(T0 + 60));
        }
        std::fs::rename(&tmp, &db).unwrap();
        let map = cache.query((0, 3)).unwrap();
        assert_eq!(map.len(), 1);
        assert_eq!(map[&0].0, ((T0 + 50) * 1000) as i64);
        // 文件消失 → None 并清空
        std::fs::remove_file(&db).unwrap();
        assert!(cache.query((0, 3)).is_none());
        assert_eq!(cache.cached_rows(), 0);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn session_switch_resets_cache() {
        let mut cache = StepTimingCache::for_db_file("aaaa", PathBuf::from("/nonexistent.db"));
        assert!(query_for_session(&mut cache, "bbbb", (0, 1)).is_none());
        assert_eq!(cache.session_id(), "bbbb");
        assert!(query_for_session(&mut cache, "../evil", (0, 1)).is_none());
    }
}
