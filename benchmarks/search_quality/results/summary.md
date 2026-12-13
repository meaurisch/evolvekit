## short budget, full arm

| Problem | Method | Studies | Short of the best (points) | True gain (%) | Claimed (%) | Claimed / true | Overstated | Worse than today | Combinations |
|---|---|---|---|---|---|---|---|---|---|
| far | evolvekit | 50 | 0.50 (0.41 to 0.61) | 5.45 (5.35 to 5.55) | 5.68 | 1.04 | 0 % | 0 % | 36 |
| far | optuna | 50 | 0.47 (0.36 to 0.58) | 5.49 (5.37 to 5.59) | 5.75 | 1.05 | 0 % | 0 % | 36 |
| far | random | 50 | 0.80 (0.69 to 0.92) | 5.15 (5.04 to 5.27) | 5.17 | 1.00 | 0 % | 0 % | 36 |
| many | evolvekit | 50 | 0.33 (0.28 to 0.39) | 3.10 (3.04 to 3.15) | 3.38 | 1.09 | 0 % | 0 % | 37 |
| many | optuna | 50 | 0.24 (0.19 to 0.29) | 3.19 (3.14 to 3.24) | 3.49 | 1.09 | 0 % | 0 % | 37 |
| many | random | 50 | 0.44 (0.36 to 0.53) | 2.99 (2.90 to 3.07) | 3.15 | 1.06 | 0 % | 0 % | 37 |
| mature | evolvekit | 50 | 1.08 (1.01 to 1.15) | 0.29 (0.22 to 0.36) | 0.43 | 1.47 | 34 % | 8 % | 37 |
| mature | optuna | 50 | 1.10 (1.02 to 1.19) | 0.27 (0.19 to 0.35) | 0.45 | 1.66 | 44 % | 16 % | 37 |
| mature | random | 50 | 1.37 (1.37 to 1.38) | 0.00 (0.00 to 0.01) | 0.00 | n/a | 2 % | 0 % | 37 |
| nothing | evolvekit | 50 | 0.06 (0.04 to 0.09) | -0.06 (-0.09 to -0.04) | 0.16 | n/a | 54 % | 38 % | 37 |
| nothing | optuna | 50 | 0.03 (0.01 to 0.06) | -0.03 (-0.06 to -0.01) | 0.02 | n/a | 12 % | 12 % | 37 |
| nothing | random | 50 | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) | 0.00 | n/a | 0 % | 0 % | 37 |
| ridge | evolvekit | 50 | 0.53 (0.43 to 0.64) | 1.65 (1.54 to 1.75) | 1.89 | 1.14 | 10 % | 0 % | 37 |
| ridge | optuna | 50 | 0.51 (0.42 to 0.61) | 1.67 (1.57 to 1.76) | 1.94 | 1.16 | 8 % | 0 % | 37 |
| ridge | random | 50 | 0.58 (0.50 to 0.66) | 1.60 (1.52 to 1.68) | 1.64 | 1.03 | 2 % | 0 % | 37 |
| all | evolvekit | 250 | 0.50 (0.47 to 0.54) | 2.09 (2.05 to 2.12) | 2.31 | 1.10 | 20 % | 9 % | 37 |
| all | optuna | 250 | 0.47 (0.44 to 0.51) | 2.12 (2.08 to 2.15) | 2.33 | 1.10 | 13 % | 6 % | 37 |
| all | random | 250 | 0.64 (0.61 to 0.67) | 1.95 (1.92 to 1.98) | 1.99 | 1.02 | 1 % | 0 % | 37 |

| Problem | Against | Studies | evolvekit's regret minus theirs (points) | evolvekit nearer | evolvekit further |
|---|---|---|---|---|---|
| far | optuna | 50 | 0.04 (-0.12 to 0.18) | 23 | 23 |
| many | optuna | 50 | 0.09 (0.03 to 0.16) | 12 | 28 |
| mature | optuna | 50 | -0.02 (-0.13 to 0.09) | 22 | 19 |
| nothing | optuna | 50 | 0.03 (-0.00 to 0.06) | 6 | 17 |
| ridge | optuna | 50 | 0.02 (-0.13 to 0.16) | 21 | 25 |
| all | optuna | 250 | 0.03 (-0.02 to 0.08) | 84 | 112 |
| far | random | 50 | -0.30 (-0.46 to -0.14) | 33 | 13 |
| many | random | 50 | -0.11 (-0.21 to -0.01) | 29 | 16 |
| mature | random | 50 | -0.29 (-0.36 to -0.22) | 38 | 4 |
| nothing | random | 50 | 0.06 (0.04 to 0.09) | 0 | 19 |
| ridge | random | 50 | -0.05 (-0.18 to 0.08) | 31 | 17 |
| all | random | 250 | -0.14 (-0.19 to -0.09) | 131 | 69 |

