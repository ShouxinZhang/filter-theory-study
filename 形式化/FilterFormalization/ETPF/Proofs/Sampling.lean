module

public import FilterFormalization.ETPF.SamplingModel

/-! 给定粒子和耦合矩阵后，按列独立抽样。有限乘积分布允许直接计算条件矩。 -/

@[expose] public section
namespace FilterFormalization.ETPF

open Finset
open scoped BigOperators Classical

variable {I J : Type*} [Fintype I] [Fintype J]
variable {w : I → ℝ} {P : I → J → ℝ}

private theorem factor_expectation (q g : J → I → ℝ) :
    (∑ s : J → I, (∏ j, q j (s j)) * ∏ j, g j (s j)) =
      ∏ j, ∑ i, q j i * g j i := by
  simp only [← Finset.prod_mul_distrib, Fintype.prod_sum]

/-- 只观察积空间的一个坐标。 -/
private noncomputable def pick (j : J) (h : I → ℝ) (k : J) (i : I) : ℝ := if k = j then h i else 1

omit [Fintype I] in
private theorem prod_pick (s : J → I) (j : J) (h : I → ℝ) :
    (∏ k, pick j h k (s k)) = h (s j) := by
  classical
  simp [pick]

private theorem first_moment (q : J → I → ℝ) (hq : ∀ j, ∑ i, q j i = 1)
    (j : J) (h : I → ℝ) :
    (∑ s : J → I, (∏ k, q k (s k)) * h (s j)) = ∑ i, q j i * h i := by
  calc
    _ = ∏ k, ∑ i, q k i * pick j h k i := by
      simpa only [prod_pick] using factor_expectation q (pick j h)
    _ = _ := by
      rw [Finset.prod_eq_single j]
      · simp [pick]
      · intro k _ hkj
        simp [pick, hkj, hq]
      · simp

/-- 不同坐标的中心化乘积，其期望为零。 -/
private theorem centered_cross (q : J → I → ℝ) (j k : J) (hjk : j ≠ k)
    (f g : I → ℝ) (hf : ∑ i, q j i * f i = 0) :
    (∑ s : J → I, (∏ l, q l (s l)) * (f (s j) * g (s k))) = 0 := by
  let fg := fun l i ↦ pick j f l i * pick k g l i
  calc
    _ = ∏ l, ∑ i, q l i * fg l i := by
      simpa only [fg, Finset.prod_mul_distrib, prod_pick] using factor_expectation q fg
    _ = 0 := Finset.prod_eq_zero (Finset.mem_univ j) (by simpa [fg, pick, hjk] using hf)

private theorem column_normalized [Nonempty J]
    (hP : IsCoupling w (fun _ : J ↦ (Fintype.card J : ℝ)⁻¹) P) (j : J) :
    ∑ i, (Fintype.card J : ℝ) * P i j = 1 := by
  rw [← Finset.mul_sum, hP.col]
  exact mul_inv_cancel₀ (Nat.cast_ne_zero.mpr Fintype.card_ne_zero)

theorem drawMass_probability [Nonempty J]
    (hP : IsCoupling w (fun _ : J ↦ (Fintype.card J : ℝ)⁻¹) P) :
    IsProbability (drawMass P) := by
  refine ⟨fun s ↦ Finset.prod_nonneg (fun j _ ↦ mul_nonneg (Nat.cast_nonneg _) (hP.nonneg _ j)), ?_⟩
  calc
    _ = ∏ j, ∑ i, (Fintype.card J : ℝ) * P i j :=
      (Fintype.prod_sum (fun j i ↦ (Fintype.card J : ℝ) * P i j)).symm
    _ = 1 := by simp [column_normalized hP]

private theorem average_column_means [Nonempty J]
    (hP : IsCoupling w (fun _ : J ↦ (Fintype.card J : ℝ)⁻¹) P) (h : I → ℝ) :
    (∑ j, ∑ i, (Fintype.card J : ℝ) * P i j * h i) / (Fintype.card J : ℝ) = weightedTest w h := by
  have hc : (Fintype.card J : ℝ) ≠ 0 := Nat.cast_ne_zero.mpr Fintype.card_ne_zero
  rw [Finset.sum_comm]
  have hr (i : I) : (∑ j, (Fintype.card J : ℝ) * P i j * h i) =
      (Fintype.card J : ℝ) * (w i * h i) := by
    rw [← sum_mul, ← mul_sum, hP.row, mul_assoc]
  simp_rw [hr]
  rw [← mul_sum, mul_div_cancel_left₀ _ hc, weightedTest]

/-- 平均读出在当前环境下的期望等于加权经验测度作用于检验函数的值。 -/
theorem drawAverage_mean [Nonempty J]
    (hP : IsCoupling w (fun _ : J ↦ (Fintype.card J : ℝ)⁻¹) P) (h : I → ℝ) :
    ∑ s : J → I, drawMass P s * drawAverage h s = weightedTest w h := by
  simp only [drawAverage, ← mul_div_assoc, mul_sum, ← sum_div]
  rw [Finset.sum_comm]
  simp_rw [drawMass, first_moment _ (column_normalized hP)]
  exact average_column_means hP h

private theorem centered_mean (q h : I → ℝ) (hq : ∑ i, q i = 1) :
    (∑ i, q i * (h i - ∑ a, q a * h a)) = 0 := by
  simp [mul_sub, sum_sub_distrib, ← sum_mul, hq]

