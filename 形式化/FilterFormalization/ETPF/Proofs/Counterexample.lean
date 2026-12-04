module

public import FilterFormalization.ETPF.TwoPointModel
public import FilterFormalization.ETPF.Proofs.OptimalUnique
public import FilterFormalization.ETPF.Proofs.EntropyLimit

/-! 相同代价的等质量列由最优性的对称性给出相同重心。两点先验
的反例使用完整的偶数粒子组，显式给出区分输出与后验的有界连续函数。 -/

@[expose] public section
namespace FilterFormalization.ETPF

open Finset Filter Topology
open scoped BigOperators BoundedContinuousFunction

section Swap
variable {I J : Type*} [Fintype I] [Fintype J]
variable {ε : ℝ} {C P : I → J → ℝ} {w : I → ℝ} {b : J → ℝ}

/-- 具有相同列边际和代价列的两个目标槽位，在任一正则最优解中具有相同的列。 -/
theorem optimal_equal_columns
    (hε : 0 < ε)
    (hP : IsOptimal ε C w b P) {j k : J}
    (hb : b j = b k) (hc : ∀ i, C i j = C i k) (i : I) : P i j = P i k := by
  classical
  let e := Equiv.swap j k
  have perm (f : J → ℝ) (h : f j = f k) (l : J) : f (e l) = f l := by
    by_cases hj : l = j
    · subst l; simpa [e] using h.symm
    by_cases hk : l = k
    · subst l; simpa [e] using h
    simp [e, Equiv.swap_apply_of_ne_of_ne hj hk]
  let Q : I → J → ℝ := fun a l ↦ P a (e l)
  have hQ : IsCoupling w b Q := {
    nonneg := fun a l ↦ hP.1.nonneg a (e l)
    row := fun a ↦ (Equiv.sum_comp e (P a)).trans (hP.1.row a)
    col := fun l ↦ (hP.1.col (e l)).trans (perm b hb l) }
  have hcost : transportCost C Q = transportCost C P := by
    apply sum_congr rfl
    intro a _
    calc
      ∑ l, C a l * Q a l = ∑ l, C a (e l) * P a (e l) := by
        apply sum_congr rfl
        intro l _
        rw [perm (C a) (hc a) l]
      _ = _ := Equiv.sum_comp e (fun l ↦ C a l * P a l)
  have hent : negEntropy Q = negEntropy P := by
    apply sum_congr rfl
    intro a _
    exact Equiv.sum_comp e (fun l ↦ P a l * Real.log (P a l))
  have heq : objective ε C Q = objective ε C P := by rw [objective, objective, hcost, hent]
  have hu : P = Q := optimal_unique hε hP ⟨hQ, fun R hR ↦ heq ▸ hP.2 R hR⟩
  simpa [Q, e] using congrFun (congrFun hu i) j
end Swap

namespace TwoPoint

/-- 更新前的经验先验恰为等质量二点分布，任意重复数均成立。 -/
theorem prior_test (n : ℕ) (f : ℝ → ℝ) :
    ∑ i, prior n i * f (pos i) = (1/2 : ℝ) * f 0 + (1/2 : ℝ) * f 1 := by
  rw [Fintype.sum_prod_type, Fintype.sum_bool]
  have hn : (0 : ℝ) < n + 1 := by positivity
  simp [prior, pos]
  field_simp
  ring

/-- 行权精确实现后验 (9/10, 1/10)。 -/
theorem posterior_test (n : ℕ) (f : ℝ → ℝ) :
    ∑ i, posterior n i * f (pos i) = (9/10 : ℝ) * f 0 + (1/10 : ℝ) * f 1 := by
  rw [Fintype.sum_prod_type, Fintype.sum_bool]
  have hn : (0 : ℝ) < n + 1 := by positivity
  simp [posterior, pos]
  field_simp
  ring

theorem exists_plan (n : ℕ) (ε : ℝ) :
    ∃ P, IsOptimal ε (cost n) (posterior n) (prior n) P := by
  apply exists_optimal_plan
  · constructor
    · intro i; dsimp [posterior]; split <;> positivity
    · have h := posterior_test n (fun _ ↦ 1)
      norm_num at h
      exact h
  · constructor
    · intro i; dsimp [prior]; positivity
    · have h := prior_test n (fun _ ↦ 1)
      norm_num at h
      exact h

