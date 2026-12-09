//! `PG_PERF=1` 帧耗时度量：`update()` 总耗时 + 命名作用域累计 + 左下角 HUD + 可选 CSV 日志。
//!
//! - 未设置 `PG_PERF=1` 时所有入口为零开销早退（`OnceLock<bool>` 缓存）。
//! - `PG_PERF_LOG=<path>` 时每帧追加一行
//!   `t_ms,update_ms,md_file_viewer_ms,md_detail_ms,screen_w`。

use std::collections::VecDeque;
use std::fs::OpenOptions;
use std::io::{BufWriter, Write};
use std::sync::{Mutex, OnceLock};
use std::time::Instant;

use egui::{
    Align2, Area, Context, FontId, Frame, Id, Label, Margin, Order, RichText, Rounding, Stroke,
};

use crate::ui::tokens::{colors, radii, spacing};

/// 环形缓冲帧数。
const RING_LEN: usize = 240;
/// CSV 每 N 帧 flush 一次。
const FLUSH_EVERY: u32 = 30;
/// 低帧率时也至少每 500ms flush 一次（进程被信号终止时静态状态不会 drop）。
const FLUSH_MAX_AGE_MS: u128 = 500;

/// 已知的命名作用域（顺序即 CSV 列顺序）。
pub const SCOPE_NAMES: [&str; 2] = ["md_file_viewer", "md_detail"];

#[derive(Clone, Copy, Default)]
struct FrameSample {
    update_ms: f32,
    interval_ms: f32,
    scopes_ms: [f32; SCOPE_NAMES.len()],
}

struct PerfState {
    epoch: Instant,
    frame_start: Option<Instant>,
    prev_frame_start: Option<Instant>,
    cur_scopes_ms: [f32; SCOPE_NAMES.len()],
    /// 每个作用域最近一次的附注（如虚拟化渲染的 `已渲染/总块数`）。
    notes: [Option<String>; SCOPE_NAMES.len()],
    ring: VecDeque<FrameSample>,
    log: Option<BufWriter<std::fs::File>>,
    frames_since_flush: u32,
    last_flush: Instant,
}

impl PerfState {
    fn new() -> Self {
        let epoch = Instant::now();
        let log = std::env::var_os("PG_PERF_LOG").and_then(|p| {
            write_epoch_sidecar(&p);
            let file = OpenOptions::new().create(true).append(true).open(p).ok()?;
            let mut w = BufWriter::new(file);
            let _ = writeln!(w, "t_ms,update_ms,md_file_viewer_ms,md_detail_ms,screen_w");
            Some(w)
        });
        Self {
            epoch,
            frame_start: None,
            prev_frame_start: None,
            cur_scopes_ms: [0.0; SCOPE_NAMES.len()],
            notes: Default::default(),
            ring: VecDeque::with_capacity(RING_LEN),
            log,
            frames_since_flush: 0,
            last_flush: epoch,
        }
    }

    fn write_csv(&mut self, now: Instant, s: &FrameSample, screen_w: f32) {
        let t_ms = now.duration_since(self.epoch).as_secs_f64() * 1000.0;
        let Some(w) = self.log.as_mut() else {
            return;
        };
        let _ = writeln!(
            w,
            "{t_ms:.3},{:.3},{:.3},{:.3},{screen_w:.1}",
            s.update_ms, s.scopes_ms[0], s.scopes_ms[1]
        );
        self.frames_since_flush += 1;
        let stale = now.duration_since(self.last_flush).as_millis() >= FLUSH_MAX_AGE_MS;
        if self.frames_since_flush >= FLUSH_EVERY || stale {
            self.last_flush = now;
            let _ = w.flush();
            self.frames_since_flush = 0;
        }
    }
}

impl Drop for PerfState {
    fn drop(&mut self) {
        if let Some(w) = self.log.as_mut() {
            let _ = w.flush();
        }
    }
}

/// 写 `<log>.epoch`：`t_ms = 0` 对应的 Unix 毫秒时间戳，供外部脚本对齐阶段标记。
fn write_epoch_sidecar(log_path: &std::ffi::OsStr) {
    let unix_ms = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_or(0, |d| d.as_millis());
    let mut sidecar = log_path.to_os_string();
    sidecar.push(".epoch");
    let _ = std::fs::write(sidecar, format!("{unix_ms}\n"));
}

fn state() -> &'static Mutex<PerfState> {
    static STATE: OnceLock<Mutex<PerfState>> = OnceLock::new();
    STATE.get_or_init(|| Mutex::new(PerfState::new()))
}

/// 是否启用度量（仅读取一次环境变量）。
pub fn enabled() -> bool {
    static ENABLED: OnceLock<bool> = OnceLock::new();
    *ENABLED.get_or_init(|| std::env::var("PG_PERF").is_ok_and(|v| v == "1"))
}

