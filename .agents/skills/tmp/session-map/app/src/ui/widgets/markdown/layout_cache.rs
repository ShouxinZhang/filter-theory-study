//! 虚拟化 Markdown 的块高度缓存：按 `(折行宽, 字号)` 键控的高度表 + 前缀和 + 滚动锚点。
//!
//! 纯逻辑模块（不依赖 `egui` 上下文），便于单测：
//! - 每块记录最近一次**精确测量**的高度作为基准（basis），布局键变化时从基准估算，避免连乘误差；
//! - 文本类块高度 ∝ 旧宽/新宽 × 字号比²，代码/公式/表格块仅随字号线性缩放（与宽度无关）；
//! - 前缀和 + 二分定位可见块区间，锚点 `(块下标, 块内比例)` 用于宽度变化时稳定视口顶部。

use std::collections::{HashMap, VecDeque};
use std::ops::Range;

/// 每块“宽度相关性”分类。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BlockKind {
    /// 折行文本（标题、段落、引用、列表）：高度随宽度反比变化。
    Text,
    /// 宽度无关块（代码、公式、表格、分割线）：仅随字号缩放。
    Fixed,
}

/// 布局键：折行宽量化到 1px、字号量化到 1%。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub struct LayoutKey {
    pub width_px: i32,
    pub scale_pct: i32,
}

impl LayoutKey {
    pub fn new(width: f32, font_scale: f32) -> Self {
        let w = if width.is_finite() { width.max(1.0) } else { 1.0 };
        let s = if font_scale.is_finite() { font_scale.clamp(0.1, 10.0) } else { 1.0 };
        Self {
            width_px: w.round() as i32,
            scale_pct: (s * 100.0).round() as i32,
        }
    }

    fn width(self) -> f32 {
        self.width_px.max(1) as f32
    }

    fn scale(self) -> f32 {
        self.scale_pct.max(1) as f32 / 100.0
    }
}

/// 块的初始描述：类别、块前间距与无测量时的启发式高度（不含间距）。
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct BlockSeed {
    pub kind: BlockKind,
    pub gap: f32,
    pub content_estimate: f32,
}

#[derive(Debug, Clone, Copy)]
struct Basis {
    content: f32,
    key: LayoutKey,
    exact: bool,
}

/// 视口顶部锚点：所在块下标、块内比例，以及越出文档首尾的余量。
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Anchor {
    pub idx: usize,
    pub frac: f32,
    pub outside: f32,
}

/// 文本块单次估算的缩放比上下限，防止极端宽度导致高度爆炸。
const TEXT_RATIO_RANGE: (f32, f32) = (0.1, 10.0);

/// 单文档的块高度表。
#[derive(Debug, Clone)]
pub struct BlockHeights {
    signature: (u64, usize),
    key: Option<LayoutKey>,
    seeds: Vec<BlockSeed>,
    basis: Vec<Basis>,
    heights: Vec<f32>,
    prefix: Vec<f32>,
    dirty: bool,
}

impl BlockHeights {
    /// 以源文本签名与块描述构建；所有块初始为估算高度（基准键为 `key`）。
    pub fn new(signature: (u64, usize), seeds: Vec<BlockSeed>, key: LayoutKey) -> Self {
        let basis = seeds
            .iter()
            .map(|s| Basis {
                content: s.content_estimate.max(0.0),
                key,
                exact: false,
            })
            .collect();
        let mut this = Self {
            signature,
            key: None,
            seeds,
            basis,
            heights: Vec::new(),
            prefix: vec![0.0],
            dirty: true,
        };
        this.ensure_key(key);
        this
    }

    pub fn signature(&self) -> (u64, usize) {
        self.signature
    }

    pub fn len(&self) -> usize {
        self.seeds.len()
    }

    pub fn is_empty(&self) -> bool {
        self.seeds.is_empty()
    }

    pub fn key(&self) -> Option<LayoutKey> {
        self.key
    }

    /// 切换布局键：从各块基准重新估算高度（幂等，键相同则不做事）。
    pub fn ensure_key(&mut self, key: LayoutKey) {
        if self.key == Some(key) {
            return;
        }
        self.key = Some(key);
        self.heights = self
            .seeds
            .iter()
            .zip(&self.basis)
            .map(|(seed, basis)| seed.gap + estimate_content(seed.kind, basis, key))
            .collect();
        self.dirty = true;
    }

