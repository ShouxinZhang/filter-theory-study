use std::fs::File;
use std::io::Read;
use std::path::{Component, Path, PathBuf};

use super::FileViewerEntry;

/// 本地预览单文件最大读取字节数（2 MiB）。
const MAX_FILE_BYTES: usize = 2 * 1024 * 1024;
/// 二进制文件探测窗口（前 4 KiB）。
const BINARY_PROBE_BYTES: usize = 4096;

/// 解析本地链接（支持 `file://`、绝对路径、相对路径、UTF-8 百分号编码与 `#L63` / `#L10-L20` / `#L10-20` 行号锚点）。
pub fn parse_local_link(
    raw_url: &str,
    base_dir: Option<&Path>,
    workspace_root: Option<&Path>,
) -> Option<(PathBuf, Option<(usize, usize)>)> {
    let trimmed = raw_url.trim();
    if trimmed.is_empty() || trimmed.starts_with('#') {
        return None;
    }

    let lower = trimmed.to_ascii_lowercase();
    if lower.starts_with("http://") || lower.starts_with("https://") || lower.starts_with("mailto:") {
        return None;
    }

    let (path_part, fragment) = match trimmed.split_once('#') {
        Some((p, f)) => (p, Some(f)),
        None => (trimmed, None),
    };
    if path_part.is_empty() {
        return None;
    }

    let line_range = fragment.and_then(parse_line_range);
    let stripped = strip_file_scheme(path_part);
    if stripped.is_empty() {
        return None;
    }

    let decoded = percent_decode_utf8(stripped);
    if decoded.is_empty() {
        return None;
    }

    let candidate = PathBuf::from(&decoded);
    let resolved = if candidate.is_absolute() {
        normalize_path(&candidate)
    } else {
        resolve_relative_path(&candidate, base_dir, workspace_root)
    };

    Some((resolved, line_range))
}

/// 读取本地文件（限制最大 2 MiB，按 UTF-8 字符边界安全截断，并检测前 4 KiB 是否含 `\0` 二进制字节）。
pub fn load_local_file(path: &Path, line_range: Option<(usize, usize)>) -> FileViewerEntry {
    load_local_file_with_limit(path, line_range, MAX_FILE_BYTES)
}

fn load_local_file_with_limit(
    path: &Path,
    line_range: Option<(usize, usize)>,
    max_bytes: usize,
) -> FileViewerEntry {
    let mut file = match File::open(path) {
        Ok(f) => f,
        Err(err) => {
            return FileViewerEntry {
                path: path.to_path_buf(),
                line_range,
                content: Err(format!("无法读取文件：{err}")),
                truncated: false,
            };
        }
    };

    let mut buf = Vec::new();
    let limit = max_bytes.saturating_add(1) as u64;
    if let Err(err) = file.by_ref().take(limit).read_to_end(&mut buf) {
        return FileViewerEntry {
            path: path.to_path_buf(),
            line_range,
            content: Err(format!("读取文件内容失败：{err}")),
            truncated: false,
        };
    }

    let truncated = buf.len() > max_bytes;
    if truncated {
        buf.truncate(max_bytes);
    }

    let probe_len = buf.len().min(BINARY_PROBE_BYTES);
    if buf[..probe_len].contains(&0u8) {
        return FileViewerEntry {
            path: path.to_path_buf(),
            line_range,
            content: Err("检测到二进制文件（包含 NUL 字节），不支持文本预览。".to_string()),
            truncated: false,
        };
    }

    // 若因长度上限截断，确保不会把尾部多字节 UTF-8 字符劈成半截。
    if truncated {
        if let Err(err) = std::str::from_utf8(&buf) {
            if err.error_len().is_none() {
                buf.truncate(err.valid_up_to());
            }
        }
    }

    let text = match String::from_utf8(buf) {
        Ok(s) => s,
        Err(err) => String::from_utf8_lossy(err.as_bytes()).into_owned(),
    };

    FileViewerEntry {
        path: path.to_path_buf(),
        line_range,
        content: Ok(text),
        truncated,
    }
}

