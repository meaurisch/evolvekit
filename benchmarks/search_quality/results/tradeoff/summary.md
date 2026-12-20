## short budget

| Problem | Method | Studies | Share of the best trade-off | Claimed share | Points on its curve | Said better on both | Of those, not true | Combinations |
|---|---|---|---|---|---|---|---|---|
| trade | evolvekit | 50 | 0.63 (0.61 to 0.65) | 0.70 | 8.9 | 8.8 | 0 % | 37 |
| trade | evolvekit-today | 50 | 0.61 (0.57 to 0.64) | 0.68 | 9.3 | 9.2 | 0 % | 37 |
| trade | evolvekit-before | 50 | 0.54 (0.50 to 0.58) | 0.59 | 7.6 | 7.5 | 1 % | 36 |
| trade | optuna-nsga2 | 50 | 0.48 (0.46 to 0.51) | 0.53 | 4.8 | 4.7 | 0 % | 37 |
| trade | optuna-tpe | 50 | 0.66 (0.64 to 0.68) | 0.74 | 6.5 | 6.4 | 0 % | 37 |
| trade | random | 50 | 0.49 (0.46 to 0.52) | 0.54 | 4.7 | 4.6 | 2 % | 37 |
| tuned | evolvekit | 50 | 0.69 (0.67 to 0.71) | 0.73 | 11.5 | 0.1 | 100 % | 37 |
| tuned | evolvekit-today | 50 | 0.66 (0.64 to 0.68) | 0.69 | 11.7 | 0.0 | 100 % | 37 |
| tuned | evolvekit-before | 50 | 0.65 (0.63 to 0.67) | 0.68 | 14.9 | 1.5 | 100 % | 36 |
| tuned | optuna-nsga2 | 50 | 0.60 (0.58 to 0.62) | 0.62 | 7.6 | 0.0 | n/a | 37 |
| tuned | optuna-tpe | 50 | 0.71 (0.69 to 0.73) | 0.73 | 9.6 | 0.2 | 100 % | 37 |
| tuned | random | 50 | 0.59 (0.57 to 0.61) | 0.61 | 7.1 | 0.0 | n/a | 37 |

| Problem | Against | Studies | evolvekit's share minus theirs | evolvekit ahead | evolvekit behind |
|---|---|---|---|---|---|
| trade | evolvekit-today | 50 | 0.02 (-0.02 to 0.06) | 28 | 22 |
| trade | evolvekit-before | 50 | 0.09 (0.05 to 0.14) | 33 | 16 |
| trade | optuna-nsga2 | 50 | 0.15 (0.11 to 0.18) | 43 | 7 |
| trade | optuna-tpe | 50 | -0.03 (-0.06 to -0.00) | 20 | 30 |
| trade | random | 50 | 0.14 (0.11 to 0.18) | 45 | 5 |
| tuned | evolvekit-today | 50 | 0.03 (0.00 to 0.06) | 32 | 18 |
| tuned | evolvekit-before | 50 | 0.04 (0.01 to 0.08) | 31 | 19 |
| tuned | optuna-nsga2 | 50 | 0.09 (0.07 to 0.12) | 43 | 7 |
| tuned | optuna-tpe | 50 | -0.02 (-0.05 to 0.01) | 24 | 26 |
| tuned | random | 50 | 0.10 (0.07 to 0.13) | 44 | 6 |

Pick and final check of evolvekit:

| Problem | Studies | Checked | Pick truly right | Of those, "use" | "use" | Of "use", wrong | "keep" | "worse" | Check minus truth, cost / late | Claim minus truth, cost / late | Check runs |
|---|---|---|---|---|---|---|---|---|---|---|---|
| trade | 50 | 45 | 45 | 0.58 (0.44 to 0.71) | 26 | 0 of 26 | 19 | 0 | -0.05 / +0.04 | +0.12 / +0.16 | 27 |
| tuned | 50 | 50 | 48 | 0.29 (0.17 to 0.44) | 14 | 0 of 14 | 36 | 0 | +0.07 / -0.03 | +0.12 / +0.05 | 61 |
| both | 100 | 95 | 93 | 0.43 (0.33 to 0.53) | 40 | 0 of 40 | 55 | 0 | +0.01 / +0.00 | +0.12 / +0.10 | 44 |

Pick and final check of evolvekit-today:

| Problem | Studies | Checked | Pick truly right | Of those, "use" | "use" | Of "use", wrong | "keep" | "worse" | Check minus truth, cost / late | Claim minus truth, cost / late | Check runs |
|---|---|---|---|---|---|---|---|---|---|---|---|
| trade | 50 | 46 | 46 | 0.72 (0.59 to 0.85) | 33 | 0 of 33 | 13 | 0 | -0.04 / -0.02 | +0.21 / +0.18 | 29 |
| tuned | 50 | 50 | 49 | 0.29 (0.16 to 0.41) | 14 | 0 of 14 | 36 | 0 | +0.07 / -0.04 | +0.10 / +0.09 | 65 |
| both | 100 | 96 | 95 | 0.49 (0.41 to 0.59) | 47 | 0 of 47 | 49 | 0 | +0.02 / -0.03 | +0.16 / +0.13 | 47 |

