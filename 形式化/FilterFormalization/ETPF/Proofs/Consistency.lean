module

public import FilterFormalization.ETPF.ConsistencyModel
public import FilterFormalization.ETPF.Proofs.Sampling

/-! 在可测的随机粒子环境中，把精确的条件抽样律对环境概率积分。 -/
@[expose] public section
noncomputable section
namespace FilterFormalization.ETPF
open Filter Finset MeasureTheory
open scoped ENNReal Topology BoundedContinuousFunction BigOperators

variable {Ω E : Type*} [MeasurableSpace Ω] [MeasurableSpace E] [TopologicalSpace E]
  [OpensMeasurableSpace E] {n : ℕ}

/-- 所有环境下，抽样输出偏离目标的条件概率都是可测函数。 -/
theorem conditionalTail_measurable (e : ParticleEnvironment Ω E n) (h : E →ᵇ ℝ) (z δ : ℝ) :
    Measurable (fun ω ↦ ENNReal.ofReal (∑ s : Fin (n+1) → Fin (n+1),
      if δ ≤ |drawAverage (h ∘ e.pos ω) s - z| then drawMass (e.plan ω) s else 0)) := by
  apply Measurable.ennreal_ofReal
  apply Finset.measurable_sum
  intro s _
  have ha : Measurable (fun ω ↦ drawAverage (h ∘ e.pos ω) s) := by
    exact (Finset.measurable_sum _ (fun j _ ↦ h.continuous.measurable.comp (e.pos_meas (s j)))).div_const _
  have hm : Measurable (fun ω ↦ drawMass (e.plan ω) s) :=
    Finset.measurable_prod _ (fun j _ ↦ measurable_const.mul (e.plan_meas (s j) j))
  exact Measurable.ite (measurableSet_le measurable_const (ha.sub_const z).abs) hm measurable_const

/-- 驱动环境中的坏事件和独立列抽样的切比雪夫尾界分别贡献一项。 -/
theorem outputTail_le (μ : Measure Ω) [IsProbabilityMeasure μ] (e : ParticleEnvironment Ω E n)
    (h : E →ᵇ ℝ) (z : ℝ) {δ : ℝ} (hδ : 0 < δ) :
    outputTail μ e h z δ ≤ inputTail μ e h z (δ/2) +
      ENNReal.ofReal (‖h‖^2 / (n+1 : ℝ) / (δ/2)^2) := by
  classical
  let bad := {ω | δ/2 ≤ |weightedTest (e.weight ω) (h ∘ e.pos ω) - z|}
  let c := ‖h‖^2 / (n+1 : ℝ) / (δ/2)^2
  have hmBad : MeasurableSet bad := by
    have hw : Measurable (fun ω ↦ weightedTest (e.weight ω) (h ∘ e.pos ω)) :=
      Finset.measurable_sum _ (fun i _ ↦ (e.weight_meas i).mul (h.continuous.measurable.comp (e.pos_meas i)))
    exact measurableSet_le measurable_const (hw.sub_const z).abs
  change _ ≤ μ bad + ENNReal.ofReal c
  calc
    _ ≤ ∫⁻ ω, bad.indicator (1 : Ω → ℝ≥0∞) ω + ENNReal.ofReal c ∂μ := by
      unfold outputTail
      apply lintegral_mono
      intro ω
      let hω := h ∘ e.pos ω
      have hnonneg := (drawMass_probability (e.valid ω)).1
      change ENNReal.ofReal (∑ s : Fin (n+1) → Fin (n+1),
        if δ ≤ |drawAverage hω s - z| then drawMass (e.plan ω) s else 0) ≤
        bad.indicator (1 : Ω → ℝ≥0∞) ω + ENNReal.ofReal c
      by_cases hbad : ω ∈ bad
      · rw [Set.indicator_of_mem hbad]
        have hs : (∑ s : Fin (n+1) → Fin (n+1),
              if δ ≤ |drawAverage hω s-z| then drawMass (e.plan ω) s else 0) ≤ 1 := by
          calc
            _ ≤ ∑ s : Fin (n+1) → Fin (n+1), drawMass (e.plan ω) s :=
              Finset.sum_le_sum fun s _ ↦ by split <;> simp_all
            _ = 1 := by
              convert (drawMass_probability (e.valid ω)).2 using 2
              ext; simp
        exact (ENNReal.ofReal_le_ofReal hs).trans (by simp)
      · rw [Set.indicator_of_notMem hbad, zero_add]
        apply ENNReal.ofReal_le_ofReal
        have hw : |weightedTest (e.weight ω) hω - z| < δ/2 := lt_of_not_ge hbad
        have ht := drawAverage_tail_le (e.valid ω) hω
          (M := ‖h‖) (fun i ↦ h.norm_coe_le_norm (e.pos ω i)) (half_pos hδ)
        have ht' : (∑ s : Fin (n+1) → Fin (n+1),
            if δ/2 ≤ |drawAverage hω s - weightedTest (e.weight ω) hω|
            then drawMass (e.plan ω) s else 0) ≤ c := by
          convert ht using 2
          · ext; simp
          · simp
        apply le_trans _ ht'
        apply Finset.sum_le_sum
        intro s _
        by_cases hs : δ ≤ |drawAverage hω s - z|
        · have he : δ/2 ≤ |drawAverage hω s - weightedTest (e.weight ω) hω| := by
            linarith [abs_sub_le (drawAverage hω s) (weightedTest (e.weight ω) hω) z]
          simp only [ite_eq_left hs, ite_eq_left he, le_refl]
        · rw [ite_eq_right hs]
          split <;> simp_all
    _ = _ := by rw [lintegral_add_right _ measurable_const, lintegral_indicator_one hmBad]; simp

/-- 加权输入已对目标后验依概率弱收敛时，按列随机抽样产生的等权输出保留该一致性。 -/
theorem testwise_consistency (μ : Measure Ω) [IsProbabilityMeasure μ] (ν : Measure E)
    [IsProbabilityMeasure ν] (env : ∀ n, ParticleEnvironment Ω E n) :
    TestwiseConsistency μ ν env := by
  intro hw h δ hδ
  let z := ∫ x, h x ∂ν
  have hr : Tendsto (fun n : ℕ ↦ ‖h‖^2 / (n+1 : ℝ) / (δ/2)^2) atTop (𝓝 0) := by
    simpa [div_eq_mul_inv] using
      ((tendsto_const_nhds (x := ‖h‖^2)).mul tendsto_one_div_add_atTop_nhds_zero_nat).div_const ((δ/2)^2)
  have hc := ENNReal.continuous_ofReal.continuousAt.tendsto.comp hr
  have hu := (hw h (δ/2) (half_pos hδ)).add hc
  apply tendsto_of_tendsto_of_tendsto_of_le_of_le tendsto_const_nhds
    (by simpa [Function.comp_def] using hu) (fun _ ↦ bot_le)
  exact fun n ↦ outputTail_le μ (env n) h z hδ

end FilterFormalization.ETPF
