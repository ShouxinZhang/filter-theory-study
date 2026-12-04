module

public import FilterFormalization.ETPF.SamplingModel

/-! 随机环境包含同一个冻结观测下的粒子、权重和耦合。下标 n 对应 N=n+1 个粒子。 -/

@[expose] public section
noncomputable section
namespace FilterFormalization.ETPF
open Filter MeasureTheory
open scoped ENNReal Topology BoundedContinuousFunction BigOperators

structure ParticleEnvironment (Ω E : Type*) [MeasurableSpace Ω] [MeasurableSpace E] (n : ℕ) where
  pos : Ω → Fin (n+1) → E
  weight : Ω → Fin (n+1) → ℝ
  plan : Ω → Fin (n+1) → Fin (n+1) → ℝ
  pos_meas : ∀ i, Measurable (fun ω ↦ pos ω i)
  weight_meas : ∀ i, Measurable (fun ω ↦ weight ω i)
  plan_meas : ∀ i j, Measurable (fun ω ↦ plan ω i j)
  valid : ∀ ω, IsCoupling (weight ω) (fun _ ↦ (Fintype.card (Fin (n+1)) : ℝ)⁻¹) (plan ω)

variable {Ω E : Type*} [MeasurableSpace Ω] [MeasurableSpace E] [TopologicalSpace E]

/-- 环境分布下，加权输入粒子的检验均值偏离目标 z 的概率。 -/
def inputTail {n : ℕ} (μ : Measure Ω) (e : ParticleEnvironment Ω E n) (h : E →ᵇ ℝ)
    (z δ : ℝ) : ℝ≥0∞ := μ {ω | δ ≤ |weightedTest (e.weight ω) (h ∘ e.pos ω) - z|}

/-- 对环境概率积分列积律的条件事件概率，得到输出的无条件尾概率。 -/
def outputTail {n : ℕ} (μ : Measure Ω) (e : ParticleEnvironment Ω E n) (h : E →ᵇ ℝ)
    (z δ : ℝ) : ℝ≥0∞ := ∫⁻ ω, ENNReal.ofReal (∑ s : Fin (n+1) → Fin (n+1),
      if δ ≤ |drawAverage (h ∘ e.pos ω) s - z| then drawMass (e.plan ω) s else 0) ∂μ

/-- 弱依概率收敛按每个有界连续检验函数表述；目标 ν 为固定观测后的后验。 -/
def TestwiseConsistency (μ : Measure Ω) (ν : Measure E) (env : ∀ n, ParticleEnvironment Ω E n) : Prop :=
  (∀ (h : E →ᵇ ℝ) (δ : ℝ), 0 < δ →
    Tendsto (fun n ↦ inputTail μ (env n) h (∫ x, h x ∂ν) δ) atTop (𝓝 0)) →
  ∀ (h : E →ᵇ ℝ) (δ : ℝ), 0 < δ →
    Tendsto (fun n ↦ outputTail μ (env n) h (∫ x, h x ∂ν) δ) atTop (𝓝 0)

end FilterFormalization.ETPF