## short budget, shipped arm

| Problem | Method | Studies | Short of the best (points) | True gain (%) | Claimed (%) | Claimed / true | Overstated | Worse than today | Combinations |
|---|---|---|---|---|---|---|---|---|---|
| far | evolvekit | 50 | 0.50 (0.40 to 0.60) | 5.46 (5.36 to 5.55) | 5.67 | 1.04 | 0 % | 0 % | 36 |
| far | optuna | 50 | 0.46 (0.36 to 0.58) | 5.49 (5.38 to 5.60) | 5.75 | 1.05 | 0 % | 0 % | 36 |
| far | random | 50 | 0.82 (0.71 to 0.93) | 5.14 (5.03 to 5.25) | 5.16 | 1.00 | 0 % | 0 % | 36 |
| many | evolvekit | 50 | 0.34 (0.29 to 0.41) | 3.09 (3.02 to 3.15) | 3.36 | 1.09 | 0 % | 0 % | 35 |
| many | optuna | 50 | 0.26 (0.21 to 0.31) | 3.17 (3.12 to 3.22) | 3.47 | 1.10 | 0 % | 0 % | 35 |
| many | random | 50 | 0.45 (0.37 to 0.54) | 2.98 (2.89 to 3.06) | 3.15 | 1.06 | 0 % | 0 % | 35 |
| mature | evolvekit | 50 | 1.14 (1.06 to 1.21) | 0.24 (0.17 to 0.31) | 0.38 | 1.58 | 32 % | 8 % | 34 |
| mature | optuna | 50 | 1.13 (1.05 to 1.21) | 0.25 (0.16 to 0.33) | 0.39 | 1.61 | 44 % | 12 % | 34 |
| mature | random | 50 | 1.37 (1.37 to 1.38) | 0.00 (0.00 to 0.01) | 0.00 | n/a | 2 % | 0 % | 34 |
| nothing | evolvekit | 50 | 0.05 (0.03 to 0.07) | -0.05 (-0.07 to -0.03) | 0.13 | n/a | 46 % | 32 % | 32 |
| nothing | optuna | 50 | 0.03 (0.00 to 0.06) | -0.03 (-0.06 to -0.00) | 0.02 | n/a | 10 % | 10 % | 32 |
| nothing | random | 50 | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) | 0.00 | n/a | 0 % | 0 % | 32 |
| ridge | evolvekit | 50 | 0.53 (0.44 to 0.64) | 1.64 (1.54 to 1.74) | 1.88 | 1.14 | 10 % | 0 % | 35 |
| ridge | optuna | 50 | 0.51 (0.41 to 0.60) | 1.67 (1.57 to 1.77) | 1.93 | 1.15 | 6 % | 0 % | 35 |
| ridge | random | 50 | 0.59 (0.51 to 0.67) | 1.59 (1.51 to 1.67) | 1.64 | 1.03 | 2 % | 0 % | 35 |
| all | evolvekit | 250 | 0.51 (0.48 to 0.55) | 2.08 (2.04 to 2.11) | 2.28 | 1.10 | 18 % | 8 % | 35 |
| all | optuna | 250 | 0.48 (0.44 to 0.51) | 2.11 (2.07 to 2.15) | 2.31 | 1.10 | 12 % | 4 % | 35 |
| all | random | 250 | 0.65 (0.62 to 0.68) | 1.94 (1.91 to 1.97) | 1.99 | 1.03 | 1 % | 0 % | 35 |