## medium budget

| Problem | Method | Studies | Share of the best trade-off | Claimed share | Points on its curve | Said better on both | Of those, not true | Combinations |
|---|---|---|---|---|---|---|---|---|
| trade | evolvekit | 50 | 0.77 (0.75 to 0.79) | 0.89 | 16.0 | 15.9 | 0 % | 73 |
| trade | evolvekit-today | 50 | 0.73 (0.71 to 0.75) | 0.84 | 15.3 | 15.2 | 0 % | 73 |
| trade | evolvekit-before | 50 | 0.71 (0.69 to 0.74) | 0.81 | 14.0 | 13.9 | 0 % | 71 |
| trade | optuna-nsga2 | 50 | 0.58 (0.56 to 0.61) | 0.65 | 6.1 | 6.0 | 0 % | 73 |
| trade | optuna-tpe | 50 | 0.78 (0.77 to 0.79) | 0.90 | 9.2 | 9.1 | 0 % | 73 |
| trade | random | 50 | 0.57 (0.54 to 0.59) | 0.62 | 6.4 | 6.2 | 1 % | 73 |
| tuned | evolvekit | 50 | 0.78 (0.77 to 0.80) | 0.83 | 19.9 | 0.4 | 100 % | 72 |
| tuned | evolvekit-today | 50 | 0.79 (0.77 to 0.80) | 0.84 | 19.6 | 0.3 | 100 % | 73 |
| tuned | evolvekit-before | 50 | 0.76 (0.74 to 0.77) | 0.82 | 22.8 | 2.6 | 100 % | 71 |
| tuned | optuna-nsga2 | 50 | 0.67 (0.65 to 0.68) | 0.69 | 9.3 | 0.0 | 100 % | 72 |
| tuned | optuna-tpe | 50 | 0.79 (0.78 to 0.80) | 0.84 | 12.2 | 0.4 | 100 % | 72 |
| tuned | random | 50 | 0.66 (0.65 to 0.67) | 0.69 | 8.7 | 0.0 | n/a | 72 |

| Problem | Against | Studies | evolvekit's share minus theirs | evolvekit ahead | evolvekit behind |
|---|---|---|---|---|---|
| trade | evolvekit-today | 50 | 0.03 (0.01 to 0.06) | 35 | 15 |
| trade | evolvekit-before | 50 | 0.06 (0.02 to 0.09) | 31 | 19 |
| trade | optuna-nsga2 | 50 | 0.19 (0.15 to 0.22) | 48 | 2 |
| trade | optuna-tpe | 50 | -0.01 (-0.03 to 0.01) | 24 | 26 |
| trade | random | 50 | 0.20 (0.17 to 0.22) | 49 | 1 |
| tuned | evolvekit-today | 50 | -0.00 (-0.02 to 0.02) | 20 | 30 |
| tuned | evolvekit-before | 50 | 0.03 (0.01 to 0.05) | 31 | 19 |
| tuned | optuna-nsga2 | 50 | 0.12 (0.10 to 0.14) | 46 | 4 |
| tuned | optuna-tpe | 50 | -0.00 (-0.02 to 0.01) | 26 | 24 |
| tuned | random | 50 | 0.12 (0.10 to 0.14) | 49 | 1 |

Pick and final check of evolvekit:

| Problem | Studies | Checked | Pick truly right | Of those, "use" | "use" | Of "use", wrong | "keep" | "worse" | Check minus truth, cost / late | Claim minus truth, cost / late | Check runs |
|---|---|---|---|---|---|---|---|---|---|---|---|
| trade | 50 | 50 | 50 | 0.54 (0.40 to 0.68) | 27 | 0 of 27 | 23 | 0 | -0.03 / +0.01 | +0.28 / +0.20 | 67 |
| tuned | 50 | 50 | 45 | 0.13 (0.04 to 0.24) | 6 | 0 of 6 | 44 | 0 | +0.06 / -0.02 | +0.24 / +0.15 | 101 |
| both | 100 | 100 | 95 | 0.35 (0.26 to 0.43) | 33 | 0 of 33 | 67 | 0 | +0.02 / -0.01 | +0.26 / +0.17 | 84 |

Pick and final check of evolvekit-today:

| Problem | Studies | Checked | Pick truly right | Of those, "use" | "use" | Of "use", wrong | "keep" | "worse" | Check minus truth, cost / late | Claim minus truth, cost / late | Check runs |
|---|---|---|---|---|---|---|---|---|---|---|---|
| trade | 50 | 49 | 49 | 0.69 (0.55 to 0.82) | 34 | 0 of 34 | 15 | 0 | -0.01 / +0.00 | +0.19 / +0.20 | 65 |
| tuned | 50 | 50 | 43 | 0.23 (0.12 to 0.37) | 10 | 0 of 10 | 39 | 1 | +0.04 / -0.02 | +0.24 / +0.14 | 92 |
| both | 100 | 99 | 92 | 0.48 (0.39 to 0.57) | 44 | 0 of 44 | 54 | 1 | +0.01 / -0.01 | +0.21 / +0.17 | 78 |

