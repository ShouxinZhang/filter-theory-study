module

public import FilterFormalization.ETPF.Proofs.EntropyMinimum

/-! 熵正则极限。有限耦合集紧致，目标连续。在乘积耦合的任意开邻域之外，
负熵的最小值与全局最小值有严格间隙；正则强度足够大时该间隙支配运输成本。 -/

@[expose] public section

open Set Filter Topology Finset
open scoped BigOperators
namespace FilterFormalization.ETPF

variable {I J : Type*} [Fintype I] [Fintype J]
variable {w : I → ℝ} {b : J → ℝ}

private theorem closed_couplings :
    IsClosed {P : I → J → ℝ | IsCoupling w b P} := by
  have hset : {P : I → J → ℝ | IsCoupling w b P} =
    {P | (∀ i j, 0 ≤ P i j) ∧ (∀ i, ∑ j, P i j = w i) ∧ (∀ j, ∑ i, P i j = b j)} := by
    ext P
    exact ⟨fun h ↦ ⟨h.nonneg, h.row, h.col⟩, fun ⟨hn, hr, hc⟩ ↦ ⟨hn, hr, hc⟩⟩
  rw [hset]
  apply IsClosed.and
  · simp only [ofPred_forall]
    exact isClosed_iInter fun i ↦ isClosed_iInter fun j ↦ isClosed_le continuous_const (by fun_prop)
  apply IsClosed.and
  · simp only [ofPred_forall]
    exact isClosed_iInter fun i ↦ isClosed_eq (by fun_prop) continuous_const
  · simp only [ofPred_forall]
    exact isClosed_iInter fun j ↦ isClosed_eq (by fun_prop) continuous_const

private theorem compact_couplings (hw : IsProbability w) :
    IsCompact {P : I → J → ℝ | IsCoupling w b P} := by
  classical
  apply (isCompact_Icc (a := fun (_ : I) (_ : J) ↦ (0:ℝ)) (b := fun _ _ ↦ (1:ℝ))).of_isClosed_subset closed_couplings
  intro P (h : IsCoupling w b P)
  refine ⟨h.nonneg, fun i j ↦ ?_⟩
  calc P i j ≤ ∑ k, P i k := Finset.single_le_sum (fun k _ ↦ h.nonneg i k) (mem_univ j)
       _ = w i := h.row i
       _ ≤ ∑ k, w k := Finset.single_le_sum (fun k _ ↦ hw.1 k) (mem_univ i)
       _ = 1 := hw.2

private theorem continuous_negEntropy : Continuous (negEntropy (I := I) (J := J)) := by
  unfold negEntropy
  fun_prop (disch := assumption) [Real.continuous_mul_log]

private theorem continuous_transportCost (C : I → J → ℝ) : Continuous (transportCost C) := by
  unfold transportCost
  fun_prop

/-- 连续的有限维熵正则目标在运输多面体上取得最小值。 -/
theorem exists_optimal_plan (C : I → J → ℝ) (ε : ℝ) (hw : IsProbability w) (hb : IsProbability b) :
    ∃ P, IsOptimal ε C w b P := by
  have hobj : Continuous (objective ε C) :=
    (continuous_transportCost C).add (continuous_const.mul continuous_negEntropy)
  obtain ⟨P, hP, hmin⟩ := (compact_couplings (b := b) hw).exists_isMinOn
    ⟨productPlan w b, productPlan_feasible hw hb⟩ hobj.continuousOn
  exact ⟨P, hP, isMinOn_iff.mp hmin⟩

/-- 将严格熵最小性与变分估计分开，以显式的负熵间隙控制任意最优解的极限。 -/
theorem optimal_plan_limit (C : I → J → ℝ) (hw : IsProbability w) (hb : IsProbability b)
    (P : ℝ → I → J → ℝ) (hopt : ∀ ε > 0, IsOptimal ε C w b (P ε)) :
    Tendsto P atTop (𝓝 (productPlan w b)) := by
  have gap := fun Q (hQ : IsCoupling w b Q) (hne : Q ≠ productPlan w b) ↦ entropy_unique_min hw hb hQ hne
  let S := {Q : I → J → ℝ | IsCoupling w b Q}
  have hS : IsCompact S := compact_couplings hw
  have href : productPlan w b ∈ S := productPlan_feasible hw hb
  obtain ⟨L, _, hL⟩ := hS.exists_isMinOn ⟨_, href⟩ (continuous_transportCost C).continuousOn
  apply tendsto_nhds.mpr
  intro U hU hmem
  by_cases hnon : (S \ U).Nonempty
  · obtain ⟨A, ⟨hA, hAU⟩, hmin⟩ :=
      (hS.diff hU).exists_isMinOn hnon continuous_negEntropy.continuousOn
    have hdiff := gap A hA (fun h ↦ hAU (h ▸ hmem))
    filter_upwards [eventually_gt_atTop (0 : ℝ),
      eventually_gt_atTop ((transportCost C (productPlan w b) - transportCost C L) /
        (negEntropy A - negEntropy (productPlan w b)))] with ε hε hlarge
    change P ε ∈ U
    by_contra hout
    obtain ⟨hc, hcompare⟩ := hopt ε hε
    have hcmin := isMinOn_iff.mp hL (P ε) hc
    have hemin := isMinOn_iff.mp hmin (P ε) ⟨hc, hout⟩
    have hl := (div_lt_iff₀ (sub_pos.mpr hdiff)).mp hlarge
    have hscale := mul_le_mul_of_nonneg_left hemin hε.le
    have ho := hcompare _ href
    unfold objective at ho
    linarith only [hl, hcmin, hscale, ho]
  · filter_upwards [eventually_gt_atTop (0 : ℝ)] with ε hε
    change P ε ∈ U
    exact by_contra fun hout ↦ hnon ⟨P ε, (hopt ε hε).1, hout⟩

omit [Fintype J] in
/-- 逐列重心是连续线性求和，乘积耦合的每个正质量列均给出加权质心。 -/
theorem barycenter_limit_of_plan_limit {E : Type*} [NormedAddCommGroup E] [NormedSpace ℝ E]
    (x : I → E) (P : ℝ → I → J → ℝ) (hP : Tendsto P atTop (𝓝 (productPlan w b)))
    (j : J) (hbj : 0 < b j) :
    Tendsto (fun ε ↦ barycenter x b (P ε) j) atTop (𝓝 (∑ i, w i • x i)) := by
  have hmap : Continuous (fun Q : I → J → ℝ ↦ barycenter x b Q j) := by
    unfold barycenter
    fun_prop
  have hprod : barycenter x b (productPlan w b) j = ∑ i, w i • x i := by
    simp [barycenter, productPlan, hbj.ne']
  simpa only [Function.comp_def, hprod] using (hmap.tendsto _).comp hP

end FilterFormalization.ETPF
