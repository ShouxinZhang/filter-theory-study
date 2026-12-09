//! 帧感知 LRU：O(1) 均摊淘汰，且**绝不淘汰当前帧已用过的条目**（容量不足时临时扩容），
//! 从而杜绝「整篇渲染 > 容量 ⇒ 每帧全量重建」的缓存颠簸。
//!
//! 实现：惰性 LRU 队列 `(key, stamp)`。每个条目每帧仅在首次访问时入队一次；淘汰时从队首弹出，
//! 跳过过期记录（`stamp` 不匹配）。队列有效记录按 `stamp` 递增，而本帧首次访问的 `stamp`
//! 必大于所有旧帧条目，所以一旦队首有效记录属于本帧，其余条目也都属于本帧 → 停止淘汰并扩容。
//! 队列膨胀超过 `2·len + COMPACT_SLACK` 时整体压实一次（均摊 O(1)）。

use std::collections::{HashMap, VecDeque};
use std::hash::Hash;

/// 队列压实的额外余量，避免小缓存频繁压实。
const COMPACT_SLACK: usize = 32;

struct Slot<V> {
    value: V,
    stamp: u64,
    frame: u64,
}

/// 帧感知 LRU 缓存；`frame` 由调用方提供（如 `ctx.cumulative_pass_nr()`）。
pub struct FrameLru<K, V> {
    entries: HashMap<K, Slot<V>>,
    queue: VecDeque<(K, u64)>,
    clock: u64,
}

impl<K, V> Default for FrameLru<K, V> {
    fn default() -> Self {
        Self { entries: HashMap::new(), queue: VecDeque::new(), clock: 0 }
    }
}

impl<K: Hash + Eq + Clone, V> FrameLru<K, V> {
    pub fn len(&self) -> usize {
        self.entries.len()
    }

    pub fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }

    pub fn contains(&self, key: &K) -> bool {
        self.entries.contains_key(key)
    }

    /// 命中时把条目标记为「本帧已用」并返回引用（O(1)）。
    pub fn get(&mut self, key: &K, frame: u64) -> Option<&V> {
        let slot = self.entries.get_mut(key)?;
        if slot.frame != frame {
            self.clock += 1;
            slot.frame = frame;
            slot.stamp = self.clock;
            self.queue.push_back((key.clone(), self.clock));
            if self.queue.len() > 2 * self.entries.len() + COMPACT_SLACK {
                self.compact();
            }
        }
        self.entries.get(key).map(|s| &s.value)
    }

    /// 插入（或覆盖）条目并标记为本帧已用；满容时只淘汰非本帧条目，否则扩容。
    pub fn insert(&mut self, key: K, value: V, frame: u64, cap: usize) {
        self.evict_for(frame, cap);
        self.clock += 1;
        let slot = Slot { value, stamp: self.clock, frame };
        self.entries.insert(key.clone(), slot);
        self.queue.push_back((key, self.clock));
        if self.queue.len() > 2 * self.entries.len() + COMPACT_SLACK {
            self.compact();
        }
    }

    fn evict_for(&mut self, frame: u64, cap: usize) {
        while self.entries.len() >= cap.max(1) {
            let Some((key, stamp)) = self.queue.front() else {
                break;
            };
            match self.entries.get(key) {
                Some(slot) if slot.stamp == *stamp => {
                    if slot.frame == frame {
                        break; // 其余条目都在本帧使用过：扩容而非颠簸。
                    }
                    let key = key.clone();
                    self.entries.remove(&key);
                    self.queue.pop_front();
                }
                _ => {
                    self.queue.pop_front();
                }
            }
        }
    }

    fn compact(&mut self) {
        let entries = &self.entries;
        self.queue.retain(|(k, st)| entries.get(k).is_some_and(|s| s.stamp == *st));
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn never_evicts_entries_used_this_frame() {
        let mut lru: FrameLru<u32, u32> = FrameLru::default();
        for k in 0..10 {
            lru.insert(k, k, 1, 4);
        }
        assert_eq!(lru.len(), 10, "grows instead of thrashing within a frame");
        for k in 0..10 {
            assert_eq!(lru.get(&k, 1), Some(&k));
        }
    }

    #[test]
    fn evicts_least_recent_frames_first() {
        let mut lru: FrameLru<u32, u32> = FrameLru::default();
        for k in 0..4 {
            lru.insert(k, k, 1, 4);
        }
        assert!(lru.get(&0, 2).is_some());
        lru.insert(9, 9, 3, 4);
        assert_eq!(lru.len(), 4);
        assert!(lru.contains(&0) && lru.contains(&9) && !lru.contains(&1));
    }

    #[test]
    fn shrinks_back_after_overflow_frame() {
        let mut lru: FrameLru<u32, u32> = FrameLru::default();
        for k in 0..10 {
            lru.insert(k, k, 1, 4);
        }
        lru.insert(100, 100, 2, 4);
        assert_eq!(lru.len(), 4);
        assert!(lru.contains(&100));
    }

    #[test]
    fn queue_stays_bounded_under_repeated_hits() {
        let mut lru: FrameLru<u32, u32> = FrameLru::default();
        for k in 0..8 {
            lru.insert(k, k, 0, 16);
        }
        for frame in 1..1000 {
            for k in 0..8 {
                assert!(lru.get(&k, frame).is_some());
            }
        }
        assert!(lru.queue.len() <= 2 * lru.len() + COMPACT_SLACK + 1);
    }
}
