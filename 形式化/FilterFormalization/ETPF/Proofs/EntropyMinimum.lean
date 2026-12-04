module

public import FilterFormalization.ETPF.Basic

/-! 在固定边际的有限耦合上，乘积耦合唯一极小化负熵。
在正质量处使用 x log x 的支撑线；零边际强制相应单元的质量为零。 -/

@[expose] public section
namespace FilterFormalization.ETPF
open Finset
open scoped BigOperators
variable {I J : Type*} [Fintype I] [Fintype J]
variable {w : I → ℝ} {b : J → ℝ} {P : I → J → ℝ}

theorem productPlan_feasible (hw : IsProbability w) (hb : IsProbability b) :
    IsCoupling w b (productPlan w b) := by
  refine ⟨fun i j ↦ mul_nonneg (hw.1 i) (hb.1 j), ?_, ?_⟩
  · intro i
    simp [productPlan, ← Finset.mul_sum, hb.2]
  · intro j
    simp [productPlan, ← Finset.sum_mul, hw.2]

/-- Strictness of the supporting-line bound at a positive reference mass. -/
private lemma tangent_strict {x q : ℝ} (hx : 0 ≤ x) (hq : 0 < q) (hne : x ≠ q) :
    q * Real.log q + (x-q)*(1 + Real.log q) < x * Real.log x := by
  by_cases hz : x = 0
  · subst x
    simp only [zero_sub, zero_mul]
    linarith only [hq]
  have hratio : x / q ≠ 1 := fun h ↦ hne ((div_eq_one_iff_eq hq.ne').mp h)
  have h := mul_lt_mul_of_pos_right (Real.self_sub_one_lt_mul_log (div_nonneg hx hq.le) hratio) hq
  rw [Real.log_div hz hq.ne'] at h
  field_simp [hq.ne'] at h
  nlinarith

/-- The sum of any row potential plus column potential is fixed by the marginals. -/
private lemma potential_sum (hP : IsCoupling w b P) (a : I → ℝ) (d : J → ℝ) :
    ∑ i, ∑ j, P i j * (a i + d j) = (∑ i, w i * a i) + ∑ j, b j * d j := by
  simp_rw [mul_add, Finset.sum_add_distrib]
  congr 1
  · simp_rw [← Finset.sum_mul, hP.row]
  · rw [Finset.sum_comm]
    simp_rw [← Finset.sum_mul, hP.col]

theorem entropy_unique_min (hw : IsProbability w) (hb : IsProbability b)
    (hP : IsCoupling w b P) (hne : P ≠ productPlan w b) :
    negEntropy (productPlan w b) < negEntropy P := by
  classical
  let Q := productPlan w b
  let a := fun i ↦ 1 + Real.log (w i)
  let d := fun j ↦ Real.log (b j)
  let L := fun i j ↦ Q i j * Real.log (Q i j) +
    (P i j * (a i + d j) - Q i j * (a i + d j))
  have hQ : IsCoupling w b Q := productPlan_feasible hw hb
  have hstrict (i : I) (j : J) (h : P i j ≠ Q i j) :
      L i j < P i j * Real.log (P i j) := by
    have hr : P i j ≤ w i := hP.row i ▸ Finset.single_le_sum (fun k _ ↦ hP.nonneg i k) (mem_univ j)
    have hc : P i j ≤ b j := hP.col j ▸ Finset.single_le_sum (fun k _ ↦ hP.nonneg k j) (mem_univ i)
    have hw0 : w i ≠ 0 := by
      intro he
      apply h
      simp [Q, productPlan, he, le_antisymm (hr.trans he.le) (hP.nonneg i j)]
    have hb0 : b j ≠ 0 := by
      intro he
      apply h
      simp [Q, productPlan, he, le_antisymm (hc.trans he.le) (hP.nonneg i j)]
    have hq : 0 < Q i j := mul_pos (lt_of_le_of_ne (hw.1 i) (Ne.symm hw0))
                                       (lt_of_le_of_ne (hb.1 j) (Ne.symm hb0))
    have ht := tangent_strict (hP.nonneg i j) hq h
    have logQ : Real.log (Q i j) = Real.log (w i) + Real.log (b j) := Real.log_mul hw0 hb0
    dsimp only [L, a, d]
    rw [logQ] at ht ⊢
    linarith only [ht]
  have hle (i : I) (j : J) : L i j ≤ P i j * Real.log (P i j) := by
    by_cases h : P i j = Q i j
    · simp [L, h]
    · exact (hstrict i j h).le
  obtain ⟨i₀, j₀, hd⟩ : ∃ i j, P i j ≠ Q i j := by
    by_contra! hc
    exact hne (funext fun i ↦ funext (hc i))
  have hs : (∑ i, ∑ j, L i j) < ∑ i, ∑ j, P i j * Real.log (P i j) :=
    Finset.sum_lt_sum (fun i _ ↦ Finset.sum_le_sum fun j _ ↦ hle i j)
      ⟨i₀, mem_univ _, Finset.sum_lt_sum (fun j _ ↦ hle i₀ j) ⟨j₀, mem_univ _, hstrict _ _ hd⟩⟩
  dsimp only [L] at hs
  simp_rw [Finset.sum_add_distrib, Finset.sum_sub_distrib] at hs
  rw [potential_sum hP a d, potential_sum hQ a d, sub_self, add_zero] at hs
  exact hs

end FilterFormalization.ETPF
