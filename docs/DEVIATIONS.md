# Deviations from the plan

Honest record of where the current state differs from
`PLAN_AGENTA_ReportersWatch_Anonimizator.md` (in `io-projekt2`) and why.
Binding decisions live in [TODO.md](../TODO.md) §2; this file tracks the *consequences*.

| # | Plan says | Current state | Reason / decision | Planned fix |
|---|---|---|---|---|
| 1 | Envelope-encrypted media vault | Source read in place; output only to user-chosen path | D13 (deadline) | B1 |
| 2 | Editor approval gate before publication | Analysis + render in one run; export limited to EDITOR/ADMIN | D14 (deadline) | B2 |
| 3 | 5 roles | 3 roles (ADMIN, EDITOR, OPERATOR) | D8 | B6, B8 |
| 4 | Pixelation default, commercial-licensed models, GPU | Gaussian blur + noise, non-commercial InsightFace weights, CPU only | D6, D2, D9 | B15, B17 |