pub(super) fn format_breadcrumb_path(path: &Path, workspace_root: Option<&Path>) -> String {
    if let Some(root) = workspace_root {
        if let Ok(rel) = path.strip_prefix(root) {
            let s = rel.to_string_lossy();
            if !s.is_empty() {
                return s.into_owned();
            }
        }
    }
    path.display().to_string()
}

pub(super) fn file_extension_lower(path: &Path) -> String {
    path.extension()
        .and_then(|e| e.to_str())
        .map(|s| s.to_ascii_lowercase())
        .unwrap_or_default()
}

fn strip_file_scheme(raw: &str) -> &str {
    let lower = raw.to_ascii_lowercase();
    if lower.starts_with("file://localhost/") {
        &raw["file://localhost".len()..]
    } else if lower.starts_with("file://") {
        &raw["file://".len()..]
    } else {
        raw
    }
}

/// 解析 `#L63` / `#L10-L20` / `#L10-20` 行号锚点；非行号锚点返回 `None`。
fn parse_line_range(fragment: &str) -> Option<(usize, usize)> {
    let frag = fragment.trim();
    let rest = frag.strip_prefix('L').or_else(|| frag.strip_prefix('l'))?;
    if rest.is_empty() {
        return None;
    }

    if let Some((start_s, end_s)) = rest.split_once('-') {
        let start = start_s.parse::<usize>().ok()?;
        let end_clean = end_s
            .strip_prefix('L')
            .or_else(|| end_s.strip_prefix('l'))
            .unwrap_or(end_s);
        let end = end_clean.parse::<usize>().ok()?;
        if start == 0 || end == 0 {
            return None;
        }
        Some(if start <= end { (start, end) } else { (end, start) })
    } else {
        let line = rest.parse::<usize>().ok()?;
        (line > 0).then_some((line, line))
    }
}

/// UTF-8 安全的 URL 百分号解码（如 `%E6%9D%A1%E4%BB%B6` → `条件`，`%20` → 空格）。
fn percent_decode_utf8(input: &str) -> String {
    let bytes = input.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0usize;
    while i < bytes.len() {
        if bytes[i] == b'%' && i + 2 < bytes.len() {
            if let (Some(hi), Some(lo)) = (hex_val(bytes[i + 1]), hex_val(bytes[i + 2])) {
                out.push((hi << 4) | lo);
                i += 3;
                continue;
            }
        }
        out.push(bytes[i]);
        i += 1;
    }
    match String::from_utf8(out) {
        Ok(s) => s,
        Err(err) => String::from_utf8_lossy(err.as_bytes()).into_owned(),
    }
}

#[inline]
fn hex_val(b: u8) -> Option<u8> {
    match b {
        b'0'..=b'9' => Some(b - b'0'),
        b'a'..=b'f' => Some(b - b'a' + 10),
        b'A'..=b'F' => Some(b - b'A' + 10),
        _ => None,
    }
}

fn resolve_relative_path(
    rel: &Path,
    base_dir: Option<&Path>,
    workspace_root: Option<&Path>,
) -> PathBuf {
    let base_candidate = base_dir.map(|b| normalize_path(&b.join(rel)));
    if let Some(ref p) = base_candidate {
        if p.exists() {
            return p.clone();
        }
    }

    let root_candidate = workspace_root.map(|r| normalize_path(&r.join(rel)));
    if let Some(ref p) = root_candidate {
        if p.exists() {
            return p.clone();
        }
    }

    base_candidate
        .or(root_candidate)
        .unwrap_or_else(|| normalize_path(rel))
}

