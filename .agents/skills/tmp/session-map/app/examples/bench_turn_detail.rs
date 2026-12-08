//! 轮次详情加载基准：冷读（无缓存）/ 增量（db 计时缓存已建立）/ 热命中（TurnDetail 缓存）。
//!
//! 运行：`cargo run --release --example bench_turn_detail -- [session_id] [iterations]`
//! 默认会话 `408b68f1-3f05-4700-84c5-5f8db2e2b997`，默认 200 次。
//! 只读访问 AGY 会话库（`SQLITE_OPEN_READ_ONLY`），绝不写入或复制该文件。
//! 注：「冷读」指应用层无缓存；transcript 与 db 文件页通常已在 OS 页缓存中。

use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

use prompt_graph::ingest::agy_db::{self, StepTimings};
use prompt_graph::ingest::lazy_loader::{NoDb, TimingProvider};
use prompt_graph::ingest::timing_cache::StepTimingCache;
use prompt_graph::ingest::{load_turn_detail, load_turn_detail_with, parse_turns_incremental};
use prompt_graph::ingest::TurnDetailCache;
use prompt_graph::model::{HarnessKind, TurnSummary};

const DEFAULT_SID: &str = "408b68f1-3f05-4700-84c5-5f8db2e2b997";
/// 与 agy_db 区间查询相同的 SQL，用于单独测量首次 prepare（schema 加载）开销。
const PROBE_SQL: &str = "SELECT idx, metadata FROM steps WHERE idx BETWEEN ?1 AND ?2";
const H: HarnessKind = HarnessKind::Antigravity;

/// 记录 lazy_loader 请求的 idx 区间，不读 db。
#[derive(Default)]
struct RangeProbe(Option<(u64, u64)>);

impl TimingProvider for RangeProbe {
    fn step_timings(&mut self, _: &str, range: (u64, u64)) -> Option<StepTimings> {
        self.0 = Some(range);
        None
    }
}

struct Stats {
    median: f64,
    p95: f64,
}

fn measure(n: usize, mut f: impl FnMut()) -> Stats {
    f(); // 预热一次
    let mut v: Vec<Duration> = (0..n)
        .map(|_| {
            let t = Instant::now();
            f();
            t.elapsed()
        })
        .collect();
    v.sort();
    let us = |d: Duration| d.as_secs_f64() * 1e6;
    Stats { median: us(v[v.len() / 2]), p95: us(v[(v.len() * 95 / 100).min(v.len() - 1)]) }
}

/// 每次迭代先执行未计时的 `setup`，只对 `f(setup 结果)` 计时。
fn measure_with_setup<T>(n: usize, mut setup: impl FnMut() -> T, mut f: impl FnMut(T)) -> Stats {
    let mut v: Vec<Duration> = (0..n)
        .map(|_| {
            let input = setup();
            let t = Instant::now();
            f(input);
            t.elapsed()
        })
        .collect();
    v.sort();
    let us = |d: Duration| d.as_secs_f64() * 1e6;
    Stats { median: us(v[v.len() / 2]), p95: us(v[(v.len() * 95 / 100).min(v.len() - 1)]) }
}

fn row(label: &str, s: &Stats) {
    println!("| {label:<44} | {:>10.1} | {:>10.1} |", s.median, s.p95);
}

fn span(t: &TurnSummary) -> (u64, u64) {
    (t.byte_offset, t.byte_len)
}

fn pick_turns(path: &Path, turns: &[TurnSummary]) -> Vec<(&'static str, TurnSummary)> {
    let closed: Vec<&TurnSummary> = turns.iter().filter(|t| t.byte_len > 0).collect();
    let early = closed.get(1).or(closed.first()).copied().cloned();
    let heavy = closed
        .iter()
        .max_by_key(|t| {
            load_turn_detail_with(path, H, span(t), t.turn_index, &mut NoDb)
                .map_or(0, |d| d.tool_call_count)
        })
        .copied()
        .cloned();
    let mut out = Vec::new();
    out.extend(early.map(|t| ("较早已完成轮次", t)));
    out.extend(heavy.map(|t| ("工具步骤最多的轮次", t)));
    out.extend(turns.last().cloned().map(|t| ("最后一轮 (open turn)", t)));
    out
}