| Problem | Against | Studies | evolvekit's regret minus theirs (points) | evolvekit nearer | evolvekit further |
|---|---|---|---|---|---|
| far | optuna | 50 | 0.03 (-0.12 to 0.18) | 23 | 24 |
| many | optuna | 50 | 0.09 (0.01 to 0.15) | 13 | 25 |
| mature | optuna | 50 | 0.01 (-0.10 to 0.11) | 19 | 21 |
| nothing | optuna | 50 | 0.02 (-0.01 to 0.05) | 5 | 14 |
| ridge | optuna | 50 | 0.03 (-0.12 to 0.17) | 21 | 25 |
| all | optuna | 250 | 0.04 (-0.01 to 0.09) | 81 | 109 |
| far | random | 50 | -0.32 (-0.48 to -0.16) | 33 | 13 |
| many | random | 50 | -0.11 (-0.21 to -0.01) | 29 | 17 |
| mature | random | 50 | -0.24 (-0.31 to -0.17) | 32 | 4 |
| nothing | random | 50 | 0.05 (0.03 to 0.07) | 0 | 16 |
| ridge | random | 50 | -0.05 (-0.19 to 0.08) | 31 | 17 |
| all | random | 250 | -0.13 (-0.18 to -0.08) | 125 | 67 |

## medium budget, full arm

| Problem | Method | Studies | Short of the best (points) | True gain (%) | Claimed (%) | Claimed / true | Overstated | Worse than today | Combinations |
|---|---|---|---|---|---|---|---|---|---|
| far | evolvekit | 50 | 0.26 (0.22 to 0.30) | 5.70 (5.66 to 5.74) | 5.93 | 1.04 | 0 % | 0 % | 72 |
| far | optuna | 50 | 0.41 (0.30 to 0.53) | 5.54 (5.43 to 5.65) | 5.90 | 1.06 | 0 % | 0 % | 72 |
| far | random | 50 | 0.64 (0.55 to 0.73) | 5.32 (5.23 to 5.41) | 5.38 | 1.01 | 0 % | 0 % | 72 |
| many | evolvekit | 50 | 0.19 (0.16 to 0.23) | 3.24 (3.21 to 3.27) | 3.59 | 1.11 | 0 % | 0 % | 72 |
| many | optuna | 50 | 0.17 (0.13 to 0.21) | 3.26 (3.22 to 3.30) | 3.62 | 1.11 | 0 % | 0 % | 72 |
| many | random | 50 | 0.28 (0.23 to 0.34) | 3.15 (3.10 to 3.20) | 3.33 | 1.06 | 0 % | 0 % | 72 |
| mature | evolvekit | 50 | 0.82 (0.75 to 0.89) | 0.56 (0.48 to 0.62) | 0.82 | 1.47 | 40 % | 4 % | 72 |
| mature | optuna | 50 | 0.79 (0.73 to 0.85) | 0.59 (0.53 to 0.64) | 0.88 | 1.51 | 50 % | 2 % | 72 |
| mature | random | 50 | 1.37 (1.37 to 1.38) | 0.00 (0.00 to 0.01) | 0.00 | n/a | 2 % | 0 % | 72 |
| nothing | evolvekit | 50 | 0.08 (0.05 to 0.10) | -0.08 (-0.10 to -0.05) | 0.28 | n/a | 86 % | 50 % | 71 |
| nothing | optuna | 50 | 0.17 (0.12 to 0.22) | -0.17 (-0.22 to -0.12) | 0.13 | n/a | 60 % | 60 % | 71 |
| nothing | random | 50 | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) | 0.00 | n/a | 0 % | 0 % | 71 |
| ridge | evolvekit | 50 | 0.29 (0.23 to 0.36) | 1.89 (1.81 to 1.95) | 2.17 | 1.15 | 0 % | 0 % | 71 |
| ridge | optuna | 50 | 0.40 (0.32 to 0.49) | 1.78 (1.69 to 1.86) | 2.11 | 1.19 | 8 % | 0 % | 71 |
| ridge | random | 50 | 0.50 (0.42 to 0.58) | 1.68 (1.60 to 1.76) | 1.78 | 1.06 | 4 % | 0 % | 71 |
| all | evolvekit | 250 | 0.33 (0.30 to 0.35) | 2.26 (2.24 to 2.29) | 2.56 | 1.13 | 25 % | 11 % | 72 |
| all | optuna | 250 | 0.39 (0.36 to 0.42) | 2.20 (2.16 to 2.23) | 2.53 | 1.15 | 24 % | 12 % | 72 |
| all | random | 250 | 0.56 (0.53 to 0.58) | 2.03 (2.00 to 2.06) | 2.10 | 1.03 | 1 % | 0 % | 72 |