private theorem centered_second_le (q h : I → ℝ) (hq : ∑ i, q i = 1)
    (hq₀ : ∀ i, 0 ≤ q i) {M : ℝ} (hh : ∀ i, |h i| ≤ M) :
    (∑ i, q i * (h i - ∑ a, q a * h a) ^ 2) ≤ M ^ 2 := by
  let m := ∑ a, q a * h a
  have hid (i : I) : q i * (h i - m)^2 = q i * (h i)^2 - (q i * h i) * (2*m) + q i * m^2 := by ring
  change ∑ i, q i * (h i - m)^2 ≤ _
  simp_rw [hid, sum_add_distrib, sum_sub_distrib, ← sum_mul, hq]
  have hs : ∑ i, q i * (h i)^2 ≤ ∑ i, q i * M^2 := by
    apply sum_le_sum
    intro i _
    exact mul_le_mul_of_nonneg_left (by simpa only [sq_abs] using pow_le_pow_left₀ (abs_nonneg _) (hh i) 2) (hq₀ i)
  rw [← sum_mul, hq, one_mul] at hs
  nlinarith [sq_nonneg m]

theorem drawAverage_variance_le [Nonempty J]
    (hP : IsCoupling w (fun _ : J ↦ (Fintype.card J : ℝ)⁻¹) P)
    (h : I → ℝ) {M : ℝ} (hh : ∀ i, |h i| ≤ M) :
    (∑ s : J → I, drawMass P s * (drawAverage h s - weightedTest w h)^2) ≤
      M^2 / (Fintype.card J : ℝ) := by
  classical
  let n : ℝ := Fintype.card J
  let q := fun j i ↦ n * P i j
  let m := fun j ↦ ∑ i, q j i * h i
  let u := fun j i ↦ h i - m j
  have hn : 0 < n := Nat.cast_pos.mpr Fintype.card_pos
  have hq : ∀ j, ∑ i, q j i = 1 := column_normalized hP
  have hu (j : J) : ∑ i, q j i * u j i = 0 := centered_mean (q j) h (hq j)
  have hsum (s : J → I) : drawAverage h s - weightedTest w h = (∑ j, u j (s j)) / n := by
    rw [← average_column_means hP h]
    simp [drawAverage, u, m, q, n, sum_sub_distrib, sub_div]
  have hcross (j k : J) (hjk : j ≠ k) :
      (∑ s : J → I, drawMass P s * (u j (s j) * u k (s k))) = 0 :=
    centered_cross q j k hjk (u j) (u k) (hu j)
  have diagonal (j : J) :
      (∑ k, ∑ s : J → I, drawMass P s * (u j (s j) * u k (s k))) =
        ∑ i, q j i * (u j i)^2 := by
    rw [sum_eq_single j]
    · simpa only [drawMass, q, n, sq] using first_moment q hq j (fun i ↦ u j i * u j i)
    · intro k _ hkj
      exact hcross j k hkj.symm
    · simp
  have expand (s : J → I) :
      drawMass P s * (∑ j, u j (s j))^2 =
        ∑ j, ∑ k, drawMass P s * (u j (s j) * u k (s k)) := by
    simp only [sq, sum_mul, mul_sum]
    rw [sum_comm]
  have diag_sum : (∑ s : J → I, drawMass P s * (∑ j, u j (s j))^2) =
      ∑ j, ∑ i, q j i * (u j i)^2 := by
    simp_rw [expand]
    rw [sum_comm]
    apply sum_congr rfl
    intro j _
    rw [sum_comm, diagonal]
  have hbound : (∑ j, ∑ i, q j i * (u j i)^2) ≤ n * M^2 := by
    calc
      _ ≤ ∑ _j : J, M^2 := by
        apply sum_le_sum
        intro j _
        exact centered_second_le (q j) h (hq j)
          (fun i ↦ mul_nonneg hn.le (hP.nonneg i j)) hh
      _ = _ := by simp [n]
  simp_rw [hsum, div_pow, ← mul_div_assoc]
  rw [← sum_div, diag_sum]
  change _ ≤ M^2 / n
  apply (div_le_iff₀ (sq_pos_of_pos hn)).mpr
  rwa [show M^2 / n * n^2 = n * M^2 by field_simp]

/-- 固定环境的 Chebyshev 界，可进一步对环境分布积分。 -/
theorem drawAverage_tail_le [Nonempty J]
    (hP : IsCoupling w (fun _ : J ↦ (Fintype.card J : ℝ)⁻¹) P)
    (h : I → ℝ) {M δ : ℝ} (hh : ∀ i, |h i| ≤ M) (hδ : 0 < δ) :
    (∑ s : J → I, if δ ≤ |drawAverage h s - weightedTest w h| then drawMass P s else 0) ≤
      M^2 / (Fintype.card J : ℝ) / δ^2 := by
  apply (le_div_iff₀ (sq_pos_of_pos hδ)).mpr
  rw [sum_mul]
  refine (sum_le_sum ?_).trans (drawAverage_variance_le hP h hh)
  intro s _
  have hp := (drawMass_probability hP).1 s
  split_ifs with hs
  · exact mul_le_mul_of_nonneg_left (by simpa only [sq_abs] using pow_le_pow_left₀ hδ.le hs 2) hp
  · simp only [zero_mul]
    positivity

end FilterFormalization.ETPF