fn normalize_path(path: &Path) -> PathBuf {
    let mut out = PathBuf::new();
    for comp in path.components() {
        match comp {
            Component::CurDir => {}
            Component::ParentDir => {
                if !out.pop() {
                    out.push(comp.as_os_str());
                }
            }
            other => out.push(other.as_os_str()),
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use std::fs;
    use std::time::{SystemTime, UNIX_EPOCH};

    use super::*;

    fn make_temp_dir(tag: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        let dir = std::env::temp_dir().join(format!(
            "pg_file_viewer_test_{tag}_{}_{}",
            std::process::id(),
            nanos
        ));
        fs::create_dir_all(&dir).expect("create temp test dir");
        dir
    }

    #[test]
    fn parses_file_scheme_and_localhost_with_line_anchors() {
        let (p1, r1) = parse_local_link("file:///tmp/demo/notes.md#L63", None, None).unwrap();
        assert_eq!(p1, PathBuf::from("/tmp/demo/notes.md"));
        assert_eq!(r1, Some((63, 63)));

        let (p2, r2) =
            parse_local_link("file://localhost/tmp/demo/main.rs#L10-L20", None, None).unwrap();
        assert_eq!(p2, PathBuf::from("/tmp/demo/main.rs"));
        assert_eq!(r2, Some((10, 20)));

        let (p3, r3) = parse_local_link("/tmp/demo/lib.rs#L10-20", None, None).unwrap();
        assert_eq!(p3, PathBuf::from("/tmp/demo/lib.rs"));
        assert_eq!(r3, Some((10, 20)));

        let (p4, r4) = parse_local_link("/tmp/demo/doc.md#section-intro", None, None).unwrap();
        assert_eq!(p4, PathBuf::from("/tmp/demo/doc.md"));
        assert_eq!(r4, None);
    }

    #[test]
    fn decodes_utf8_percent_encoded_paths() {
        let url = "file:///tmp/%E6%9D%A1%E4%BB%B6/my%20file.md#L5";
        let (path, range) = parse_local_link(url, None, None).unwrap();
        assert_eq!(path, PathBuf::from("/tmp/条件/my file.md"));
        assert_eq!(range, Some((5, 5)));
    }

    #[test]
    fn resolves_relative_path_preferring_base_dir_then_workspace_root() {
        let root = make_temp_dir("rel");
        let sub = root.join("sub");
        fs::create_dir_all(&sub).unwrap();
        let in_sub = sub.join("local.md");
        let in_root = root.join("root_only.md");
        fs::write(&in_sub, "sub").unwrap();
        fs::write(&in_root, "root").unwrap();

        let (p1, _) = parse_local_link("./local.md", Some(&sub), Some(&root)).unwrap();
        assert_eq!(p1, in_sub);

        let (p2, _) = parse_local_link("root_only.md", Some(&sub), Some(&root)).unwrap();
        assert_eq!(p2, in_root);

        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn rejects_external_urls_and_fragment_only_links() {
        assert!(parse_local_link("https://example.com/a.md", None, None).is_none());
        assert!(parse_local_link("http://localhost:8080", None, None).is_none());
        assert!(parse_local_link("mailto:test@example.com", None, None).is_none());
        assert!(parse_local_link("#section", None, None).is_none());
        assert!(parse_local_link("   ", None, None).is_none());
    }

    #[test]
    fn load_local_file_reads_text_detects_binary_and_truncates_utf8_safely() {
        let dir = make_temp_dir("load");

        // 1. 正常文本读取
        let txt_path = dir.join("hello.txt");
        fs::write(&txt_path, "第一行\n第二行\n").unwrap();
        let entry = load_local_file(&txt_path, Some((1, 2)));
        assert!(!entry.truncated);
        assert_eq!(entry.line_range, Some((1, 2)));
        assert_eq!(entry.content.unwrap(), "第一行\n第二行\n");

        // 2. 二进制文件（含 NUL 字节）
        let bin_path = dir.join("blob.bin");
        fs::write(&bin_path, b"PNG\x00\x01\x02binary").unwrap();
        let bin_entry = load_local_file(&bin_path, None);
        assert!(bin_entry.content.is_err());
        assert!(!bin_entry.truncated);

        // 3. UTF-8 字符边界安全截断（中文每字 3 字节，limit=5 应截断为 1 个字 = 3 字节，不乱码）
        let utf8_path = dir.join("cjk.txt");
        fs::write(&utf8_path, "条件过滤理论").unwrap();
        let trunc_entry = load_local_file_with_limit(&utf8_path, None, 5);
        assert!(trunc_entry.truncated);
        assert_eq!(trunc_entry.content.unwrap(), "条");

        // 4. 不存在的文件
        let missing = load_local_file(&dir.join("missing.md"), None);
        assert!(missing.content.is_err());

        let _ = fs::remove_dir_all(&dir);
    }
}