    /// 记录某块在当前布局键下的精确槽高（含块前间距）。
    pub fn record(&mut self, idx: usize, slot_height: f32) {
        let Some(key) = self.key else { return };
        let (Some(seed), Some(h)) = (self.seeds.get(idx), self.heights.get_mut(idx)) else {
            return;
        };
        let slot = slot_height.max(0.0);
        self.basis[idx] = Basis {
            content: (slot - seed.gap).max(0.0),
            key,
            exact: true,
        };
        if (*h - slot).abs() > 0.01 {
            *h = slot;
            self.dirty = true;
        }
    }

    pub fn is_exact(&self, idx: usize) -> bool {
        self.basis
            .get(idx)
            .is_some_and(|b| b.exact && Some(b.key) == self.key)
    }

    pub fn height(&self, idx: usize) -> f32 {
        self.heights.get(idx).copied().unwrap_or(0.0)
    }

    /// 第 `idx` 块顶部的累计偏移（`idx == len` 时即总高）。
    pub fn prefix(&mut self, idx: usize) -> f32 {
        self.rebuild_prefix();
        self.prefix[idx.min(self.seeds.len())]
    }

    pub fn total(&mut self) -> f32 {
        self.prefix(self.seeds.len())
    }

    fn rebuild_prefix(&mut self) {
        if !self.dirty {
            return;
        }
        self.prefix.clear();
        self.prefix.push(0.0);
        let mut acc = 0.0;
        for h in &self.heights {
            acc += h;
            self.prefix.push(acc);
        }
        self.dirty = false;
    }

    /// 与 `[y0, y1)` 相交的块区间；越过文档末尾时至少返回最后一块以推进测量。
    pub fn visible_range(&mut self, y0: f32, y1: f32) -> Range<usize> {
        self.rebuild_prefix();
        visible_range_in(&self.prefix, y0, y1)
    }

    /// 计算视口顶部 `y` 所在锚点。
    pub fn anchor_at(&mut self, y: f32) -> Option<Anchor> {
        self.rebuild_prefix();
        anchor_in(&self.prefix, y)
    }

    /// 锚点在当前布局下对应的 y 偏移。
    pub fn offset_of(&mut self, anchor: Anchor) -> f32 {
        self.rebuild_prefix();
        let n = self.seeds.len();
        if n == 0 {
            return anchor.outside;
        }
        let idx = anchor.idx.min(n - 1);
        self.prefix[idx] + anchor.frac.clamp(0.0, 1.0) * self.heights[idx] + anchor.outside
    }
}

fn estimate_content(kind: BlockKind, basis: &Basis, key: LayoutKey) -> f32 {
    let s = key.scale() / basis.key.scale();
    let ratio = match kind {
        BlockKind::Text => {
            let w = basis.key.width() / key.width();
            (w * s * s).clamp(TEXT_RATIO_RANGE.0, TEXT_RATIO_RANGE.1)
        }
        BlockKind::Fixed => s,
    };
    basis.content * ratio
}

/// 在前缀和 `prefix`（长度 n+1）上二分可见块区间。
pub fn visible_range_in(prefix: &[f32], y0: f32, y1: f32) -> Range<usize> {
    let n = prefix.len().saturating_sub(1);
    if n == 0 {
        return 0..0;
    }
    let start = prefix.partition_point(|&p| p <= y0).saturating_sub(1).min(n - 1);
    let end = prefix.partition_point(|&p| p < y1).clamp(start + 1, n);
    start..end
}

/// 在前缀和上求 `y` 处锚点；文档为空时返回 `None`。
pub fn anchor_in(prefix: &[f32], y: f32) -> Option<Anchor> {
    let n = prefix.len().checked_sub(1).filter(|&n| n > 0)?;
    let total = prefix[n];
    let clamped = y.clamp(0.0, total);
    let idx = prefix
        .partition_point(|&p| p <= clamped)
        .saturating_sub(1)
        .min(n - 1);
    let h = prefix[idx + 1] - prefix[idx];
    let frac = if h > 0.0 { ((clamped - prefix[idx]) / h).clamp(0.0, 1.0) } else { 0.0 };
    Some(Anchor {
        idx,
        frac,
        outside: y - clamped,
    })
}

