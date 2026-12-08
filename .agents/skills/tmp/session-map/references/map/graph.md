- agent name: gemini-4-neon
- harness: antigravity
- session: [408b68f1](conversation://408b68f1-3f05-4700-84c5-5f8db2e2b997)
- time: 2026-12-08 15:39 (Asia/Singapore)

# 会话图谱与 PromptGraph 桌面应用

`PromptGraph` 是内置于本技能 `app/` 的纯 Rust 桌面应用，实时热同步 `.agents/.tmp/session/<id>/`，用于以**可无限嵌套的树 + 可显隐跨枝语义连线**整理长会话的上下文与思路。

## 启动方式

```bash
S=.agents/skills/tmp/session-map/scripts/sync.py

# 按需增量编译 release 并启动（默认打开最近会话）
python3 $S gui

# 直接定位到指定会话（支持前 8 位）
python3 $S gui 408b68f1

# 仅编译输出二进制路径 / 强制重编
python3 $S gui --build-only
python3 $S gui --rebuild
```

## 文件主权与热同步约定

所有图谱状态均存于对应会话的 `.agents/.tmp/session/<id>/map/` 下：

| 文件 | 主权方 | 说明 |
| --- | --- | --- |
| `map/graph.json` | **人类主权** | 保存主题节点 (`t_*`)、轮次节点 (`p_*`)、折叠态、手动坐标与跨枝连线 (`e_*`)。**AI 仅只读参考，禁止直接覆写。** |
| `map/links/<id>.md` | **人机共写** | 跨枝连线 `e_*` 的独立 Markdown/LaTeX 注释文件（由 `CrossLink.note_path` 索引），可在右侧面板直接预览与编辑。 |
| `map/agent-proposals.json` | **Agent 提案队列** | AI 将归纳/重排/跨枝连线建议原子写入此文件；GUI 每 500ms 热检测并在右上角弹出 **「AI 提案 (N)」**，由人类逐条审核或「全部采纳」（支持 `Ctrl+Z` 撤销）。 |

## `agent-proposals.json` 协议

写入前先读取 `map/graph.json` 确认已有节点 ID（根节点为 `t_root`，第 `k` 轮人类输入对应 `p_{k-1}`，0-based）。务必使用**临时文件 + `os.replace` 原子替换**写入：

```json
{
  "proposals": [
    {
      "id": "prop_01_topic",
      "summary": "归组：核心主题一 (p1–p4)",
      "created_at": "2026-12-08 15:40:00",
      "op": {
        "op": "create_topic_and_group",
        "parent_id": "t_root",
        "title": "核心主题一",
        "node_ids": ["p_0", "p_1", "p_2", "p_3"]
      }
    },
    {
      "id": "prop_02_link",
      "summary": "跨枝连线：理论推导与数值验证关联",
      "created_at": "2026-12-08 15:40:00",
      "op": {
        "op": "add_link",
        "from": "p_1",
        "to": "p_8",
        "label": "数值验证"
      }
    }
  ]
}
```

支持的 4 种 `op`：
- `create_topic_and_group`: `{ "op": "create_topic_and_group", "parent_id": "t_root", "title": "...", "node_ids": ["p_0", ...] }`（建议挂在已有节点下以保证任意顺序采纳均成功）
- `move_nodes`: `{ "op": "move_nodes", "target_parent_id": "t_1", "node_ids": ["p_5"] }`
- `add_link`: `{ "op": "add_link", "from": "p_1", "to": "p_8", "label": "..." }`
- `rename_topic`: `{ "op": "rename_topic", "node_id": "t_1", "new_title": "..." }`
