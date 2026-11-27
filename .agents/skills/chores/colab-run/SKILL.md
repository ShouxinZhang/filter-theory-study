---
name: colab-run
description: 面向 Google Colab 远程 GPU/TPU 实验的全自动 bash 运维子技能：默认以 colab --auth adc 完成开机、上传、后台执行、孤儿会话接管与停机闭环，配合 gdrive 流式同步断点至 Google Drive（本机零残留）应对 12-24h 回收，并以 colab-mcp 作为交互式 Notebook 备选。
---

# colab-run

在 bash 中端到端托管 Google Colab 远程计算任务（优先 `colab --auth adc`，中间断点存 Google Drive、本机零常驻残留，`colab-mcp` 仅作交互式 Notebook 备选）。

## 工具链分工

- **主力（批量与长跑实验）**：`~/.local/bin/colab --auth adc`（`google-colab-cli`，免浏览器交互直通账号，全流程开机、传脚本、后台运行、拉取结果、停机）。
- **云端断点存储（零本机占用）**：`gdrive` CLI 经 `/tmp` 流式 `mutate upload` / `mutate update` 覆盖写入 Google Drive 并即传即删本地临时文件。
- **备选（交互式 Notebook 调参）**：官方 `colab-mcp`（已在 `~/.gemini/config/mcp_config.json` 配置），仅在需要实时操作网页版单元格时启用。

## 速查命令

```bash
C=~/.local/bin/colab
OPS=.agents/skills/chores/colab-run/scripts/colab_ops.py

# 1. 先查身份、算力余额与现存活跃实例（防重复开机计费）
$C --auth adc whoami && $C --auth adc usage && $C --auth adc sessions

# 2. 申请 RTX PRO 6000 (98 GB, --gpu G4，禁止传 --high-mem)
$C --auth adc new -s exp1 --gpu G4

# 3. 若遇 503 但 sessions 已出现 [?] gpu-g4-... 孤儿实例，直接纳管复用
python3 $OPS adopt --session exp1 --match g4

# 4. 巡检 GPU 利用率与后台进程
python3 $OPS status --session exp1 --pids-json /content/logs/pids.json

# 5. 流式备份断点至 Google Drive（覆盖更新，传完即清空 /tmp）
python3 $OPS sync-drive --session exp1 --drive-folder-id <FOLDER_ID> \
  --state-file <STATE.json> --remote-paths /content/runs/a/checkpoint.pt

# 6. VM 满 12-24h 被回收后，向新 VM 恢复断点续训
python3 $OPS restore-drive --session exp1 --state-file <STATE.json>

# 7. 完工拉回轻量结果并立即停机核对余额
python3 $OPS stop --session exp1
```

## 强制铁律

1. **开机前必查 `sessions`**：先确认无闲置 `[?]` 孤儿 GPU，避免重复计费；`G4` 不可附加 `--high-mem`。
2. **断点存 Drive 不落本机**：多 GB 的 `.pt` 断点严禁常驻本机项目目录，一律流式覆盖写 Drive 后即刻删 `/tmp`。
3. **长跑巡检间隔 2 小时**：使用 `schedule` 设 `0 */2 * * *`（兼做巡检与 Drive 同步），避免高频唤醒浪费上下文。
4. **完工必停机**：拉回最终轻量 CSV 与图表后立即 `colab stop` 并复核 `colab usage` 确认活跃实例清零。

## 参考

- [references/playbook.md](references/playbook.md)：GPU 规格映射、503 孤儿接管、Python 3.13 + MuJoCo/EGL 排障、断点容灾与 `colab-mcp` 备选配置细则。
- [scripts/colab_ops.py](scripts/colab_ops.py)：通用孤儿纳管、状态巡检、Drive 零残留流式同步/恢复与停机 CLI。
