# 形式化 (`FilterFormalization`)

本模块用于仓库中滤波理论（非线性滤波、贝叶斯推前/拉回与核复合、最优输运滤波等）相关定义与定理的 Lean 4 形式化验证。

## 环境与依赖

- **Toolchain**: `leanprover/lean4:v4.36.0-rc2`（见 [`lean-toolchain`](lean-toolchain)）
- **数学库**: `mathlib4` `v4.36.0-rc2`（由 Lake 管理，源码与预编译缓存位于 `.lake/packages/mathlib`，可直接本地检索如 `Mathlib/Probability/Kernel/Posterior.lean`）
- **MCP 服务**: `lean-lsp-mcp`（通过 `uvx lean-lsp-mcp` 启动，已接入本机 Antigravity MCP 配置）

## 模块结构

- [`FilterFormalization/Model.lean`](FilterFormalization/Model.lean)：一般非线性状态空间模型（式 `cw:eq:1`），机制转移核 `mechKernel`，联合历史 `hist`，以及历史与当前噪声的独立性
- [`FilterFormalization/Memorylessness.lean`](FilterFormalization/Memorylessness.lean)：无记忆性引理（引理 `cw:lem:markov`）。先对抽象机制 $Z=g(\pi(W),N)$ 证明条件分布核形式与条件密度形式，再用于状态方程与观测方程

- [`FilterFormalization/Impoverishment.lean`](FilterFormalization/Impoverishment.lean)：零过程噪声下的粒子贫化（定理 `cw:thm:bpf-impoverishment`）。以离散概率分布刻画「确定性预测，加权，多项重采样」的粒子组演化，证明互异粒子数期望的上下界与极限

主要定理：`state_memoryless`，`state_memoryless_density`，`obs_memoryless`，`obs_memoryless_density`；`ZeroNoiseBPF.one_le_expect_distinct`，`ZeroNoiseBPF.expect_distinct_le`，`ZeroNoiseBPF.tendsto_expect_distinct`。

## ETPF 的命题与证明

[Statement.lean](FilterFormalization/ETPF/Statement.lean) 集中给出论文命题的假设和结论，[Solution.lean](FilterFormalization/ETPF/Solution.lean) 提供对应定理，[Proofs/](FilterFormalization/ETPF/Proofs/) 包含推导。行边际是更新后的粒子权重，列边际是输出质量。列重心只对正质量列作几何断言。

| 公开定理（`FilterFormalization.ETPF.Solution`） | 数学内容 |
| --- | --- |
| `geometry`、`singlePoint` | 任意有限可行耦合保持质心，输出位于凸包内，关于任意中心的二阶矩收缩。正质量集中于单点时，每个正质量列均落在该点。 |
| `optimizer`、`entropyCollapse` | 有限实成本、固定概率边际和正则强度 $ε>0$ 下，正则化目标有唯一极小解。耦合集的紧致性给出存在性，熵的严格极小性给出 $ε→+∞$ 时的乘积耦合极限及各正质量列的质心极限。 |
| `twoPointFailure` | 两处各占一半的经验先验更新到目标质量 $(0.9,0.1)$ 时，按列取重心可能破坏一致性。反例覆盖一切正偶数粒子规模和任意正的正则强度序列，构造了区分输出和后验的有界连续函数。 |
| `conditionalSampling`、`samplingConsistency` | 给定粒子环境，独立按各列概率抽样，输出检验均值具有正确的条件期望，条件方差至多为检验函数界的平方除以粒子数。在固定观测和可测随机环境下，输入加权经验测度对目标后验的逐检验函数依概率收敛传到等权抽样输出。 |

在本目录运行以下命令可检查完整模块并查看主要定理使用的公理。

```bash
lake build FilterFormalization.ETPF.Solution
lake env lean --stdin <<'LEAN'
import FilterFormalization.ETPF.Solution
open FilterFormalization.ETPF.Solution
#print axioms geometry
#print axioms singlePoint
#print axioms optimizer
#print axioms entropyCollapse
#print axioms twoPointFailure
#print axioms conditionalSampling
#print axioms samplingConsistency
LEAN
```

## 常用命令

在 `形式化/` 目录下执行：

```bash
# 拉取 mathlib 预编译缓存（切分支或更新依赖后执行，切勿裸编译 mathlib）
lake exe cache get

# 构建当前形式化工程
lake build
```

## MCP 配置参考

本机 Antigravity 配置（`~/.gemini/config/mcp_config.json` 与 `~/.gemini/antigravity/mcp_config.json`）已注册 `lean-lsp` 服务：

```json
{
  "lean-lsp": {
    "command": "/home/wudizhe001/.local/bin/uvx",
    "args": [
      "lean-lsp-mcp",
      "--lean-project-path",
      "/home/wudizhe001/Documents/GitHub/filter-theory-study/形式化"
    ],
    "env": {
      "LEAN_PROJECT_PATH": "/home/wudizhe001/Documents/GitHub/filter-theory-study/形式化",
      "PATH": "/home/wudizhe001/.elan/bin:/home/wudizhe001/.local/bin:/usr/local/bin:/usr/bin:/bin"
    }
  }
}
```