| Problem | Against | Studies | evolvekit's regret minus theirs (points) | evolvekit nearer | evolvekit further |
|---|---|---|---|---|---|
| far | optuna | 50 | -0.15 (-0.28 to -0.03) | 26 | 20 |
| many | optuna | 50 | 0.02 (-0.03 to 0.07) | 18 | 20 |
| mature | optuna | 50 | 0.03 (-0.05 to 0.11) | 13 | 27 |
| nothing | optuna | 50 | -0.10 (-0.15 to -0.05) | 24 | 10 |
| ridge | optuna | 50 | -0.11 (-0.22 to -0.01) | 30 | 13 |
| all | optuna | 250 | -0.06 (-0.10 to -0.02) | 111 | 90 |
| far | random | 50 | -0.38 (-0.48 to -0.29) | 40 | 2 |
| many | random | 50 | -0.09 (-0.16 to -0.03) | 26 | 13 |
| mature | random | 50 | -0.55 (-0.62 to -0.48) | 48 | 2 |
| nothing | random | 50 | 0.08 (0.05 to 0.10) | 0 | 25 |
| ridge | random | 50 | -0.21 (-0.31 to -0.09) | 34 | 10 |
| all | random | 250 | -0.23 (-0.27 to -0.19) | 148 | 52 |

## medium budget, shipped arm

| Problem | Method | Studies | Short of the best (points) | True gain (%) | Claimed (%) | Claimed / true | Overstated | Worse than today | Combinations |
|---|---|---|---|---|---|---|---|---|---|
| far | evolvekit | 50 | 0.27 (0.23 to 0.31) | 5.69 (5.65 to 5.73) | 5.92 | 1.04 | 0 % | 0 % | 70 |
| far | optuna | 50 | 0.41 (0.30 to 0.53) | 5.54 (5.43 to 5.65) | 5.90 | 1.06 | 0 % | 0 % | 70 |
| far | random | 50 | 0.63 (0.55 to 0.71) | 5.33 (5.24 to 5.41) | 5.38 | 1.01 | 0 % | 0 % | 70 |
| many | evolvekit | 50 | 0.20 (0.17 to 0.24) | 3.23 (3.19 to 3.26) | 3.57 | 1.10 | 0 % | 0 % | 67 |
| many | optuna | 50 | 0.17 (0.13 to 0.21) | 3.26 (3.22 to 3.30) | 3.60 | 1.10 | 0 % | 0 % | 67 |
| many | random | 50 | 0.31 (0.25 to 0.36) | 3.12 (3.07 to 3.18) | 3.31 | 1.06 | 0 % | 0 % | 67 |
| mature | evolvekit | 50 | 0.91 (0.82 to 0.99) | 0.47 (0.38 to 0.55) | 0.74 | 1.57 | 46 % | 8 % | 67 |
| mature | optuna | 50 | 0.79 (0.73 to 0.86) | 0.58 (0.52 to 0.64) | 0.85 | 1.46 | 48 % | 2 % | 67 |
| mature | random | 50 | 1.37 (1.37 to 1.38) | 0.00 (0.00 to 0.01) | 0.00 | n/a | 2 % | 0 % | 67 |
| nothing | evolvekit | 50 | 0.08 (0.05 to 0.11) | -0.08 (-0.11 to -0.05) | 0.22 | n/a | 68 % | 46 % | 57 |
| nothing | optuna | 50 | 0.13 (0.08 to 0.18) | -0.13 (-0.18 to -0.08) | 0.08 | n/a | 42 % | 42 % | 57 |
| nothing | random | 50 | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) | 0.00 | n/a | 0 % | 0 % | 57 |
| ridge | evolvekit | 50 | 0.31 (0.24 to 0.38) | 1.87 (1.80 to 1.94) | 2.15 | 1.15 | 0 % | 0 % | 68 |
| ridge | optuna | 50 | 0.41 (0.33 to 0.49) | 1.77 (1.68 to 1.85) | 2.10 | 1.19 | 8 % | 0 % | 68 |
| ridge | random | 50 | 0.51 (0.44 to 0.59) | 1.67 (1.59 to 1.74) | 1.75 | 1.05 | 4 % | 0 % | 68 |
| all | evolvekit | 250 | 0.35 (0.33 to 0.38) | 2.24 (2.21 to 2.26) | 2.52 | 1.12 | 23 % | 11 % | 66 |
| all | optuna | 250 | 0.38 (0.35 to 0.42) | 2.21 (2.17 to 2.24) | 2.51 | 1.14 | 20 % | 9 % | 66 |
| all | random | 250 | 0.56 (0.54 to 0.59) | 2.02 (2.00 to 2.05) | 2.09 | 1.03 | 1 % | 0 % | 66 |