/// 单个滚动视图的跨帧状态（锚点、布局键、外宽与正文宽的差值）。
#[derive(Debug, Clone, Copy, Default)]
pub struct ViewState {
    pub doc_key: u64,
    pub anchor: Option<Anchor>,
    /// `scroll_offset - body_local_y`：正文在滚动内容中的起点偏移（如外框内边距）。
    pub pre: f32,
    pub key: Option<LayoutKey>,
    pub width_delta: f32,
    /// 待下一 pass/帧应用的滚动偏移（锚点纠正）。
    pub pending: Option<f32>,
}

/// 文档高度表容量上限（LRU）。
pub const MAX_VIRTUAL_DOCS: usize = 16;
/// 滚动视图状态容量上限（LRU）。
pub const MAX_VIRTUAL_VIEWS: usize = 32;

/// 虚拟化渲染跨帧存储：按 `doc_key` 的高度表 + 按滚动 id 的视图状态，均为 LRU。
#[derive(Debug, Default)]
pub struct VirtualStore {
    docs: HashMap<u64, BlockHeights>,
    doc_order: VecDeque<u64>,
    views: HashMap<u64, ViewState>,
    view_order: VecDeque<u64>,
}

impl VirtualStore {
    /// 取出文档高度表（渲染期间独占，结束后 `put_doc` 放回）。
    pub fn take_doc(&mut self, doc_key: u64) -> Option<BlockHeights> {
        self.docs.remove(&doc_key)
    }

    pub fn put_doc(&mut self, doc_key: u64, doc: BlockHeights) {
        touch_lru(&mut self.doc_order, doc_key, MAX_VIRTUAL_DOCS, &mut self.docs);
        self.docs.insert(doc_key, doc);
    }

    pub fn view(&self, view_key: u64) -> ViewState {
        self.views.get(&view_key).copied().unwrap_or_default()
    }

    pub fn put_view(&mut self, view_key: u64, state: ViewState) {
        touch_lru(&mut self.view_order, view_key, MAX_VIRTUAL_VIEWS, &mut self.views);
        self.views.insert(view_key, state);
    }

    pub fn doc_count(&self) -> usize {
        self.docs.len()
    }
}

fn touch_lru<V>(order: &mut VecDeque<u64>, key: u64, cap: usize, map: &mut HashMap<u64, V>) {
    order.retain(|k| *k != key);
    while order.len() >= cap {
        let Some(oldest) = order.pop_front() else { break };
        map.remove(&oldest);
    }
    order.push_back(key);
}

#[cfg(test)]
mod tests {
    use super::*;

    fn seed(kind: BlockKind, h: f32) -> BlockSeed {
        BlockSeed { kind, gap: 0.0, content_estimate: h }
    }

    fn doc(hs: &[(BlockKind, f32)]) -> BlockHeights {
        let seeds = hs.iter().map(|&(k, h)| seed(k, h)).collect();
        BlockHeights::new((1, 1), seeds, LayoutKey::new(400.0, 1.0))
    }

    #[test]
    fn empty_doc_has_no_range_or_anchor() {
        let mut d = doc(&[]);
        assert_eq!(d.visible_range(0.0, 100.0), 0..0);
        assert_eq!(d.anchor_at(10.0), None);
        assert_eq!(d.total(), 0.0);
    }

    #[test]
    fn visible_range_binary_search() {
        let mut d = doc(&[(BlockKind::Text, 10.0); 10]);
        assert_eq!(d.total(), 100.0);
        assert_eq!(d.visible_range(0.0, 25.0), 0..3);
        assert_eq!(d.visible_range(30.0, 40.0), 3..4);
        assert_eq!(d.visible_range(35.0, 55.0), 3..6);
    }

    #[test]
    fn viewport_beyond_end_keeps_last_block() {
        let mut d = doc(&[(BlockKind::Text, 10.0); 5]);
        assert_eq!(d.visible_range(500.0, 600.0), 4..5);
        assert_eq!(d.visible_range(-50.0, -10.0), 0..1);
    }

