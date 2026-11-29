# Colab 远程 GPU 运维与排障手册

本手册沉淀自 NVIDIA RTX PRO 6000 Blackwell (G4) 上长时间强化学习复现实验的实操经验，覆盖认证、硬件选型、孤儿实例接管、依赖排障、云端断点容灾与 `colab-mcp` 备选接入。

## 1. 认证与计费基线

- **优先 ADC 免交互认证**：始终带 `--auth adc`（如 `colab --auth adc usage`），直接复用本机已登录的 Google ADC 凭据，无需浏览器 OAuth 回调。
- **开机前双检**：每次启动新实验前依次执行 `colab --auth adc usage` 与 `colab --auth adc sessions`，确认计算单元余额与当前计费速率（`Usage rate`），排查是否有残留的闲置实例。
- **版本升级**：通过 TUNA 镜像可秒升最新版 CLI：`uv tool upgrade --default-index https://pypi.tuna.tsinghua.edu.cn/simple google-colab-cli`。

## 2. GPU 规格与 503 孤儿会话接管

| `--gpu` 参数 | 实际硬件 | 显存 | 注意事项 |
| --- | --- | --- | --- |
| `G4` | NVIDIA RTX PRO 6000 Blackwell Server Edition | ~98 GB | 单一 `Standard` 形态，**禁止传 `--high-mem`**（否则后端报 400）；支持原生 `bfloat16` |
| `H100` | NVIDIA H100 | 80 GB | 高单价，仅需极高 FP8/BF16 吞吐时选用 |
| `A100` | NVIDIA A100 | 40/80 GB | 可按需配 `--high-mem` |
| `L4` / `T4` | NVIDIA L4 / T4 | 24 / 16 GB | 轻量推理或单任务验证 |

**503 孤儿会话排障（高频坑）**：
- `colab new --gpu G4` 在高峰期可能返回 HTTP `503 Service Unavailable`，但 Colab 后端往往已经实际分配了一台正在计费的实例（`colab --auth adc sessions` 会显示 `[?] gpu-g4-s-... | Hardware: G4`）。
- **严禁盲目重试 `colab new`**（会触发重复分配或持续 503）。正确做法是立刻调用 `colab_ops.py adopt --session <name> --match g4`，通过 `colab_cli.common.state` 将该孤儿实例写入 `~/.config/colab-cli/sessions.json` 直接复用。

## 3. Colab 运行环境与依赖排障

- **Python 3.13 下安装 `dm_control`**：Colab 运行时已升级至 Python 3.13，直接 `pip install dm_control` 会因 `labmaze` 缺少 cp313 预编译轮子而构建失败。`dm_control.suite` 实际并不需要 `labmaze`，应分两步安装：
  ```bash
  pip install -q mujoco dm_env glfw pyopengl lxml absl-py protobuf scipy pyparsing tqdm dm-tree imageio matplotlib pandas
  pip install -q --no-deps dm_control
  ```
- **无头 EGL 渲染时序**：`dm_control` 在 `import` 阶段读取环境变量，必须在 `from dm_control import suite` **之前**设置 `os.environ["MUJOCO_GL"] = "egl"` 与 `os.environ["PYOPENGL_PLATFORM"] = "egl"`，否则触发 `mujoco.FatalError: an OpenGL platform library has not been loaded`。
- **PyTorch 自动混合精度**：在 `bfloat16` 硬件（G4 / H100 / A100）上启用 `torch.amp.autocast("cuda", dtype=torch.bfloat16)` 时，必须将 `GradScaler` 的 `enabled` 设为 `False`（仅 `float16` 开启梯度缩放）。
- **后台守护与防闲置断连（核心铁律）**：Colab 判定 VM 闲置的依据是 **Jupyter kernel 活动心跳**，而非后台 detached 进程的 GPU 利用率！若用 `start_new_session=True` 后台运行训练且超过约 20–30 分钟不向 kernel 发送任何 `colab exec` 指令，即使 GPU 满载 90% 也会被 Colab 当作闲置直接回收。正确做法是**在本机挂一个零 LLM 开销的轻量保活守护进程**（每 10 分钟执行一次 `colab --auth adc exec` 读取进度，每 1 小时顺带触发一次 `--sync-drive` 备份断点），主 Agent 对话的定时巡检仍可保持每 2 小时一次以节省上下文。