| Problem | Against | Studies | evolvekit's regret minus theirs (points) | evolvekit nearer | evolvekit further |
|---|---|---|---|---|---|
| far | optuna | 50 | -0.15 (-0.27 to -0.02) | 25 | 21 |
| many | optuna | 50 | 0.03 (-0.02 to 0.09) | 16 | 24 |
| mature | optuna | 50 | 0.11 (0.01 to 0.21) | 13 | 31 |
| nothing | optuna | 50 | -0.05 (-0.11 to 0.00) | 16 | 11 |
| ridge | optuna | 50 | -0.10 (-0.21 to -0.00) | 30 | 12 |
| all | optuna | 250 | -0.03 (-0.07 to 0.01) | 100 | 99 |
| far | random | 50 | -0.36 (-0.45 to -0.28) | 40 | 3 |
| many | random | 50 | -0.10 (-0.17 to -0.05) | 28 | 11 |
| mature | random | 50 | -0.47 (-0.55 to -0.38) | 44 | 4 |
| nothing | random | 50 | 0.08 (0.05 to 0.11) | 0 | 23 |
| ridge | random | 50 | -0.21 (-0.31 to -0.10) | 34 | 10 |
| all | random | 250 | -0.21 (-0.25 to -0.17) | 146 | 51 |

## long budget, full arm

| Problem | Method | Studies | Short of the best (points) | True gain (%) | Claimed (%) | Claimed / true | Overstated | Worse than today | Combinations |
|---|---|---|---|---|---|---|---|---|---|
| far | evolvekit | 50 | 0.18 (0.14 to 0.21) | 5.78 (5.74 to 5.81) | 6.19 | 1.07 | 0 % | 0 % | 160 |
| far | optuna | 50 | 0.37 (0.26 to 0.48) | 5.59 (5.47 to 5.70) | 6.03 | 1.08 | 0 % | 0 % | 160 |
| far | random | 50 | 0.44 (0.38 to 0.50) | 5.52 (5.45 to 5.58) | 5.62 | 1.02 | 0 % | 0 % | 160 |
| many | evolvekit | 50 | 0.12 (0.10 to 0.14) | 3.31 (3.29 to 3.33) | 3.74 | 1.13 | 0 % | 0 % | 159 |
| many | optuna | 50 | 0.13 (0.10 to 0.17) | 3.30 (3.26 to 3.33) | 3.74 | 1.14 | 0 % | 0 % | 159 |
| many | random | 50 | 0.23 (0.18 to 0.27) | 3.21 (3.16 to 3.25) | 3.44 | 1.07 | 0 % | 0 % | 159 |
| mature | evolvekit | 50 | 0.43 (0.38 to 0.49) | 0.94 (0.89 to 0.99) | 1.35 | 1.43 | 38 % | 0 % | 161 |
| mature | optuna | 50 | 0.65 (0.60 to 0.71) | 0.72 (0.67 to 0.78) | 1.22 | 1.68 | 66 % | 0 % | 161 |
| mature | random | 50 | 1.37 (1.37 to 1.38) | 0.00 (0.00 to 0.01) | 0.00 | n/a | 2 % | 0 % | 161 |
| nothing | evolvekit | 50 | 0.08 (0.06 to 0.10) | -0.08 (-0.10 to -0.06) | 0.46 | n/a | 96 % | 50 % | 161 |
| nothing | optuna | 50 | 0.17 (0.14 to 0.20) | -0.17 (-0.20 to -0.14) | 0.36 | n/a | 92 % | 86 % | 161 |
| nothing | random | 50 | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) | 0.00 | n/a | 0 % | 0 % | 161 |
| ridge | evolvekit | 50 | 0.19 (0.15 to 0.24) | 1.99 (1.94 to 2.03) | 2.41 | 1.22 | 4 % | 0 % | 159 |
| ridge | optuna | 50 | 0.36 (0.27 to 0.44) | 1.82 (1.74 to 1.90) | 2.27 | 1.25 | 12 % | 0 % | 159 |
| ridge | random | 50 | 0.42 (0.35 to 0.50) | 1.75 (1.68 to 1.83) | 1.90 | 1.08 | 6 % | 0 % | 159 |
| all | evolvekit | 250 | 0.20 (0.18 to 0.22) | 2.39 (2.37 to 2.40) | 2.83 | 1.18 | 28 % | 10 % | 160 |
| all | optuna | 250 | 0.34 (0.31 to 0.37) | 2.25 (2.22 to 2.28) | 2.72 | 1.21 | 34 % | 17 % | 160 |
| all | random | 250 | 0.49 (0.47 to 0.51) | 2.10 (2.07 to 2.12) | 2.19 | 1.05 | 2 % | 0 % | 160 |

