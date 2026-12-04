module

public import FilterFormalization.ETPF.Basic

/-! 有限耦合的每一列正规化后给出一个凸组合。此处的结论适用于任意可行耦合。 -/

@[expose] public section
namespace FilterFormalization.ETPF

open Finset
open scoped BigOperators

variable {I J : Type*} [Fintype I] [Fintype J]
variable {w : I → ℝ} {b : J → ℝ} {P : I → J → ℝ}

/-- 正质量列归一化后的系数和为一。 -/
theorem column_sum_one (hP : IsCoupling w b P) (j : J) (hj : 0 < b j) :
    ∑ i, P i j / b j = 1 := by
  rw [← Finset.sum_div, hP.col j, div_self hj.ne']

section Linear

variable {E : Type*} [AddCommGroup E] [Module ℝ E]

/-- 每个正质量列的重心位于输入点的凸包。 -/
theorem barycenter_mem_convexHull (hP : IsCoupling w b P) (x : I → E) (j : J)
    (hj : 0 < b j) : barycenter x b P j ∈ convexHull ℝ (Set.range x) := by
  unfold barycenter
  exact (convex_convexHull ℝ (Set.range x)).sum_mem (t := Finset.univ) (z := x)
    (fun i _ ↦ div_nonneg (hP.nonneg i j) hj.le) (column_sum_one hP j hj)
    (fun i _ ↦ subset_convexHull ℝ (Set.range x) (Set.mem_range_self i))

/-- 列重心的加权和恰好等于更新前的加权和。 -/
theorem barycenter_preserves_mean (hP : IsCoupling w b P) (x : I → E)
    (hb : ∀ j, 0 < b j) : ∑ j, b j • barycenter x b P j = ∑ i, w i • x i := by
  simp only [barycenter, Finset.smul_sum, smul_smul]
  have hcancel (i : I) (j : J) : b j * (P i j / b j) = P i j := by
    field_simp [(hb j).ne']
  simp_rw [hcancel]
  rw [Finset.sum_comm]
  exact Finset.sum_congr rfl fun i _ ↦ by rw [← Finset.sum_smul, hP.row i]

/-- 若源边际的全部正质量均在同一位置，每个正质量列都输出该点。 -/
theorem barycenter_of_single_support (hP : IsCoupling w b P) (x : I → E) (c : E)
    (hx : ∀ i, 0 < w i → x i = c) (j : J) (hj : 0 < b j) :
    barycenter x b P j = c := by
  have hterms (i : I) : (P i j / b j) • x i = (P i j / b j) • c := by
    by_cases hp : P i j = 0
    · simp [hp]
    · have hle : P i j ≤ w i := by
        rw [← hP.row i]
        exact Finset.single_le_sum (fun k _ ↦ hP.nonneg i k) (Finset.mem_univ j)
      rw [hx i (lt_of_lt_of_le (lt_of_le_of_ne (hP.nonneg i j) (Ne.symm hp)) hle)]
  simp only [barycenter, hterms, ← Finset.sum_smul, column_sum_one hP j hj, one_smul]

end Linear

/-- 对任意中心应用平方距离的 Jensen 不等式；取加权质心即得方差收缩。 -/
theorem barycenter_second_moment_le {E : Type*} [NormedAddCommGroup E] [NormedSpace ℝ E]
    (hP : IsCoupling w b P) (x : I → E) (c : E) (hb : ∀ j, 0 < b j) :
    ∑ j, b j * ‖barycenter x b P j - c‖ ^ 2 ≤ ∑ i, w i * ‖x i - c‖ ^ 2 := by
  have hconv : ConvexOn ℝ Set.univ (fun y : E ↦ dist y c ^ 2) :=
    (convexOn_univ_dist c).pow (fun _ _ ↦ dist_nonneg) 2
  have hcol (j : J) : ‖barycenter x b P j - c‖ ^ 2 ≤
      ∑ i, (P i j / b j) * ‖x i - c‖ ^ 2 := by
    simpa only [barycenter, dist_eq_norm, smul_eq_mul] using
      hconv.map_sum_le (t := Finset.univ) (p := x)
        (fun i _ ↦ div_nonneg (hP.nonneg i j) (hb j).le)
        (column_sum_one hP j (hb j)) (fun _ _ ↦ Set.mem_univ _)
  calc
    _ ≤ ∑ j, b j * (∑ i, (P i j / b j) * ‖x i - c‖ ^ 2) :=
      Finset.sum_le_sum fun j _ ↦ mul_le_mul_of_nonneg_left (hcol j) (hb j).le
    _ = ∑ j, ∑ i, P i j * ‖x i - c‖ ^ 2 := by
      simp_rw [Finset.mul_sum]
      exact Finset.sum_congr rfl fun j _ ↦ Finset.sum_congr rfl fun i _ ↦ by
        field_simp [(hb j).ne']
    _ = _ := by
      rw [Finset.sum_comm]
      exact Finset.sum_congr rfl fun i _ ↦ by rw [← Finset.sum_mul, hP.row i]

end FilterFormalization.ETPF