## 4. 12–24h 回收容灾与 Google Drive 零本机残留同步

Colab 单次 VM 运行时存在 12 至 24 小时回收上限，临时盘 `/content` 在回收后会清空。长于 2 小时的任务必须遵循三段式容灾：

- **为何走 `gdrive` 插件而非 `colab drivemount`**：`colab --auth adc` 默认 ADC scope 不含 Google Drive 读写权限，且 `colab drivemount` 需要人工 TTY 交互授权；无人值守场景统一用本机已登录的 `gdrive` 插件 CLI 做云端桥接。
- **Drive 目录建库与事后清理**：开工前用 `gdrive mutate mkdir "<实验名>"` 与 `gdrive mutate mkdir "checkpoints" --parent <ROOT_ID>` 建目录并记录 `FOLDER_ID`；全部实验彻底完工、轻量结果归档完毕后，用 `gdrive mutate trash <CKPT_FOLDER_ID>` 清理多 GB 的旧 `.pt` 断点释放云盘空间。

1. **原子断点**：训练脚本每隔固定周期先写 `checkpoint.pt.tmp` 再 `os.replace(..., checkpoint.pt)`，启动时检测断点存在则自动恢复模型、优化器与回放池。
2. **Drive 流式覆盖备份（本机 0 常驻占用）**：开工 30 分钟后做首次云端备份，此后每 1 小时由本机保活守护进程调用 `colab_ops.py sync-drive` 逐文件执行：
   `colab download` 到临时目录 `/tmp/colab_drive_sync_*` → 首次 `gdrive mutate upload --parent <CKPT_FOLDER_ID>` 记录 `file_id` 到轻量 `state.json`，后续一律 `gdrive mutate update <file_id>` 原地覆盖（Drive 不堆积副本）→ 单文件传完立即 `unlink()` 并清空临时目录。
3. **断线自动恢复（选择性续跑 + CSV 去重）**：巡检发现 `colab exec` 因 VM 回收失败时，重新 `colab new`（若 G4 持续 503 且任务总显存 `< 40 GB`，优先切 `--gpu A100` 仅 8.16 CU/h 更省算力）分配新机器、安装依赖，先拉回轻量 `metrics.csv` 检查哪些任务已达目标回合；仅对未完结任务调用 `colab_ops.py restore-drive` 推回 GB 级断点续训，并在续训前截断 `metrics.csv` 中 `episode > start_ep` 的重叠行防止曲线折返。
4. **完工收敛与停机**：全部任务完成后，在远程将轻量结果（CSV、配置 JSON、图表 PNG、日志，排除 `.pt`）打成 `results.tar.gz` 拉回本机并同步备份至 Drive，随后立即执行 `colab_ops.py stop --session <name>` 释停机器。

## 5. 定时巡检与子代理盯盘规范

- 长于 2 小时的实验建议派遣独立子代理托管，避免巡检消耗主对话上下文；子代理所有远程查询与保活命令须封装为独立 `.py` 脚本调用，严禁在 `run_command` 中手拼多行嵌套引号的复杂 shell 字符串导致阻塞卡死。
- 本机保活守护进程每 10 分钟向 kernel 发一次轻量心跳，主对话或子代理层巡检按需 20 分钟至 2 小时执行一次即可。

## 6. 备选：官方 `colab-mcp` 交互式 Notebook 接入

仅在需要直接向浏览器打开的 Colab 网页版增删改查单元格时启用官方 `googlecolab/colab-mcp`：

```bash
# 预装二进制至 ~/.local/bin/colab-mcp，避免 uvx 冷启动下载依赖触发 MCP 握手超时
uv tool install --default-index https://pypi.tuna.tsinghua.edu.cn/simple git+https://github.com/googlecolab/colab-mcp
```

在 `~/.gemini/config/mcp_config.json` 中登记 `command: "/home/wudizhe001/.local/bin/colab-mcp"`；注意 `colab-mcp` 不提供切换 GPU 规格的 MCP 工具，网页端默认分配 CPU 运行时，切换 GPU 仍需人工在网页菜单操作，故自动化批量训练优先使用 `colab --auth adc`。