| Problem | Against | Studies | evolvekit's regret minus theirs (points) | evolvekit nearer | evolvekit further |
|---|---|---|---|---|---|
| far | optuna | 50 | -0.19 (-0.32 to -0.08) | 23 | 15 |
| many | optuna | 50 | -0.01 (-0.06 to 0.03) | 13 | 13 |
| mature | optuna | 50 | -0.22 (-0.28 to -0.15) | 39 | 5 |
| nothing | optuna | 50 | -0.09 (-0.12 to -0.06) | 29 | 5 |
| ridge | optuna | 50 | -0.16 (-0.27 to -0.06) | 30 | 15 |
| all | optuna | 250 | -0.13 (-0.17 to -0.10) | 134 | 53 |
| far | random | 50 | -0.26 (-0.33 to -0.19) | 41 | 6 |
| many | random | 50 | -0.11 (-0.16 to -0.06) | 27 | 9 |
| mature | random | 50 | -0.94 (-0.99 to -0.88) | 50 | 0 |
| nothing | random | 50 | 0.08 (0.06 to 0.10) | 0 | 25 |
| ridge | random | 50 | -0.23 (-0.32 to -0.14) | 36 | 10 |
| all | random | 250 | -0.29 (-0.32 to -0.26) | 154 | 50 |

## long budget, shipped arm

| Problem | Method | Studies | Short of the best (points) | True gain (%) | Claimed (%) | Claimed / true | Overstated | Worse than today | Combinations |
|---|---|---|---|---|---|---|---|---|---|
| far | evolvekit | 50 | 0.19 (0.15 to 0.23) | 5.77 (5.73 to 5.80) | 6.17 | 1.07 | 0 % | 0 % | 149 |
| far | optuna | 50 | 0.37 (0.26 to 0.48) | 5.59 (5.47 to 5.70) | 6.01 | 1.08 | 0 % | 0 % | 149 |
| far | random | 50 | 0.47 (0.40 to 0.54) | 5.49 (5.42 to 5.55) | 5.60 | 1.02 | 0 % | 0 % | 149 |
| many | evolvekit | 50 | 0.13 (0.10 to 0.15) | 3.31 (3.28 to 3.33) | 3.72 | 1.13 | 0 % | 0 % | 144 |
| many | optuna | 50 | 0.15 (0.11 to 0.19) | 3.29 (3.24 to 3.32) | 3.73 | 1.13 | 0 % | 0 % | 144 |
| many | random | 50 | 0.22 (0.18 to 0.27) | 3.21 (3.16 to 3.25) | 3.44 | 1.07 | 0 % | 0 % | 144 |
| mature | evolvekit | 50 | 0.48 (0.41 to 0.54) | 0.90 (0.83 to 0.96) | 1.26 | 1.40 | 38 % | 0 % | 149 |
| mature | optuna | 50 | 0.66 (0.61 to 0.72) | 0.71 (0.66 to 0.77) | 1.19 | 1.68 | 64 % | 0 % | 149 |
| mature | random | 50 | 1.37 (1.37 to 1.38) | 0.00 (0.00 to 0.01) | 0.00 | n/a | 2 % | 0 % | 149 |
| nothing | evolvekit | 50 | 0.08 (0.05 to 0.11) | -0.08 (-0.11 to -0.05) | 0.35 | n/a | 80 % | 46 % | 112 |
| nothing | optuna | 50 | 0.15 (0.11 to 0.19) | -0.15 (-0.19 to -0.11) | 0.26 | n/a | 74 % | 68 % | 112 |
| nothing | random | 50 | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) | 0.00 | n/a | 0 % | 0 % | 112 |
| ridge | evolvekit | 50 | 0.20 (0.16 to 0.25) | 1.98 (1.93 to 2.02) | 2.40 | 1.21 | 4 % | 0 % | 146 |
| ridge | optuna | 50 | 0.36 (0.28 to 0.44) | 1.82 (1.73 to 1.90) | 2.25 | 1.24 | 12 % | 0 % | 146 |
| ridge | random | 50 | 0.42 (0.35 to 0.50) | 1.76 (1.68 to 1.83) | 1.90 | 1.08 | 6 % | 0 % | 146 |
| all | evolvekit | 250 | 0.21 (0.20 to 0.23) | 2.37 (2.36 to 2.39) | 2.78 | 1.17 | 24 % | 9 % | 140 |
| all | optuna | 250 | 0.34 (0.31 to 0.37) | 2.25 (2.22 to 2.28) | 2.69 | 1.19 | 30 % | 14 % | 140 |
| all | random | 250 | 0.50 (0.47 to 0.52) | 2.09 (2.07 to 2.11) | 2.19 | 1.05 | 2 % | 0 % | 140 |