fn bench_cold(path: &Path, db: &Path, t: &TurnSummary, n: usize) {
    let mut probe = RangeProbe::default();
    let _ = load_turn_detail_with(path, H, span(t), t.turn_index, &mut probe);
    let range = probe.0.unwrap_or((0, 0));
    row("冷读 总计 (load_turn_detail + 新开连接)", &measure(n, || {
        let _ = load_turn_detail(path, H, t.byte_offset, t.byte_len, t.turn_index);
    }));
    row("  ├ transcript seek + 解析", &measure(n, || {
        let _ = load_turn_detail_with(path, H, span(t), t.turn_index, &mut NoDb);
    }));
    row("  ├ db 只读打开 (含首次 prepare/schema 加载)", &measure(n, || {
        let conn = agy_db::open_readonly(db).expect("open db");
        let _ = conn.prepare_cached(PROBE_SQL).map(|_| ());
    }));
    let open_prepared = || {
        let conn = agy_db::open_readonly(db).expect("open db");
        let _ = conn.prepare_cached(PROBE_SQL).map(|_| ());
        conn
    };
    row("  └ db 区间查询 + protobuf 解码 (新连接)", &measure_with_setup(n, open_prepared, |conn| {
        let _ = agy_db::query_step_timings(&conn, range);
    }));
    let conn = open_prepared();
    let _ = agy_db::query_step_timings(&conn, range);
    row("  (参考) 同一连接复用时的区间查询", &measure(n, || {
        let _ = agy_db::query_step_timings(&conn, range);
    }));
    println!("|   idx 区间 {range:?}，命中计时行数 {:<18} | | |", agy_db::query_step_timings(&conn, range).map_or(0, |m| m.len()));
}

fn bench_incremental(sid: &str, db: &Path, path: &Path, t: &TurnSummary, n: usize) {
    let mut probe = RangeProbe::default();
    let _ = load_turn_detail_with(path, H, span(t), t.turn_index, &mut probe);
    let range = probe.0.unwrap_or((0, 0));
    let fresh = || StepTimingCache::for_db_file(sid, db.to_path_buf());
    row("缓存首次建立 (新连接 + MAX + 读查询区间)", &measure(n, || {
        let _ = fresh().query(range);
    }));
    let mut cache = fresh();
    let _ = cache.query(range);
    row("增量: 无新行 (MAX + 区间内 pending 补查)", &measure(n, || {
        let _ = cache.query(range);
    }));
    if t.byte_len == 0 {
        // open turn 的步骤持续追加在尾部：预热 [hi-64, hi] 后回退 k 行，模拟 k 个新步骤落库。
        let tail = (range.1.saturating_sub(64), range.1);
        let mut tail_cache = fresh();
        let _ = tail_cache.query(tail);
        for k in [5u64, 20] {
            row(&format!("增量: 模拟新增 {k} 步 (MAX + 尾部补读 + pending)"), &measure(n, || {
                tail_cache.rewind_tail(k);
                let _ = tail_cache.query(tail);
            }));
        }
    }
    println!("|   缓存行数 {}，pending {:<26} | | |", cache.cached_rows(), cache.pending_count());
}

fn bench_turn_cache(sid: &str, db: &Path, path: &Path, t: &TurnSummary, n: usize) {
    let mut cache = TurnDetailCache::default();
    cache.set_timing_cache(StepTimingCache::for_db_file(sid, db.to_path_buf()));
    let _ = cache.load(path, H, span(t), t.turn_index);
    let label = if t.byte_len > 0 { "热命中: TurnDetail 缓存" } else { "open turn: transcript 重解析 + db 增量" };
    row(label, &measure(n, || {
        let _ = cache.load(path, H, span(t), t.turn_index);
    }));
}

fn main() {
    let mut args = std::env::args().skip(1);
    let sid = args.next().unwrap_or_else(|| DEFAULT_SID.to_string());
    let n: usize = args.next().and_then(|s| s.parse().ok()).unwrap_or(200);
    let home = PathBuf::from(std::env::var_os("HOME").expect("HOME"));
    let path = home.join(format!(".gemini/antigravity/brain/{sid}/.system_generated/logs/transcript_full.jsonl"));
    let db = agy_db::conversation_db_path(&sid).expect("invalid session id");
    let (turns, _) = parse_turns_incremental(&path, H, 0, 0).expect("parse transcript");
    println!("会话 {sid}：{} 轮，迭代 {n} 次，单位 µs\n", turns.len());
    for (name, t) in pick_turns(&path, &turns) {
        println!("### {name}（turn {}，{} 字节）\n", t.turn_index, t.byte_len);
        println!("| {:<44} | {:>10} | {:>10} |", "项目", "中位数", "p95");
        println!("|{:-<46}|{:-<12}|{:-<12}|", "", "", "");
        bench_cold(&path, &db, &t, n);
        bench_incremental(&sid, &db, &path, &t, n);
        bench_turn_cache(&sid, &db, &path, &t, n);
        println!();
    }
}