## long budget

| Problem | Method | Studies | Share of the best trade-off | Claimed share | Points on its curve | Said better on both | Of those, not true | Combinations |
|---|---|---|---|---|---|---|---|---|
| trade | evolvekit | 50 | 0.83 (0.82 to 0.84) | 1.01 | 33.9 | 33.8 | 0 % | 155 |
| trade | evolvekit-today | 50 | 0.83 (0.82 to 0.84) | 0.98 | 35.3 | 35.3 | 0 % | 152 |
| trade | evolvekit-before | 50 | 0.82 (0.80 to 0.83) | 0.98 | 33.3 | 33.3 | 0 % | 157 |
| trade | optuna-nsga2 | 50 | 0.71 (0.69 to 0.72) | 0.80 | 9.6 | 9.5 | 0 % | 155 |
| trade | optuna-tpe | 50 | 0.84 (0.83 to 0.85) | 1.02 | 13.2 | 13.2 | 0 % | 155 |
| trade | random | 50 | 0.67 (0.65 to 0.68) | 0.73 | 8.4 | 8.3 | 0 % | 155 |
| tuned | evolvekit | 50 | 0.87 (0.86 to 0.88) | 0.96 | 37.9 | 0.8 | 100 % | 156 |
| tuned | evolvekit-today | 50 | 0.86 (0.85 to 0.87) | 0.95 | 39.5 | 1.8 | 100 % | 155 |
| tuned | evolvekit-before | 50 | 0.85 (0.84 to 0.86) | 0.94 | 42.6 | 4.6 | 100 % | 159 |
| tuned | optuna-nsga2 | 50 | 0.76 (0.75 to 0.77) | 0.80 | 11.7 | 0.1 | 100 % | 156 |
| tuned | optuna-tpe | 50 | 0.85 (0.84 to 0.86) | 0.94 | 16.2 | 0.7 | 100 % | 156 |
| tuned | random | 50 | 0.73 (0.72 to 0.74) | 0.76 | 10.6 | 0.0 | 100 % | 156 |

| Problem | Against | Studies | evolvekit's share minus theirs | evolvekit ahead | evolvekit behind |
|---|---|---|---|---|---|
| trade | evolvekit-today | 50 | 0.00 (-0.02 to 0.02) | 28 | 22 |
| trade | evolvekit-before | 50 | 0.01 (-0.00 to 0.03) | 27 | 23 |
| trade | optuna-nsga2 | 50 | 0.13 (0.11 to 0.15) | 49 | 1 |
| trade | optuna-tpe | 50 | -0.01 (-0.03 to 0.01) | 20 | 30 |
| trade | random | 50 | 0.17 (0.15 to 0.19) | 50 | 0 |
| tuned | evolvekit-today | 50 | 0.01 (-0.00 to 0.02) | 31 | 19 |
| tuned | evolvekit-before | 50 | 0.02 (0.01 to 0.04) | 34 | 16 |
| tuned | optuna-nsga2 | 50 | 0.11 (0.10 to 0.12) | 49 | 1 |
| tuned | optuna-tpe | 50 | 0.02 (0.01 to 0.03) | 35 | 15 |
| tuned | random | 50 | 0.14 (0.12 to 0.16) | 50 | 0 |

Pick and final check of evolvekit:

| Problem | Studies | Checked | Pick truly right | Of those, "use" | "use" | Of "use", wrong | "keep" | "worse" | Check minus truth, cost / late | Claim minus truth, cost / late | Check runs |
|---|---|---|---|---|---|---|---|---|---|---|---|
| trade | 50 | 50 | 50 | 0.68 (0.56 to 0.82) | 34 | 0 of 34 | 16 | 0 | -0.01 / -0.02 | +0.29 / +0.35 | 72 |
| tuned | 50 | 50 | 44 | 0.11 (0.02 to 0.20) | 5 | 0 of 5 | 45 | 0 | +0.03 / -0.02 | +0.37 / +0.20 | 72 |
| both | 100 | 100 | 94 | 0.41 (0.34 to 0.50) | 39 | 0 of 39 | 61 | 0 | +0.01 / -0.02 | +0.33 / +0.28 | 72 |

Pick and final check of evolvekit-today:

| Problem | Studies | Checked | Pick truly right | Of those, "use" | "use" | Of "use", wrong | "keep" | "worse" | Check minus truth, cost / late | Claim minus truth, cost / late | Check runs |
|---|---|---|---|---|---|---|---|---|---|---|---|
| trade | 50 | 49 | 49 | 0.76 (0.63 to 0.88) | 37 | 0 of 37 | 12 | 0 | +0.02 / -0.02 | +0.23 / +0.26 | 71 |
| tuned | 50 | 50 | 49 | 0.18 (0.08 to 0.31) | 9 | 0 of 9 | 41 | 0 | +0.05 / -0.01 | +0.27 / +0.22 | 72 |
| both | 100 | 99 | 98 | 0.47 (0.39 to 0.55) | 46 | 0 of 46 | 53 | 0 | +0.04 / -0.02 | +0.25 / +0.24 | 71 |

