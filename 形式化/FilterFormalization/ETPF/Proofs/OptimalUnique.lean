module

public import FilterFormalization.ETPF.Basic

/-! 正则强度严格为正时，有限耦合上的正则化输运目标严格凸，故最优耦合唯一。 -/

@[expose] public section

namespace FilterFormalization.ETPF

open Finset
open scoped BigOperators

variable {I J : Type*} [Fintype I] [Fintype J]
variable {ε : ℝ} {C P Q : I → J → ℝ} {w : I → ℝ} {b : J → ℝ}

/-- 取两个不同最优解的中点。至少一个坐标上的严格熵改进使总代价低于最优值。 -/
theorem optimal_unique (hε : 0 < ε) (hP : IsOptimal ε C w b P)
    (hQ : IsOptimal ε C w b Q) : P = Q := by
  classical
  by_contra hne
  obtain ⟨i₀, hrow⟩ := Function.ne_iff.mp hne
  obtain ⟨j₀, hcell⟩ := Function.ne_iff.mp hrow
  let M := fun i j ↦ (1 / 2 : ℝ) * P i j + (1 / 2 : ℝ) * Q i j
  have hM : IsCoupling w b M := by
    constructor
    · intro i j
      exact add_nonneg (mul_nonneg (by norm_num) (hP.1.nonneg i j))
        (mul_nonneg (by norm_num) (hQ.1.nonneg i j))
    · intro i
      simp only [M, sum_add_distrib, ← mul_sum, hP.1.row, hQ.1.row]
      ring
    · intro j
      simp only [M, sum_add_distrib, ← mul_sum, hP.1.col, hQ.1.col]
      ring
  let e := fun x : ℝ ↦ x * Real.log x
  have hle (i : I) (j : J) : e (M i j) ≤ 1 / 2 * e (P i j) + 1 / 2 * e (Q i j) :=
    Real.convexOn_mul_log.2 (hP.1.nonneg i j) (hQ.1.nonneg i j)
      (show (0:ℝ) ≤ 1/2 by norm_num) (show (0:ℝ) ≤ 1/2 by norm_num) (by norm_num)
  have hlt : e (M i₀ j₀) < 1 / 2 * e (P i₀ j₀) + 1 / 2 * e (Q i₀ j₀) :=
    Real.strictConvexOn_mul_log.2 (hP.1.nonneg i₀ j₀) (hQ.1.nonneg i₀ j₀) hcell
      (show (0:ℝ) < 1/2 by norm_num) (show (0:ℝ) < 1/2 by norm_num) (by norm_num)
  have hsum : (∑ i, ∑ j, e (M i j)) <
      ∑ i, ∑ j, (1 / 2 * e (P i j) + 1 / 2 * e (Q i j)) := by
    exact sum_lt_sum (fun i _ ↦ sum_le_sum (fun j _ ↦ hle i j))
      ⟨i₀, mem_univ _, sum_lt_sum (fun j _ ↦ hle i₀ j) ⟨j₀, mem_univ _, hlt⟩⟩
  have hentropy : negEntropy M < 1/2 * negEntropy P + 1/2 * negEntropy Q := by
    simpa only [negEntropy, e, sum_add_distrib, ← mul_sum] using hsum
  have hcost : transportCost C M = 1/2 * transportCost C P + 1/2 * transportCost C Q := by
    unfold transportCost
    simp only [M, mul_add, mul_left_comm (C _ _) (1/2 : ℝ), sum_add_distrib, ← mul_sum]
  have hmP := hP.2 M hM
  have hmQ := hQ.2 M hM
  unfold objective at hmP hmQ
  nlinarith [mul_lt_mul_of_pos_left hentropy hε]

end FilterFormalization.ETPF
