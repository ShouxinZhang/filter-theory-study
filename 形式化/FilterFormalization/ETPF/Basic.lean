module

public import Mathlib

/-! ETPF 的有限耦合约定：行携带后验质量，列携带输出质量。 -/

@[expose] public section
namespace FilterFormalization.ETPF

open Finset
open scoped BigOperators

variable {I J : Type*} [Fintype I] [Fintype J]

def IsProbability (w : I → ℝ) : Prop := (∀ i, 0 ≤ w i) ∧ ∑ i, w i = 1

structure IsCoupling (w : I → ℝ) (b : J → ℝ) (P : I → J → ℝ) : Prop where
  nonneg : ∀ i j, 0 ≤ P i j
  row : ∀ i, ∑ j, P i j = w i
  col : ∀ j, ∑ i, P i j = b j

def productPlan (w : I → ℝ) (b : J → ℝ) : I → J → ℝ := fun i j ↦ w i * b j

noncomputable def barycenter {E : Type*} [AddCommMonoid E] [Module ℝ E]
    (x : I → E) (b : J → ℝ) (P : I → J → ℝ) (j : J) : E :=
  ∑ i, (P i j / b j) • x i

noncomputable def negEntropy (P : I → J → ℝ) : ℝ := ∑ i, ∑ j, P i j * Real.log (P i j)

noncomputable def transportCost (C P : I → J → ℝ) : ℝ := ∑ i, ∑ j, C i j * P i j

noncomputable def objective (ε : ℝ) (C P : I → J → ℝ) : ℝ :=
  transportCost C P + ε * negEntropy P

def IsOptimal (ε : ℝ) (C : I → J → ℝ) (w : I → ℝ) (b : J → ℝ)
    (P : I → J → ℝ) : Prop :=
  IsCoupling w b P ∧ ∀ Q, IsCoupling w b Q → objective ε C P ≤ objective ε C Q

end FilterFormalization.ETPF