    #[test]
    fn single_huge_block_always_visible() {
        let mut d = doc(&[(BlockKind::Text, 1.0e6)]);
        assert_eq!(d.visible_range(5.0e5, 5.0e5 + 800.0), 0..1);
        let a = d.anchor_at(2.5e5).unwrap();
        assert_eq!(a.idx, 0);
        assert!((a.frac - 0.25).abs() < 1e-6);
    }

    #[test]
    fn width_change_scales_text_and_keeps_fixed() {
        let mut d = doc(&[(BlockKind::Text, 100.0), (BlockKind::Fixed, 80.0)]);
        d.record(0, 100.0);
        d.record(1, 80.0);
        d.ensure_key(LayoutKey::new(200.0, 1.0));
        assert!((d.height(0) - 200.0).abs() < 1e-3);
        assert!((d.height(1) - 80.0).abs() < 1e-3);
        assert!(!d.is_exact(0));
        d.ensure_key(LayoutKey::new(400.0, 1.0));
        assert!((d.height(0) - 100.0).abs() < 1e-3, "no compounding error");
    }

    #[test]
    fn font_scale_change_scales_fixed_linearly() {
        let mut d = doc(&[(BlockKind::Text, 100.0), (BlockKind::Fixed, 80.0)]);
        d.ensure_key(LayoutKey::new(400.0, 2.0));
        assert!((d.height(0) - 400.0).abs() < 1e-3);
        assert!((d.height(1) - 160.0).abs() < 1e-3);
    }

    #[test]
    fn gap_is_preserved_across_width_change() {
        let seeds = vec![
            seed(BlockKind::Text, 50.0),
            BlockSeed { kind: BlockKind::Text, gap: 8.0, content_estimate: 50.0 },
        ];
        let mut d = BlockHeights::new((1, 1), seeds, LayoutKey::new(400.0, 1.0));
        d.record(1, 58.0);
        d.ensure_key(LayoutKey::new(800.0, 1.0));
        assert!((d.height(1) - 33.0).abs() < 1e-3);
    }

    #[test]
    fn anchor_recompute_is_stable() {
        let mut d = doc(&[(BlockKind::Text, 100.0), (BlockKind::Text, 100.0), (BlockKind::Fixed, 50.0)]);
        let a = d.anchor_at(150.0).unwrap();
        assert_eq!((a.idx, a.frac), (1, 0.5));
        assert!((d.offset_of(a) - 150.0).abs() < 1e-4);
        d.ensure_key(LayoutKey::new(200.0, 1.0));
        assert!((d.offset_of(a) - 300.0).abs() < 1e-4);
        d.ensure_key(LayoutKey::new(400.0, 1.0));
        assert!((d.offset_of(a) - 150.0).abs() < 1e-4);
    }

    #[test]
    fn anchor_outside_doc_keeps_overshoot() {
        let mut d = doc(&[(BlockKind::Text, 100.0)]);
        let a = d.anchor_at(-12.0).unwrap();
        assert_eq!((a.idx, a.frac, a.outside), (0, 0.0, -12.0));
        assert!((d.offset_of(a) + 12.0).abs() < 1e-4);
        let b = d.anchor_at(130.0).unwrap();
        assert!((d.offset_of(b) - 130.0).abs() < 1e-4);
    }

    #[test]
    fn record_updates_prefix() {
        let mut d = doc(&[(BlockKind::Text, 10.0); 3]);
        d.record(1, 40.0);
        assert!(d.is_exact(1));
        assert_eq!(d.prefix(2), 50.0);
        assert_eq!(d.total(), 60.0);
    }

    #[test]
    fn store_is_lru_capped() {
        let mut store = VirtualStore::default();
        for k in 0..(MAX_VIRTUAL_DOCS as u64 + 4) {
            store.put_doc(k, doc(&[(BlockKind::Text, 1.0)]));
        }
        assert_eq!(store.doc_count(), MAX_VIRTUAL_DOCS);
        assert!(store.take_doc(0).is_none());
        assert!(store.take_doc(MAX_VIRTUAL_DOCS as u64 + 3).is_some());
    }
}