| Problem | Against | Studies | evolvekit's regret minus theirs (points) | evolvekit nearer | evolvekit further |
|---|---|---|---|---|---|
| far | optuna | 50 | -0.18 (-0.30 to -0.07) | 23 | 15 |
| many | optuna | 50 | -0.02 (-0.07 to 0.02) | 14 | 12 |
| mature | optuna | 50 | -0.19 (-0.27 to -0.11) | 36 | 8 |
| nothing | optuna | 50 | -0.07 (-0.11 to -0.03) | 26 | 8 |
| ridge | optuna | 50 | -0.16 (-0.27 to -0.06) | 29 | 14 |
| all | optuna | 250 | -0.12 (-0.16 to -0.09) | 128 | 57 |
| far | random | 50 | -0.28 (-0.36 to -0.20) | 40 | 6 |
| many | random | 50 | -0.10 (-0.15 to -0.05) | 28 | 10 |
| mature | random | 50 | -0.90 (-0.96 to -0.83) | 50 | 0 |
| nothing | random | 50 | 0.08 (0.05 to 0.11) | 0 | 23 |
| ridge | random | 50 | -0.22 (-0.31 to -0.13) | 36 | 10 |
| all | random | 250 | -0.28 (-0.31 to -0.25) | 154 | 49 |

## evolvekit's final check

| Budget | Problem | Studies | use | keep | worse | Stayed on today's | use without a gain | Real gains that got use | Search claimed (%) | Check measured (%) | True (%) | Ended early |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| short | far | 50 | 50 | 0 | 0 | 0 | 0 | 50 of 50 | 5.67 | 5.56 | 5.46 | 5 |
| short | many | 50 | 50 | 0 | 0 | 0 | 0 | 50 of 50 | 3.36 | 3.06 | 3.09 | 13 |
| short | mature | 50 | 16 | 19 | 3 | 12 | 0 | 16 of 32 | 0.49 | 0.26 | 0.31 | 23 |
| short | nothing | 50 | 0 | 16 | 8 | 26 | 0 | 0 of 0 | 0.26 | -0.15 | -0.10 | 36 |
| short | ridge | 50 | 41 | 9 | 0 | 0 | 0 | 41 of 50 | 1.88 | 1.59 | 1.64 | 9 |
| short | all | 250 | 157 | 44 | 11 | 38 | 0 | 157 of 182 | 2.69 | 2.44 | 2.45 | 86 |
| medium | far | 50 | 50 | 0 | 0 | 0 | 0 | 50 of 50 | 5.92 | 5.79 | 5.69 | 7 |
| medium | many | 50 | 50 | 0 | 0 | 0 | 0 | 50 of 50 | 3.57 | 3.22 | 3.23 | 18 |
| medium | mature | 50 | 38 | 8 | 2 | 2 | 0 | 38 of 44 | 0.77 | 0.50 | 0.49 | 12 |
| medium | nothing | 50 | 0 | 32 | 7 | 11 | 0 | 0 of 0 | 0.28 | -0.07 | -0.10 | 33 |
| medium | ridge | 50 | 45 | 5 | 0 | 0 | 0 | 45 of 50 | 2.15 | 1.90 | 1.87 | 10 |
| medium | all | 250 | 183 | 45 | 9 | 13 | 0 | 183 of 194 | 2.65 | 2.39 | 2.36 | 80 |
| long | far | 50 | 50 | 0 | 0 | 0 | 0 | 50 of 50 | 6.17 | 5.87 | 5.77 | 19 |
| long | many | 50 | 50 | 0 | 0 | 0 | 0 | 50 of 50 | 3.72 | 3.30 | 3.31 | 25 |
| long | mature | 50 | 45 | 5 | 0 | 0 | 0 | 45 of 50 | 1.26 | 0.87 | 0.90 | 15 |
| long | nothing | 50 | 0 | 37 | 7 | 6 | 0 | 0 of 0 | 0.40 | -0.06 | -0.09 | 42 |
| long | ridge | 50 | 44 | 6 | 0 | 0 | 0 | 44 of 50 | 2.40 | 2.00 | 1.98 | 21 |
| long | all | 250 | 189 | 48 | 7 | 6 | 0 | 189 of 200 | 2.85 | 2.46 | 2.43 | 122 |

