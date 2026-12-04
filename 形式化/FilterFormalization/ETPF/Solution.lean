module

public import FilterFormalization.ETPF.Statement
public import FilterFormalization.ETPF.Proofs.Counterexample
public import FilterFormalization.ETPF.Proofs.Consistency
public import FilterFormalization.ETPF.Proofs.Geometry
public import FilterFormalization.ETPF.Proofs.OptimalUnique
public import FilterFormalization.ETPF.Proofs.EntropyLimit

/-! # 公开证明入口
各定理与 Statement 中的论文陈述逐一对应。 -/

@[expose] public section
noncomputable section
namespace FilterFormalization.ETPF.Solution
variable {I J E : Type*} [Fintype I] [Fintype J]

theorem geometry [NormedAddCommGroup E] [NormedSpace ℝ E] (x : I → E)
    (w : I → ℝ) (b : J → ℝ) (P : I → J → ℝ) : Statement.Geometry x w b P := by
  intro hP hb
  exact ⟨fun j ↦ barycenter_mem_convexHull hP x j (hb j), barycenter_preserves_mean hP x hb,
    fun c ↦ barycenter_second_moment_le hP x c hb⟩

theorem singlePoint [AddCommGroup E] [Module ℝ E] (x : I → E) (c : E)
    (w : I → ℝ) (b : J → ℝ) (P : I → J → ℝ) : Statement.SinglePoint x c w b P :=
  fun hP hx ↦ barycenter_of_single_support hP x c hx

theorem optimizer (C : I → J → ℝ) (w : I → ℝ) (b : J → ℝ) : Statement.Optimizer C w b := by
  intro hw hb ε hε
  obtain ⟨P, hP⟩ := exists_optimal_plan C ε hw hb
  exact ⟨P, hP, fun Q hQ ↦ optimal_unique hε hQ hP⟩

theorem entropyCollapse [NormedAddCommGroup E] [NormedSpace ℝ E] (x : I → E)
    (C : I → J → ℝ) (w : I → ℝ) (b : J → ℝ) : Statement.EntropyCollapse x C w b := by
  intro hw hb P hopt
  have h := optimal_plan_limit C hw hb P hopt
  exact ⟨h, barycenter_limit_of_plan_limit x P h⟩

theorem twoPointFailure : Statement.TwoPointFailure := by
  intro ε hε
  choose P hP using fun n ↦ TwoPoint.exists_plan n (ε n)
  exact ⟨⟨P, hP⟩, fun Q hQ ↦ TwoPoint.not_weakly_consistent ε Q hε hQ⟩

theorem conditionalSampling [Nonempty J] (w : I → ℝ) (P : I → J → ℝ) :
    Statement.ConditionalSampling w P := by
  intro hP
  exact ⟨drawMass_probability hP, drawAverage_mean hP, fun h _ hh ↦ drawAverage_variance_le hP h hh⟩

open MeasureTheory in
theorem samplingConsistency {Ω : Type*} [MeasurableSpace Ω] [MeasurableSpace E] [TopologicalSpace E]
    [OpensMeasurableSpace E] (μ : Measure Ω) [IsProbabilityMeasure μ]
    (ν : Measure E) [IsProbabilityMeasure ν] (env : ∀ n, ParticleEnvironment Ω E n) :
    Statement.SamplingConsistency μ ν env := testwise_consistency μ ν env

end FilterFormalization.ETPF.Solution
