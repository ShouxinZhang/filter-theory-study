module

public import FilterFormalization.ETPF.ConsistencyModel
public import FilterFormalization.ETPF.TwoPointModel

/-! # ETPF 的公开命题
本文件仅依赖数学对象的定义。证明入口为 `Solution.lean`。
列质量 b 在几何命题中可取任意正值，抽样命题使用论文中的等权列。 -/

@[expose] public section
noncomputable section
namespace FilterFormalization.ETPF.Statement
open Filter MeasureTheory
open scoped Classical Topology BigOperators BoundedContinuousFunction

variable {I J E : Type*} [Fintype I] [Fintype J]

/-- A1：列重心在凸包内，保持质心；关于任意中心的二阶矩收缩。 -/
def Geometry [NormedAddCommGroup E] [NormedSpace ℝ E] (x : I → E)
    (w : I → ℝ) (b : J → ℝ) (P : I → J → ℝ) : Prop :=
  IsCoupling w b P → (∀ j, 0 < b j) →
    (∀ j, barycenter x b P j ∈ convexHull ℝ (Set.range x)) ∧
    (∑ j, b j • barycenter x b P j = ∑ i, w i • x i) ∧
    (∀ c : E, ∑ j, b j * ‖barycenter x b P j - c‖ ^ 2 ≤ ∑ i, w i * ‖x i - c‖ ^ 2)

/-- A2：正权重仅落在一点时，任一可行耦合的正质量列都落在同一点。 -/
def SinglePoint [AddCommGroup E] [Module ℝ E] (x : I → E) (c : E)
    (w : I → ℝ) (b : J → ℝ) (P : I → J → ℝ) : Prop :=
  IsCoupling w b P → (∀ i, 0 < w i → x i = c) → ∀ j, 0 < b j → barycenter x b P j = c

/-- A3：有限成本下，任意正正则强度有唯一最优耦合。 -/
def Optimizer (C : I → J → ℝ) (w : I → ℝ) (b : J → ℝ) : Prop :=
  IsProbability w → IsProbability b → ∀ ε > 0, ∃! P, IsOptimal ε C w b P

/-- A4：固定边际与成本，正则强度趋于无穷时，最优耦合趋于乘积，
每个正质量列趋于加权质心。源边际允许含零权重。 -/
def EntropyCollapse [NormedAddCommGroup E] [NormedSpace ℝ E] (x : I → E)
    (C : I → J → ℝ) (w : I → ℝ) (b : J → ℝ) : Prop :=
  IsProbability w → IsProbability b → ∀ P : ℝ → I → J → ℝ,
    (∀ ε > 0, IsOptimal ε C w b (P ε)) →
    Tendsto P atTop (𝓝 (productPlan w b)) ∧
    ∀ j, 0 < b j → Tendsto (fun ε ↦ barycenter x b (P ε) j) atTop (𝓝 (∑ i, w i • x i))

/-- A 的界限：即使每个偶数规模都取精确最优耦合，且 ε 可随规模趋零，
两点先验的重心更新也无法弱收敛到质量 (0.9, 0.1) 的后验。 -/
def TwoPointFailure : Prop :=
  ∀ ε : ℕ → ℝ, (∀ n, 0 < ε n) →
    (∃ P : (n : ℕ) → TwoPoint.Slot n → TwoPoint.Slot n → ℝ,
      ∀ n, IsOptimal (ε n) (TwoPoint.cost n) (TwoPoint.posterior n) (TwoPoint.prior n) (P n)) ∧
    ∀ P : (n : ℕ) → TwoPoint.Slot n → TwoPoint.Slot n → ℝ,
      (∀ n, IsOptimal (ε n) (TwoPoint.cost n) (TwoPoint.posterior n) (TwoPoint.prior n) (P n)) →
      ¬ ∀ h : ℝ →ᵇ ℝ, Tendsto (fun n ↦ ∑ j, TwoPoint.prior n j *
        h (barycenter TwoPoint.pos (TwoPoint.prior n) (P n) j)) atTop
        (𝓝 ((9/10 : ℝ) * h 0 + (1/10 : ℝ) * h 1))

/-- B1：给定环境后，按列乘积律独立抽样得到概率分布、精确均值和条件方差上界。
这里的 h 是检验函数在源粒子上的取值，所以允许不同下标代表同一点。 -/
def ConditionalSampling [Nonempty J] (w : I → ℝ) (P : I → J → ℝ) : Prop :=
  IsCoupling w (fun _ : J ↦ (Fintype.card J : ℝ)⁻¹) P →
    IsProbability (drawMass P) ∧
    (∀ h : I → ℝ, ∑ s, drawMass P s * drawAverage h s = weightedTest w h) ∧
    (∀ (h : I → ℝ) (M : ℝ), (∀ i, |h i| ≤ M) →
      ∑ s, drawMass P s * (drawAverage h s - weightedTest w h)^2 ≤ M^2 / (Fintype.card J : ℝ))

/-- B2：对固定观测后的目标概率测度，任意可测的随机粒子环境只要其加权输入
逐有界连续检验函数依概率一致，按列抽样的输出即有同一性质。 -/
def SamplingConsistency {Ω : Type*} [MeasurableSpace Ω] [MeasurableSpace E] [TopologicalSpace E]
    [OpensMeasurableSpace E] (μ : Measure Ω) [IsProbabilityMeasure μ]
    (ν : Measure E) [IsProbabilityMeasure ν] (env : ∀ n, ParticleEnvironment Ω E n) : Prop :=
  TestwiseConsistency μ ν env

end FilterFormalization.ETPF.Statement
