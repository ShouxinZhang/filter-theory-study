module

public import FilterFormalization.ETPF.Basic

/-! 离散反例的数据：在两个位置各重复相同数量的先验粒子。 -/

@[expose] public section
namespace FilterFormalization.ETPF.TwoPoint

/-- 两个位置各重复 n+1 次，涵盖所有正偶数粒子数。 -/
abbrev Slot (n : ℕ) := Bool × Fin (n + 1)

def pos {n : ℕ} (j : Slot n) : ℝ := if j.1 then 1 else 0

noncomputable def prior (n : ℕ) (_ : Slot n) : ℝ := 1 / (2 * ((n : ℝ) + 1))

noncomputable def posterior (n : ℕ) (i : Slot n) : ℝ :=
  (if i.1 then 1 / 10 else 9 / 10) / ((n : ℝ) + 1)

def cost (n : ℕ) (i j : Slot n) : ℝ := (pos i - pos j)^2

end FilterFormalization.ETPF.TwoPoint
