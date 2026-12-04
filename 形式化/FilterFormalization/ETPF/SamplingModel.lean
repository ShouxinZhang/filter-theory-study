module

public import FilterFormalization.ETPF.Basic

/-! 给定粒子环境后，各列独立抽取源下标。联合律是有限乘积。 -/

@[expose] public section
namespace FilterFormalization.ETPF
open scoped BigOperators

noncomputable def drawMass {I J : Type*} [Fintype J] (P : I → J → ℝ) (s : J → I) : ℝ :=
  ∏ j, ((Fintype.card J : ℝ) * P (s j) j)

noncomputable def drawAverage {I J : Type*} [Fintype J] (h : I → ℝ) (s : J → I) : ℝ :=
  (∑ j, h (s j)) / (Fintype.card J : ℝ)

noncomputable def weightedTest {I : Type*} [Fintype I] (w h : I → ℝ) : ℝ := ∑ i, w i * h i

end FilterFormalization.ETPF
