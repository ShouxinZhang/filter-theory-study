//! LaTeX 数学分隔符预处理：仅在非 fenced code block 与非 inline code 区域内，
//! 将 `\[...\]` 转为 `$$...$$`、将 `\(...\)` 转为 `$...$`。

/// 预处理 LaTeX 数学分隔符：仅在非 fenced code block（```` ``` ```` / `~~~`）
/// 与非 inline code（`` `...` ``）区域内，将 `\[...\]` 转为 `$$...$$`、
/// 将 `\(...\)` 转为 `$...$`。绝不破坏代码块内的 `$HOME` 或 `\[`。
pub fn preprocess_math_delimiters(input: &str) -> String {
    let mut out = String::with_capacity(input.len() + 16);
    let mut fence: Option<(char, usize)> = None;
    let mut in_display_math = false;
    let mut in_inline_math = false;

    for segment in input.split_inclusive('\n') {
        let (line_body, line_ending) = split_line_ending(segment);

        if let Some((f_char, f_len)) = fence {
            out.push_str(segment);
            if is_closing_fence(line_body, f_char, f_len) {
                fence = None;
            }
            continue;
        }

        if !in_display_math && !in_inline_math {
            if let Some(opening) = detect_opening_fence(line_body) {
                fence = Some(opening);
                out.push_str(segment);
                continue;
            }
        }

        process_line_math(
            line_body,
            &mut out,
            &mut in_display_math,
            &mut in_inline_math,
        );
        out.push_str(line_ending);
    }

    out
}

fn split_line_ending(segment: &str) -> (&str, &str) {
    if let Some(body) = segment.strip_suffix("\r\n") {
        (body, "\r\n")
    } else if let Some(body) = segment.strip_suffix('\n') {
        (body, "\n")
    } else {
        (segment, "")
    }
}

/// 检测行首（允许缩进与引用前缀 `>`）是否开启 fenced code block。
fn detect_opening_fence(line: &str) -> Option<(char, usize)> {
    let trimmed = strip_quote_and_indent(line);
    let first = trimmed.chars().next()?;
    if first != '`' && first != '~' {
        return None;
    }
    let count = trimmed.chars().take_while(|&c| c == first).count();
    if count < 3 {
        return None;
    }
    // CommonMark: backtick fence 的 info string 中不能包含反引号
    if first == '`' && trimmed[count..].contains('`') {
        return None;
    }
    Some((first, count))
}

/// 检测行首是否关闭当前 fenced code block。
fn is_closing_fence(line: &str, fence_char: char, min_len: usize) -> bool {
    let trimmed = strip_quote_and_indent(line);
    let count = trimmed.chars().take_while(|&c| c == fence_char).count();
    count >= min_len && trimmed[count..].trim().is_empty()
}

/// 剥离前导空白与块引用标记 `>`，用于识别嵌套在列表或引用中的围栏代码块。
fn strip_quote_and_indent(mut s: &str) -> &str {
    loop {
        s = s.trim_start_matches([' ', '\t']);
        if let Some(rest) = s.strip_prefix('>') {
            s = rest;
        } else {
            return s;
        }
    }
}

/// 逐字节扫描单行非代码块文本，跳过 inline code span 并转换 `\[...\]` / `\(...\)`。
fn process_line_math(
    line: &str,
    out: &mut String,
    in_display_math: &mut bool,
    in_inline_math: &mut bool,
) {
    let bytes = line.as_bytes();
    let len = bytes.len();
    let mut i = 0;

    while i < len {
        // 在非数学环境中优先跳过 inline code span（`...` / ``...``）
        if !*in_display_math && !*in_inline_math && bytes[i] == b'`' {
            i = skip_inline_code_span(line, bytes, i, out);
            continue;
        }

        if bytes[i] == b'\\' && i + 1 < len {
            if let Some(next_i) =
                try_convert_escaped_delim(bytes[i + 1], i, out, in_display_math, in_inline_math)
            {
                i = next_i;
                continue;
            }
        }

        // 安全按 UTF-8 字符边界复制
        let ch = line[i..].chars().next().unwrap();
        out.push(ch);
        i += ch.len_utf8();
    }
}

fn skip_inline_code_span(line: &str, bytes: &[u8], start: usize, out: &mut String) -> usize {
    let len = bytes.len();
    let mut i = start;
    while i < len && bytes[i] == b'`' {
        i += 1;
    }
    let tick_count = i - start;

    if let Some(close_end) = find_closing_backticks(bytes, i, tick_count) {
        out.push_str(&line[start..close_end]);
        close_end
    } else {
        out.push_str(&line[start..i]);
        i
    }
}

fn try_convert_escaped_delim(
    next: u8,
    i: usize,
    out: &mut String,
    in_display_math: &mut bool,
    in_inline_math: &mut bool,
) -> Option<usize> {
    match next {
        // 双反斜杠原样保留并前进 2 字节，防止 `\\[` 或 `\\]` 误匹配
        b'\\' => {
            out.push_str("\\\\");
            Some(i + 2)
        }
        b'[' if !*in_display_math && !*in_inline_math => {
            *in_display_math = true;
            out.push_str("$$");
            Some(i + 2)
        }
        b']' if *in_display_math => {
            *in_display_math = false;
            out.push_str("$$");
            Some(i + 2)
        }
        b'(' if !*in_display_math && !*in_inline_math => {
            *in_inline_math = true;
            out.push('$');
            Some(i + 2)
        }
        b')' if *in_inline_math => {
            *in_inline_math = false;
            out.push('$');
            Some(i + 2)
        }
        _ => None,
    }
}

/// 在当前行中查找与 `tick_count` 等长的闭合反引号序列，返回闭合后的字节偏移。
fn find_closing_backticks(bytes: &[u8], start: usize, tick_count: usize) -> Option<usize> {
    let len = bytes.len();
    let mut j = start;
    while j < len {
        if bytes[j] != b'`' {
            j += 1;
            continue;
        }
        let run_start = j;
        while j < len && bytes[j] == b'`' {
            j += 1;
        }
        if j - run_start == tick_count {
            return Some(j);
        }
    }
    None
}
