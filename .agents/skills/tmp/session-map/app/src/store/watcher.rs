use std::fs;
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{mpsc, Arc};
use std::thread::{self, JoinHandle};
use std::time::{Duration, SystemTime};

use crate::ingest::parse_turns_incremental;
use crate::model::{ProposalQueue, SessionInfo, TurnSummary};
use crate::store::GraphStore;

const POLL_INTERVAL_MS: u64 = 500;
const SLEEP_SLICE_MS: u64 = 50;
const PROPOSALS_FILE_NAME: &str = "agent-proposals.json";

#[derive(Debug, Clone)]
pub enum WatchEvent {
    NewTurns(Vec<TurnSummary>),
    ProposalsUpdated(ProposalQueue),
    Status(String),
}

pub struct SessionWatcher {
    rx: mpsc::Receiver<WatchEvent>,
    stop: Arc<AtomicBool>,
    handle: Option<JoinHandle<()>>,
}

type FileSig = Option<(Option<SystemTime>, u64)>;

fn file_signature(path: &Path) -> FileSig {
    fs::metadata(path)
        .ok()
        .map(|meta| (meta.modified().ok(), meta.len()))
}

/// Checks transcript growth and sends any new turns; returns `false` if receiver closed.
fn poll_transcript_growth(
    session: &SessionInfo,
    offset: &mut u64,
    turns_count: &mut usize,
    tx: &mpsc::Sender<WatchEvent>,
) -> bool {
    let Ok(meta) = fs::metadata(&session.source_path) else {
        return true;
    };
    if meta.len() <= *offset {
        return true;
    }

    match parse_turns_incremental(&session.source_path, session.harness, *offset, *turns_count) {
        Ok((new_turns, new_offset)) => {
            *offset = new_offset;
            *turns_count += new_turns.len();
            new_turns.is_empty() || tx.send(WatchEvent::NewTurns(new_turns)).is_ok()
        }
        Err(err) => tx
            .send(WatchEvent::Status(format!("增量解析日志失败: {err}")))
            .is_ok(),
    }
}

/// Checks proposals file mtime/size change; returns `false` if receiver closed.
fn poll_proposals_update(
    map_dir: &Path,
    proposals_path: &Path,
    last_sig: &mut FileSig,
    tx: &mpsc::Sender<WatchEvent>,
) -> bool {
    let current_sig = file_signature(proposals_path);
    if current_sig == *last_sig {
        return true;
    }
    *last_sig = current_sig;
    let queue = GraphStore::load_proposals(map_dir);
    tx.send(WatchEvent::ProposalsUpdated(queue)).is_ok()
}

fn sleep_with_stop(stop_flag: &AtomicBool, slices: u64) {
    for _ in 0..slices {
        if stop_flag.load(Ordering::Relaxed) {
            break;
        }
        thread::sleep(Duration::from_millis(SLEEP_SLICE_MS));
    }
}

fn run_watch_loop(
    session: SessionInfo,
    initial_offset: u64,
    initial_turns: usize,
    mut last_proposals_sig: FileSig,
    stop_flag: Arc<AtomicBool>,
    tx: mpsc::Sender<WatchEvent>,
) {
    let proposals_path = session.map_dir.join(PROPOSALS_FILE_NAME);
    let mut offset = initial_offset;
    let mut turns_count = initial_turns;
    let slices = (POLL_INTERVAL_MS / SLEEP_SLICE_MS).max(1);

    while !stop_flag.load(Ordering::Relaxed) {
        if !poll_transcript_growth(&session, &mut offset, &mut turns_count, &tx) {
            break;
        }
        if !poll_proposals_update(&session.map_dir, &proposals_path, &mut last_proposals_sig, &tx) {
            break;
        }
        sleep_with_stop(&stop_flag, slices);
    }
}

impl SessionWatcher {
    pub fn start(session: SessionInfo, initial_offset: u64, initial_turns: usize) -> Self {
        let (tx, rx) = mpsc::channel();
        let stop = Arc::new(AtomicBool::new(false));
        let stop_flag = Arc::clone(&stop);

        let proposals_path = session.map_dir.join(PROPOSALS_FILE_NAME);
        let last_proposals_sig = file_signature(&proposals_path);

        let handle = thread::spawn(move || {
            run_watch_loop(
                session,
                initial_offset,
                initial_turns,
                last_proposals_sig,
                stop_flag,
                tx,
            );
        });

        Self {
            rx,
            stop,
            handle: Some(handle),
        }
    }

    pub fn try_recv(&self) -> Option<WatchEvent> {
        self.rx.try_recv().ok()
    }
}

impl Drop for SessionWatcher {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::Relaxed);
        if let Some(handle) = self.handle.take() {
            let _ = handle.join();
        }
    }
}

#[cfg(test)]
mod tests {
    use std::path::PathBuf;
    use std::time::UNIX_EPOCH;

    use super::*;
    use crate::model::{AgentProposal, HarnessKind, ProposalOp};

    fn make_temp_dir(tag: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        let dir = std::env::temp_dir().join(format!(
            "prompt_graph_watcher_test_{tag}_{}_{nanos}",
            std::process::id()
        ));
        let _ = fs::create_dir_all(&dir);
        dir
    }

    #[test]
    fn test_watcher_detects_proposals_update_and_stops_cleanly() {
        let dir = make_temp_dir("proposals_watch");
        let session = SessionInfo {
            session_id: "sess-watch-001".to_string(),
            harness: HarnessKind::Antigravity,
            title: "Watcher Test".to_string(),
            source_path: dir.join("transcript_full.jsonl"),
            map_dir: dir.clone(),
        };

        let watcher = SessionWatcher::start(session.clone(), 0, 0);

        let queue = ProposalQueue {
            proposals: vec![AgentProposal {
                id: "wp_1".to_string(),
                summary: "测试热监听提案".to_string(),
                created_at: "2026-12-07 18:10:00".to_string(),
                op: ProposalOp::RenameTopic {
                    node_id: "t_root".to_string(),
                    new_title: "新主线".to_string(),
                },
            }],
        };
        GraphStore::save_proposals(&dir, &queue).expect("写入提案文件");

        let mut received = None;
        for _ in 0..30 {
            if let Some(WatchEvent::ProposalsUpdated(q)) = watcher.try_recv() {
                received = Some(q);
                break;
            }
            thread::sleep(Duration::from_millis(50));
        }

        let got = received.expect("应在轮询窗口内收到 ProposalsUpdated 事件");
        assert_eq!(got.proposals.len(), 1);
        assert_eq!(got.proposals[0].id, "wp_1");

        drop(watcher);
        let _ = fs::remove_dir_all(&dir);
    }
}