fn with_state(f: impl FnOnce(&mut PerfState)) {
    if !enabled() {
        return;
    }
    if let Ok(mut guard) = state().lock() {
        f(&mut guard);
    }
}

/// 在 `update()` 开头调用。
pub fn frame_begin() {
    with_state(|s| {
        let now = Instant::now();
        s.prev_frame_start = s.frame_start;
        s.frame_start = Some(now);
        s.cur_scopes_ms = [0.0; SCOPE_NAMES.len()];
    });
}

/// 在 `update()` 末尾调用：绘制 HUD，记录本帧样本并写 CSV。
pub fn frame_end(ctx: &Context) {
    if !enabled() {
        return;
    }
    paint_hud(ctx);
    let screen_w = ctx.screen_rect().width();
    with_state(|s| {
        let now = Instant::now();
        let Some(start) = s.frame_start else {
            return;
        };
        let interval_ms = s
            .prev_frame_start
            .map_or(0.0, |p| start.duration_since(p).as_secs_f32() * 1000.0);
        let sample = FrameSample {
            update_ms: now.duration_since(start).as_secs_f32() * 1000.0,
            interval_ms,
            scopes_ms: s.cur_scopes_ms,
        };
        if s.ring.len() >= RING_LEN {
            s.ring.pop_front();
        }
        s.ring.push_back(sample);
        s.write_csv(now, &sample, screen_w);
    });
}

/// 作用域计时守卫：drop 时把耗时累加到本帧对应作用域。
pub struct ScopeGuard {
    slot: Option<(usize, Instant)>,
}

impl Drop for ScopeGuard {
    fn drop(&mut self) {
        let Some((idx, start)) = self.slot else {
            return;
        };
        let ms = start.elapsed().as_secs_f32() * 1000.0;
        with_state(|s| s.cur_scopes_ms[idx] += ms);
    }
}

/// 开启一个命名作用域计时；名称须在 [`SCOPE_NAMES`] 中，否则不计时。
pub fn scope(name: &str) -> ScopeGuard {
    let slot = enabled()
        .then(|| SCOPE_NAMES.iter().position(|n| *n == name))
        .flatten()
        .map(|idx| (idx, Instant::now()));
    ScopeGuard { slot }
}

/// 为命名作用域附加一条 HUD 附注（名称须在 [`SCOPE_NAMES`] 中）；未启用时零开销早退。
pub fn note(name: &str, text: impl FnOnce() -> String) {
    let Some(idx) = SCOPE_NAMES.iter().position(|n| *n == name).filter(|_| enabled()) else {
        return;
    };
    let text = text();
    with_state(|s| s.notes[idx] = Some(text));
}

#[derive(Default)]
struct Stats {
    last: f32,
    p50: f32,
    p95: f32,
    max: f32,
}

fn stats_of(mut v: Vec<f32>) -> Stats {
    let Some(&last) = v.last() else {
        return Stats::default();
    };
    v.sort_by(f32::total_cmp);
    let pick = |q: f32| v[((v.len() - 1) as f32 * q).round() as usize];
    Stats { last, p50: pick(0.5), p95: pick(0.95), max: v[v.len() - 1] }
}

fn hud_lines() -> Vec<String> {
    let mut lines = Vec::new();
    with_state(|s| {
        let fmt = |label: &str, st: Stats| {
            format!(
                "{label:<15} last {:>6.2}  p50 {:>6.2}  p95 {:>6.2}  max {:>6.2}",
                st.last, st.p50, st.p95, st.max
            )
        };
        lines.push(fmt("update ms", stats_of(s.ring.iter().map(|f| f.update_ms).collect())));
        lines.push(fmt("interval ms", stats_of(s.ring.iter().map(|f| f.interval_ms).collect())));
        for (i, name) in SCOPE_NAMES.iter().enumerate() {
            let st = stats_of(s.ring.iter().map(|f| f.scopes_ms[i]).collect());
            lines.push(fmt(name, st));
            if let Some(note) = &s.notes[i] {
                lines.push(format!("  {note}"));
            }
        }
    });
    lines
}

fn paint_hud(ctx: &Context) {
    let lines = hud_lines();
    Area::new(Id::new("pg_perf_hud"))
        .order(Order::Foreground)
        .anchor(Align2::LEFT_BOTTOM, [spacing::SM, -spacing::SM])
        .interactable(false)
        .show(ctx, |ui| {
            Frame::none()
                .fill(colors::with_alpha(colors::BG_ELEVATED, 0xE0))
                .stroke(Stroke::new(1.0, colors::DIVIDER))
                .rounding(Rounding::same(radii::SM))
                .inner_margin(Margin::same(spacing::SM))
                .show(ui, |ui| {
                    ui.label(RichText::new("PG_PERF").color(colors::LIVE_GREEN).monospace());
                    for line in lines {
                        let text = RichText::new(line).font(FontId::monospace(11.0));
                        ui.add(Label::new(text.color(colors::TEXT_SECONDARY)).extend());
                    }
                });
        });
}