/-- 列分组后，每组占先验的一半；更新前后加权均值均为 1/10，
因此两组重心的非负性使每个输出位置最多为 1/5。 -/
theorem center_le {n : ℕ} {ε : ℝ} {P : Slot n → Slot n → ℝ}
    (hε : 0 < ε)
    (hP : IsOptimal ε (cost n) (posterior n) (prior n) P) (j : Slot n) :
    barycenter pos (prior n) P j ≤ 1 / 5 := by
  have hn : (0 : ℝ) < n + 1 := by positivity
  have hcol (i : Slot n) (a : Fin (n+1)) : P i (j.1, a) = P i j :=
    optimal_equal_columns (j := (j.1,a)) (k := j) hε hP rfl (fun _ ↦ rfl) i
  have hrow (i : Slot n) : ((n : ℝ) + 1) * P i j ≤ posterior n i := by
    have hgroup : ∑ a : Fin (n+1), P i (j.1, a) = ((n : ℝ)+1) * P i j := by
      simp [hcol]
    rw [← hgroup, ← hP.1.row i, Fintype.sum_prod_type, Fintype.sum_bool]
    cases j.1 <;> linarith [sum_nonneg (s := univ) (fun (a : Fin (n+1)) _ ↦ hP.1.nonneg i (true, a)),
      sum_nonneg (s := univ) (fun (a : Fin (n+1)) _ ↦ hP.1.nonneg i (false, a))]
  have hbound (a : Fin (n+1)) : P (true, a) j / prior n j ≤ (1 / 5) / ((n : ℝ) + 1) := by
    have h := hrow (true, a)
    change ((n : ℝ)+1) * P (true, a) j ≤ (1 / 10) / ((n : ℝ)+1) at h
    rw [prior, div_div_eq_mul_div, div_one]
    calc
      _ = 2 * (((n : ℝ)+1) * P (true, a) j) := by ring
      _ ≤ 2 * ((1 / 10) / ((n : ℝ)+1)) := by linarith
      _ = _ := by ring
  rw [barycenter, Fintype.sum_prod_type, Fintype.sum_bool]
  simp only [pos, Bool.false_eq_true, ↓reduceIte, smul_eq_mul, mul_zero, sum_const_zero, add_zero, mul_one]
  calc
    _ ≤ ∑ _a : Fin (n+1), (1 / 5 : ℝ) / ((n : ℝ)+1) := sum_le_sum (fun a _ ↦ hbound a)
    _ = (1 / 5 : ℝ) := by
      simp only [sum_const, card_univ, Fintype.card_fin, nsmul_eq_mul, Nat.cast_add, Nat.cast_one]
      field_simp

/-- 在 [0,1/5] 上恒为零，能检测目标后验位于 1 的原子。 -/
noncomputable def witness : ℝ →ᵇ ℝ :=
  BoundedContinuousFunction.ofNormedAddCommGroup (fun x : ℝ ↦ min 1 (max 0 (x-1/5)))
    (by fun_prop) 1 (fun x ↦ by
      rw [Real.norm_eq_abs, abs_of_nonneg (le_min (by norm_num) (le_max_left ..))]
      exact min_le_left ..)

/-- 对任意的正则最优耦合序列，总有同一个有界连续函数使积分不收敛。 -/
theorem not_weakly_consistent
    (ε : ℕ → ℝ) (P : (n : ℕ) → Slot n → Slot n → ℝ)
    (hε : ∀ n, 0 < ε n)
    (hP : ∀ n, IsOptimal (ε n) (cost n) (posterior n) (prior n) (P n)) :
    ¬ ∀ h : ℝ →ᵇ ℝ, Tendsto
      (fun n ↦ ∑ j, prior n j * h (barycenter pos (prior n) (P n) j))
      atTop (𝓝 ((9 / 10 : ℝ) * h 0 + (1 / 10 : ℝ) * h 1)) := by
  intro hall
  have hzero n j : witness (barycenter pos (prior n) (P n) j) = 0 := by
    change min 1 (max 0 (_ - 1 / 5)) = (0 : ℝ)
    rw [max_eq_left (sub_nonpos.mpr (center_le (hε n) (hP n) j))]
    norm_num
  have htarget := hall witness
  simp only [hzero, mul_zero, sum_const_zero] at htarget
  have heq := tendsto_nhds_unique htarget tendsto_const_nhds
  change (9 / 10 : ℝ) * min 1 (max 0 (0-1/5)) + (1 / 10 : ℝ) * min 1 (max 0 (1-1/5)) = 0 at heq
  norm_num at heq

end TwoPoint
end FilterFormalization.ETPF