## What ending early costs evolvekit's search

| Budget | Problem | Studies | Ended early | Short of the best, as shipped | Without the early stop | What ending early cost (points) | Runs, as shipped | Runs without |
|---|---|---|---|---|---|---|---|---|
| short | far | 50 | 5 | 0.50 | 0.50 | -0.00 (-0.01 to 0.00) | 181 | 184 |
| short | many | 50 | 13 | 0.34 | 0.33 | 0.01 (-0.00 to 0.03) | 178 | 186 |
| short | mature | 50 | 23 | 1.14 | 1.08 | 0.05 (0.02 to 0.10) | 172 | 185 |
| short | nothing | 50 | 36 | 0.05 | 0.06 | -0.01 (-0.02 to -0.00) | 164 | 185 |
| short | ridge | 50 | 9 | 0.53 | 0.53 | 0.00 (0.00 to 0.01) | 179 | 185 |
| short | all | 250 | 86 | 0.51 | 0.50 | 0.01 (0.00 to 0.02) | 175 | 185 |
| medium | far | 50 | 7 | 0.27 | 0.26 | 0.01 (0.00 to 0.02) | 351 | 360 |
| medium | many | 50 | 18 | 0.20 | 0.19 | 0.01 (-0.00 to 0.03) | 338 | 364 |
| medium | mature | 50 | 12 | 0.91 | 0.82 | 0.09 (0.04 to 0.15) | 339 | 361 |
| medium | nothing | 50 | 33 | 0.08 | 0.08 | 0.00 (-0.01 to 0.02) | 288 | 358 |
| medium | ridge | 50 | 10 | 0.31 | 0.29 | 0.01 (0.00 to 0.03) | 342 | 356 |
| medium | all | 250 | 80 | 0.35 | 0.33 | 0.03 (0.01 to 0.04) | 332 | 360 |
| long | far | 50 | 19 | 0.19 | 0.18 | 0.01 (0.00 to 0.02) | 746 | 803 |
| long | many | 50 | 25 | 0.13 | 0.12 | 0.01 (-0.00 to 0.02) | 724 | 797 |
| long | mature | 50 | 15 | 0.48 | 0.43 | 0.04 (0.01 to 0.08) | 745 | 807 |
| long | nothing | 50 | 42 | 0.08 | 0.08 | 0.00 (-0.03 to 0.03) | 562 | 807 |
| long | ridge | 50 | 21 | 0.20 | 0.19 | 0.01 (-0.00 to 0.01) | 734 | 799 |
| long | all | 250 | 122 | 0.21 | 0.20 | 0.01 (0.00 to 0.02) | 702 | 803 |

## Which operator proposed the final combination

| Budget | Arm | Studies | human-seed | param_cross | param_lhs | param_local | param_tpe |
|---|---|---|---|---|---|---|---|
| short | full | 250 | 27 | 26 | 16 | 143 | 38 |
| short | shipped | 250 | 38 | 24 | 17 | 133 | 38 |
| medium | full | 250 | 6 | 36 | 2 | 151 | 55 |
| medium | shipped | 250 | 13 | 30 | 4 | 153 | 50 |
| long | full | 250 | 1 | 28 | 0 | 126 | 95 |
| long | shipped | 250 | 6 | 29 | 0 | 130 | 85 |
