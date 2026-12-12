## short budget, full arm

| Problem | Method | Studies | Short of the best (points) | True gain (%) | Claimed (%) | Claimed / true | Overstated | Worse than today | Combinations |
|---|---|---|---|---|---|---|---|---|---|
| far | evolvekit | 50 | 0.48 (0.40 to 0.57) | 5.47 (5.38 to 5.56) | 5.59 | 1.02 | 0 % | 0 % | 36 |
| far | optuna | 50 | 0.47 (0.36 to 0.58) | 5.49 (5.37 to 5.59) | 5.73 | 1.04 | 0 % | 0 % | 36 |
| far | random | 50 | 0.79 (0.68 to 0.90) | 5.17 (5.05 to 5.28) | 5.18 | 1.00 | 0 % | 0 % | 36 |
| many | evolvekit | 50 | 0.41 (0.33 to 0.50) | 3.02 (2.93 to 3.10) | 3.28 | 1.09 | 0 % | 0 % | 37 |
| many | optuna | 50 | 0.25 (0.20 to 0.30) | 3.18 (3.14 to 3.23) | 3.49 | 1.10 | 0 % | 0 % | 37 |
| many | random | 50 | 0.44 (0.36 to 0.53) | 2.99 (2.90 to 3.07) | 3.15 | 1.06 | 0 % | 0 % | 37 |
| mature | evolvekit | 50 | 1.01 (0.94 to 1.07) | 0.37 (0.30 to 0.44) | 0.65 | 1.76 | 60 % | 6 % | 36 |
| mature | optuna | 50 | 1.13 (1.05 to 1.22) | 0.24 (0.16 to 0.32) | 0.42 | 1.76 | 48 % | 16 % | 36 |
| mature | random | 50 | 1.37 (1.37 to 1.38) | 0.00 (0.00 to 0.01) | 0.00 | n/a | 2 % | 0 % | 36 |
| nothing | evolvekit | 50 | 0.10 (0.07 to 0.15) | -0.10 (-0.15 to -0.07) | 0.26 | n/a | 82 % | 50 % | 36 |
| nothing | optuna | 50 | 0.03 (0.01 to 0.06) | -0.03 (-0.06 to -0.01) | 0.02 | n/a | 12 % | 12 % | 36 |
| nothing | random | 50 | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) | 0.00 | n/a | 0 % | 0 % | 36 |
| ridge | evolvekit | 50 | 0.83 (0.70 to 0.97) | 1.35 (1.21 to 1.47) | 1.55 | 1.15 | 8 % | 0 % | 36 |
| ridge | optuna | 50 | 0.50 (0.41 to 0.60) | 1.68 (1.58 to 1.77) | 1.94 | 1.16 | 8 % | 0 % | 36 |
| ridge | random | 50 | 0.58 (0.50 to 0.66) | 1.60 (1.52 to 1.68) | 1.65 | 1.03 | 2 % | 0 % | 36 |
| all | evolvekit | 250 | 0.57 (0.53 to 0.61) | 2.02 (1.98 to 2.06) | 2.27 | 1.12 | 30 % | 11 % | 36 |
| all | optuna | 250 | 0.48 (0.44 to 0.51) | 2.11 (2.07 to 2.15) | 2.32 | 1.10 | 14 % | 6 % | 36 |
| all | random | 250 | 0.64 (0.60 to 0.67) | 1.95 (1.92 to 1.98) | 2.00 | 1.02 | 1 % | 0 % | 36 |

| Problem | Against | Studies | evolvekit's regret minus theirs (points) | evolvekit nearer | evolvekit further |
|---|---|---|---|---|---|
| far | optuna | 50 | 0.02 (-0.14 to 0.17) | 21 | 26 |
| many | optuna | 50 | 0.17 (0.08 to 0.26) | 13 | 31 |
| mature | optuna | 50 | -0.13 (-0.23 to -0.03) | 33 | 14 |
| nothing | optuna | 50 | 0.07 (0.03 to 0.12) | 5 | 24 |
| ridge | optuna | 50 | 0.33 (0.17 to 0.50) | 12 | 32 |
| all | optuna | 250 | 0.09 (0.04 to 0.15) | 84 | 127 |
| far | random | 50 | -0.31 (-0.44 to -0.17) | 38 | 10 |
| many | random | 50 | -0.03 (-0.16 to 0.09) | 26 | 22 |
| mature | random | 50 | -0.37 (-0.44 to -0.30) | 46 | 3 |
| nothing | random | 50 | 0.10 (0.07 to 0.15) | 0 | 25 |
| ridge | random | 50 | 0.26 (0.11 to 0.40) | 15 | 33 |
| all | random | 250 | -0.07 (-0.12 to -0.02) | 125 | 93 |

## short budget, shipped arm

| Problem | Method | Studies | Short of the best (points) | True gain (%) | Claimed (%) | Claimed / true | Overstated | Worse than today | Combinations |
|---|---|---|---|---|---|---|---|---|---|
| far | evolvekit | 50 | 0.50 (0.41 to 0.60) | 5.46 (5.36 to 5.55) | 5.58 | 1.02 | 0 % | 0 % | 35 |
| far | optuna | 50 | 0.46 (0.36 to 0.58) | 5.49 (5.38 to 5.60) | 5.73 | 1.04 | 0 % | 0 % | 35 |
| far | random | 50 | 0.79 (0.68 to 0.90) | 5.17 (5.06 to 5.28) | 5.18 | 1.00 | 0 % | 0 % | 35 |
| many | evolvekit | 50 | 0.43 (0.35 to 0.51) | 3.00 (2.92 to 3.08) | 3.25 | 1.08 | 0 % | 0 % | 36 |
| many | optuna | 50 | 0.26 (0.21 to 0.31) | 3.17 (3.13 to 3.22) | 3.48 | 1.10 | 0 % | 0 % | 36 |
| many | random | 50 | 0.44 (0.36 to 0.53) | 2.99 (2.90 to 3.07) | 3.15 | 1.06 | 0 % | 0 % | 36 |
| mature | evolvekit | 50 | 1.10 (1.03 to 1.17) | 0.28 (0.21 to 0.35) | 0.52 | 1.89 | 56 % | 8 % | 27 |
| mature | optuna | 50 | 1.22 (1.14 to 1.29) | 0.16 (0.08 to 0.24) | 0.29 | 1.85 | 40 % | 16 % | 27 |
| mature | random | 50 | 1.37 (1.37 to 1.38) | 0.00 (0.00 to 0.01) | 0.00 | n/a | 2 % | 0 % | 27 |
| nothing | evolvekit | 50 | 0.08 (0.05 to 0.12) | -0.08 (-0.12 to -0.05) | 0.20 | n/a | 62 % | 36 % | 23 |
| nothing | optuna | 50 | 0.01 (0.00 to 0.04) | -0.01 (-0.04 to 0.00) | 0.01 | n/a | 4 % | 4 % | 23 |
| nothing | random | 50 | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) | 0.00 | n/a | 0 % | 0 % | 23 |
| ridge | evolvekit | 50 | 0.87 (0.73 to 1.02) | 1.31 (1.16 to 1.45) | 1.50 | 1.15 | 10 % | 0 % | 33 |
| ridge | optuna | 50 | 0.51 (0.42 to 0.61) | 1.67 (1.57 to 1.76) | 1.91 | 1.14 | 8 % | 0 % | 33 |
| ridge | random | 50 | 0.61 (0.52 to 0.69) | 1.57 (1.49 to 1.66) | 1.63 | 1.04 | 2 % | 0 % | 33 |
| all | evolvekit | 250 | 0.60 (0.56 to 0.64) | 1.99 (1.95 to 2.03) | 2.21 | 1.11 | 26 % | 9 % | 31 |
| all | optuna | 250 | 0.49 (0.46 to 0.53) | 2.10 (2.06 to 2.13) | 2.28 | 1.09 | 10 % | 4 % | 31 |
| all | random | 250 | 0.64 (0.61 to 0.67) | 1.95 (1.91 to 1.98) | 1.99 | 1.02 | 1 % | 0 % | 31 |

| Problem | Against | Studies | evolvekit's regret minus theirs (points) | evolvekit nearer | evolvekit further |
|---|---|---|---|---|---|
| far | optuna | 50 | 0.04 (-0.12 to 0.19) | 21 | 26 |
| many | optuna | 50 | 0.17 (0.09 to 0.27) | 13 | 31 |
| mature | optuna | 50 | -0.12 (-0.20 to -0.03) | 32 | 15 |
| nothing | optuna | 50 | 0.06 (0.02 to 0.11) | 2 | 17 |
| ridge | optuna | 50 | 0.36 (0.20 to 0.55) | 12 | 32 |
| all | optuna | 250 | 0.10 (0.05 to 0.16) | 80 | 121 |
| far | random | 50 | -0.29 (-0.43 to -0.15) | 37 | 11 |
| many | random | 50 | -0.01 (-0.14 to 0.10) | 26 | 23 |
| mature | random | 50 | -0.27 (-0.35 to -0.20) | 40 | 4 |
| nothing | random | 50 | 0.08 (0.05 to 0.12) | 0 | 18 |
| ridge | random | 50 | 0.26 (0.11 to 0.42) | 16 | 32 |
| all | random | 250 | -0.05 (-0.10 to 0.01) | 119 | 88 |

## medium budget, full arm

| Problem | Method | Studies | Short of the best (points) | True gain (%) | Claimed (%) | Claimed / true | Overstated | Worse than today | Combinations |
|---|---|---|---|---|---|---|---|---|---|
| far | evolvekit | 50 | 0.23 (0.18 to 0.29) | 5.72 (5.66 to 5.77) | 5.96 | 1.04 | 0 % | 0 % | 71 |
| far | optuna | 50 | 0.41 (0.30 to 0.52) | 5.55 (5.44 to 5.66) | 5.90 | 1.06 | 0 % | 0 % | 71 |
| far | random | 50 | 0.61 (0.53 to 0.70) | 5.34 (5.26 to 5.43) | 5.40 | 1.01 | 0 % | 0 % | 71 |
| many | evolvekit | 50 | 0.20 (0.16 to 0.25) | 3.23 (3.18 to 3.27) | 3.57 | 1.11 | 0 % | 0 % | 72 |
| many | optuna | 50 | 0.17 (0.13 to 0.21) | 3.26 (3.22 to 3.30) | 3.62 | 1.11 | 0 % | 0 % | 72 |
| many | random | 50 | 0.28 (0.23 to 0.34) | 3.15 (3.10 to 3.20) | 3.33 | 1.06 | 0 % | 0 % | 72 |
| mature | evolvekit | 50 | 0.85 (0.78 to 0.91) | 0.53 (0.46 to 0.60) | 0.86 | 1.63 | 50 % | 0 % | 71 |
| mature | optuna | 50 | 0.79 (0.74 to 0.85) | 0.58 (0.52 to 0.63) | 0.86 | 1.49 | 48 % | 2 % | 71 |
| mature | random | 50 | 1.37 (1.37 to 1.38) | 0.00 (0.00 to 0.01) | 0.00 | n/a | 2 % | 0 % | 71 |
| nothing | evolvekit | 50 | 0.07 (0.05 to 0.10) | -0.07 (-0.10 to -0.05) | 0.35 | n/a | 88 % | 42 % | 70 |
| nothing | optuna | 50 | 0.17 (0.12 to 0.21) | -0.17 (-0.21 to -0.12) | 0.12 | n/a | 60 % | 60 % | 70 |
| nothing | random | 50 | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) | 0.00 | n/a | 0 % | 0 % | 70 |
| ridge | evolvekit | 50 | 0.46 (0.36 to 0.56) | 1.72 (1.61 to 1.82) | 1.96 | 1.14 | 10 % | 0 % | 70 |
| ridge | optuna | 50 | 0.41 (0.32 to 0.49) | 1.77 (1.69 to 1.86) | 2.11 | 1.19 | 8 % | 0 % | 70 |
| ridge | random | 50 | 0.50 (0.43 to 0.58) | 1.68 (1.60 to 1.75) | 1.77 | 1.06 | 4 % | 0 % | 70 |
| all | evolvekit | 250 | 0.36 (0.33 to 0.39) | 2.23 (2.20 to 2.26) | 2.54 | 1.14 | 30 % | 8 % | 71 |
| all | optuna | 250 | 0.39 (0.36 to 0.42) | 2.20 (2.17 to 2.23) | 2.52 | 1.15 | 23 % | 12 % | 71 |
| all | random | 250 | 0.55 (0.53 to 0.58) | 2.03 (2.01 to 2.06) | 2.10 | 1.03 | 1 % | 0 % | 71 |

| Problem | Against | Studies | evolvekit's regret minus theirs (points) | evolvekit nearer | evolvekit further |
|---|---|---|---|---|---|
| far | optuna | 50 | -0.18 (-0.30 to -0.05) | 29 | 17 |
| many | optuna | 50 | 0.04 (-0.03 to 0.10) | 17 | 22 |
| mature | optuna | 50 | 0.05 (-0.04 to 0.14) | 20 | 21 |
| nothing | optuna | 50 | -0.10 (-0.15 to -0.05) | 22 | 9 |
| ridge | optuna | 50 | 0.05 (-0.08 to 0.19) | 18 | 25 |
| all | optuna | 250 | -0.03 (-0.07 to 0.02) | 106 | 94 |
| far | random | 50 | -0.38 (-0.46 to -0.29) | 45 | 1 |
| many | random | 50 | -0.08 (-0.15 to -0.02) | 24 | 16 |
| mature | random | 50 | -0.53 (-0.60 to -0.46) | 49 | 0 |
| nothing | random | 50 | 0.07 (0.05 to 0.10) | 0 | 21 |
| ridge | random | 50 | -0.05 (-0.17 to 0.09) | 29 | 20 |
| all | random | 250 | -0.19 (-0.23 to -0.16) | 147 | 58 |

## medium budget, shipped arm

| Problem | Method | Studies | Short of the best (points) | True gain (%) | Claimed (%) | Claimed / true | Overstated | Worse than today | Combinations |
|---|---|---|---|---|---|---|---|---|---|
| far | evolvekit | 50 | 0.23 (0.18 to 0.29) | 5.72 (5.66 to 5.77) | 5.96 | 1.04 | 0 % | 0 % | 71 |
| far | optuna | 50 | 0.41 (0.30 to 0.52) | 5.55 (5.44 to 5.66) | 5.90 | 1.06 | 0 % | 0 % | 71 |
| far | random | 50 | 0.61 (0.53 to 0.70) | 5.34 (5.26 to 5.43) | 5.40 | 1.01 | 0 % | 0 % | 71 |
| many | evolvekit | 50 | 0.20 (0.16 to 0.25) | 3.23 (3.18 to 3.27) | 3.57 | 1.11 | 0 % | 0 % | 71 |
| many | optuna | 50 | 0.17 (0.13 to 0.22) | 3.26 (3.22 to 3.30) | 3.61 | 1.11 | 0 % | 0 % | 71 |
| many | random | 50 | 0.28 (0.23 to 0.34) | 3.15 (3.10 to 3.20) | 3.33 | 1.06 | 0 % | 0 % | 71 |
| mature | evolvekit | 50 | 0.93 (0.86 to 1.01) | 0.44 (0.37 to 0.52) | 0.77 | 1.74 | 54 % | 2 % | 60 |
| mature | optuna | 50 | 0.87 (0.80 to 0.94) | 0.51 (0.43 to 0.57) | 0.77 | 1.51 | 52 % | 4 % | 60 |
| mature | random | 50 | 1.37 (1.37 to 1.38) | 0.00 (0.00 to 0.01) | 0.00 | n/a | 2 % | 0 % | 60 |
| nothing | evolvekit | 50 | 0.10 (0.06 to 0.13) | -0.10 (-0.13 to -0.06) | 0.29 | n/a | 80 % | 46 % | 46 |
| nothing | optuna | 50 | 0.07 (0.03 to 0.11) | -0.07 (-0.11 to -0.03) | 0.05 | n/a | 24 % | 24 % | 46 |
| nothing | random | 50 | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) | 0.00 | n/a | 0 % | 0 % | 46 |
| ridge | evolvekit | 50 | 0.51 (0.39 to 0.64) | 1.67 (1.53 to 1.79) | 1.91 | 1.15 | 12 % | 0 % | 68 |
| ridge | optuna | 50 | 0.41 (0.33 to 0.50) | 1.77 (1.68 to 1.85) | 2.10 | 1.19 | 8 % | 0 % | 68 |
| ridge | random | 50 | 0.50 (0.43 to 0.58) | 1.68 (1.60 to 1.75) | 1.76 | 1.05 | 4 % | 0 % | 68 |
| all | evolvekit | 250 | 0.40 (0.36 to 0.43) | 2.19 (2.16 to 2.23) | 2.50 | 1.14 | 29 % | 10 % | 63 |
| all | optuna | 250 | 0.39 (0.35 to 0.42) | 2.20 (2.17 to 2.23) | 2.49 | 1.13 | 17 % | 6 % | 63 |
| all | random | 250 | 0.55 (0.53 to 0.58) | 2.03 (2.01 to 2.06) | 2.10 | 1.03 | 1 % | 0 % | 63 |

| Problem | Against | Studies | evolvekit's regret minus theirs (points) | evolvekit nearer | evolvekit further |
|---|---|---|---|---|---|
| far | optuna | 50 | -0.18 (-0.30 to -0.05) | 29 | 17 |
| many | optuna | 50 | 0.03 (-0.04 to 0.10) | 18 | 22 |
| mature | optuna | 50 | 0.07 (-0.02 to 0.15) | 19 | 23 |
| nothing | optuna | 50 | 0.03 (-0.03 to 0.08) | 10 | 20 |
| ridge | optuna | 50 | 0.10 (-0.05 to 0.27) | 18 | 25 |
| all | optuna | 250 | 0.01 (-0.04 to 0.06) | 94 | 107 |
| far | random | 50 | -0.38 (-0.46 to -0.29) | 45 | 1 |
| many | random | 50 | -0.08 (-0.15 to -0.02) | 24 | 16 |
| mature | random | 50 | -0.44 (-0.51 to -0.37) | 45 | 1 |
| nothing | random | 50 | 0.10 (0.06 to 0.13) | 0 | 23 |
| ridge | random | 50 | 0.01 (-0.13 to 0.17) | 27 | 23 |
| all | random | 250 | -0.16 (-0.20 to -0.12) | 141 | 64 |

## long budget, full arm

| Problem | Method | Studies | Short of the best (points) | True gain (%) | Claimed (%) | Claimed / true | Overstated | Worse than today | Combinations |
|---|---|---|---|---|---|---|---|---|---|
| far | evolvekit | 50 | 0.15 (0.12 to 0.18) | 5.81 (5.77 to 5.84) | 6.19 | 1.07 | 0 % | 0 % | 160 |
| far | optuna | 50 | 0.37 (0.26 to 0.48) | 5.59 (5.47 to 5.70) | 6.03 | 1.08 | 0 % | 0 % | 160 |
| far | random | 50 | 0.44 (0.38 to 0.50) | 5.52 (5.45 to 5.58) | 5.62 | 1.02 | 0 % | 0 % | 160 |
| many | evolvekit | 50 | 0.12 (0.10 to 0.15) | 3.31 (3.28 to 3.33) | 3.77 | 1.14 | 0 % | 0 % | 160 |
| many | optuna | 50 | 0.14 (0.10 to 0.17) | 3.30 (3.26 to 3.33) | 3.74 | 1.14 | 0 % | 0 % | 160 |
| many | random | 50 | 0.23 (0.19 to 0.28) | 3.20 (3.15 to 3.24) | 3.45 | 1.08 | 0 % | 0 % | 160 |
| mature | evolvekit | 50 | 0.43 (0.38 to 0.50) | 0.94 (0.88 to 1.00) | 1.39 | 1.48 | 48 % | 0 % | 162 |
| mature | optuna | 50 | 0.65 (0.59 to 0.70) | 0.73 (0.67 to 0.78) | 1.22 | 1.68 | 64 % | 0 % | 162 |
| mature | random | 50 | 1.37 (1.37 to 1.38) | 0.00 (0.00 to 0.01) | 0.00 | n/a | 2 % | 0 % | 162 |
| nothing | evolvekit | 50 | 0.06 (0.04 to 0.08) | -0.06 (-0.08 to -0.04) | 0.45 | n/a | 96 % | 48 % | 160 |
| nothing | optuna | 50 | 0.18 (0.15 to 0.21) | -0.18 (-0.21 to -0.15) | 0.36 | n/a | 92 % | 86 % | 160 |
| nothing | random | 50 | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) | 0.00 | n/a | 0 % | 0 % | 160 |
| ridge | evolvekit | 50 | 0.30 (0.22 to 0.39) | 1.88 (1.79 to 1.96) | 2.28 | 1.21 | 8 % | 0 % | 160 |
| ridge | optuna | 50 | 0.36 (0.28 to 0.44) | 1.82 (1.74 to 1.90) | 2.27 | 1.25 | 12 % | 0 % | 160 |
| ridge | random | 50 | 0.42 (0.35 to 0.50) | 1.75 (1.68 to 1.83) | 1.90 | 1.08 | 6 % | 0 % | 160 |
| all | evolvekit | 250 | 0.21 (0.19 to 0.24) | 2.38 (2.35 to 2.40) | 2.82 | 1.19 | 30 % | 10 % | 160 |
| all | optuna | 250 | 0.34 (0.31 to 0.37) | 2.25 (2.22 to 2.28) | 2.72 | 1.21 | 34 % | 17 % | 160 |
| all | random | 250 | 0.49 (0.47 to 0.52) | 2.09 (2.07 to 2.12) | 2.19 | 1.05 | 2 % | 0 % | 160 |

| Problem | Against | Studies | evolvekit's regret minus theirs (points) | evolvekit nearer | evolvekit further |
|---|---|---|---|---|---|
| far | optuna | 50 | -0.22 (-0.34 to -0.11) | 27 | 16 |
| many | optuna | 50 | -0.01 (-0.06 to 0.04) | 17 | 16 |
| mature | optuna | 50 | -0.21 (-0.30 to -0.13) | 41 | 8 |
| nothing | optuna | 50 | -0.12 (-0.16 to -0.08) | 35 | 5 |
| ridge | optuna | 50 | -0.06 (-0.18 to 0.07) | 21 | 17 |
| all | optuna | 250 | -0.12 (-0.17 to -0.09) | 141 | 62 |
| far | random | 50 | -0.29 (-0.36 to -0.21) | 40 | 6 |
| many | random | 50 | -0.11 (-0.17 to -0.06) | 29 | 11 |
| mature | random | 50 | -0.94 (-1.00 to -0.88) | 50 | 0 |
| nothing | random | 50 | 0.06 (0.04 to 0.08) | 0 | 24 |
| ridge | random | 50 | -0.13 (-0.24 to -0.01) | 35 | 13 |
| all | random | 250 | -0.28 (-0.31 to -0.25) | 154 | 54 |

## long budget, shipped arm

| Problem | Method | Studies | Short of the best (points) | True gain (%) | Claimed (%) | Claimed / true | Overstated | Worse than today | Combinations |
|---|---|---|---|---|---|---|---|---|---|
| far | evolvekit | 50 | 0.16 (0.12 to 0.20) | 5.79 (5.75 to 5.83) | 6.12 | 1.06 | 0 % | 0 % | 130 |
| far | optuna | 50 | 0.38 (0.27 to 0.49) | 5.58 (5.47 to 5.69) | 5.99 | 1.07 | 0 % | 0 % | 130 |
| far | random | 50 | 0.50 (0.43 to 0.57) | 5.46 (5.39 to 5.53) | 5.55 | 1.02 | 0 % | 0 % | 130 |
| many | evolvekit | 50 | 0.14 (0.11 to 0.18) | 3.29 (3.26 to 3.32) | 3.74 | 1.14 | 0 % | 0 % | 137 |
| many | optuna | 50 | 0.14 (0.10 to 0.18) | 3.29 (3.25 to 3.33) | 3.72 | 1.13 | 0 % | 0 % | 137 |
| many | random | 50 | 0.26 (0.20 to 0.31) | 3.17 (3.12 to 3.23) | 3.42 | 1.08 | 0 % | 0 % | 137 |
| mature | evolvekit | 50 | 0.69 (0.59 to 0.78) | 0.69 (0.60 to 0.78) | 1.12 | 1.62 | 58 % | 0 % | 119 |
| mature | optuna | 50 | 0.69 (0.63 to 0.75) | 0.68 (0.62 to 0.74) | 1.09 | 1.60 | 58 % | 0 % | 119 |
| mature | random | 50 | 1.37 (1.37 to 1.38) | 0.00 (0.00 to 0.01) | 0.00 | n/a | 2 % | 0 % | 119 |
| nothing | evolvekit | 50 | 0.07 (0.05 to 0.09) | -0.07 (-0.09 to -0.05) | 0.35 | n/a | 88 % | 42 % | 78 |
| nothing | optuna | 50 | 0.16 (0.11 to 0.21) | -0.16 (-0.21 to -0.11) | 0.15 | n/a | 60 % | 58 % | 78 |
| nothing | random | 50 | 0.00 (0.00 to 0.00) | 0.00 (0.00 to 0.00) | 0.00 | n/a | 0 % | 0 % | 78 |
| ridge | evolvekit | 50 | 0.35 (0.27 to 0.45) | 1.82 (1.73 to 1.91) | 2.21 | 1.21 | 10 % | 0 % | 139 |
| ridge | optuna | 50 | 0.35 (0.27 to 0.43) | 1.83 (1.74 to 1.91) | 2.25 | 1.23 | 12 % | 0 % | 139 |
| ridge | random | 50 | 0.45 (0.38 to 0.53) | 1.73 (1.65 to 1.80) | 1.87 | 1.08 | 6 % | 0 % | 139 |
| all | evolvekit | 250 | 0.28 (0.26 to 0.31) | 2.31 (2.28 to 2.33) | 2.71 | 1.17 | 31 % | 8 % | 121 |
| all | optuna | 250 | 0.34 (0.31 to 0.38) | 2.24 (2.21 to 2.28) | 2.64 | 1.18 | 26 % | 12 % | 121 |
| all | random | 250 | 0.52 (0.49 to 0.54) | 2.07 (2.05 to 2.10) | 2.17 | 1.05 | 2 % | 0 % | 121 |

| Problem | Against | Studies | evolvekit's regret minus theirs (points) | evolvekit nearer | evolvekit further |
|---|---|---|---|---|---|
| far | optuna | 50 | -0.22 (-0.33 to -0.10) | 25 | 16 |
| many | optuna | 50 | 0.00 (-0.05 to 0.06) | 18 | 19 |
| mature | optuna | 50 | -0.01 (-0.12 to 0.10) | 25 | 22 |
| nothing | optuna | 50 | -0.09 (-0.14 to -0.04) | 20 | 10 |
| ridge | optuna | 50 | 0.00 (-0.12 to 0.13) | 21 | 20 |
| all | optuna | 250 | -0.06 (-0.10 to -0.02) | 109 | 87 |
| far | random | 50 | -0.34 (-0.41 to -0.25) | 43 | 5 |
| many | random | 50 | -0.11 (-0.18 to -0.05) | 31 | 11 |
| mature | random | 50 | -0.69 (-0.78 to -0.60) | 50 | 0 |
| nothing | random | 50 | 0.07 (0.05 to 0.09) | 0 | 21 |
| ridge | random | 50 | -0.10 (-0.22 to 0.03) | 32 | 14 |
| all | random | 250 | -0.23 (-0.27 to -0.19) | 156 | 51 |

## evolvekit's final check

| Budget | Problem | Studies | use | keep | worse | Stayed on today's | use without a gain | Real gains that got use | Search claimed (%) | Check measured (%) | True (%) | Ended early |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| short | far | 50 | 50 | 0 | 0 | 0 | 0 | 50 of 50 | 5.58 | 5.53 | 5.46 | 1 |
| short | many | 50 | 50 | 0 | 0 | 0 | 0 | 50 of 50 | 3.25 | 2.99 | 3.00 | 4 |
| short | mature | 50 | 25 | 22 | 0 | 3 | 0 | 25 of 40 | 0.56 | 0.29 | 0.29 | 33 |
| short | nothing | 50 | 1 | 20 | 10 | 19 | 1 | 0 of 0 | 0.32 | -0.12 | -0.13 | 46 |
| short | ridge | 50 | 41 | 9 | 0 | 0 | 0 | 41 of 50 | 1.50 | 1.29 | 1.31 | 12 |
| short | all | 250 | 167 | 51 | 10 | 22 | 1 | 166 of 190 | 2.42 | 2.19 | 2.18 | 96 |
| medium | far | 50 | 50 | 0 | 0 | 0 | 0 | 50 of 50 | 5.96 | 5.79 | 5.72 | 1 |
| medium | many | 50 | 50 | 0 | 0 | 0 | 0 | 50 of 50 | 3.57 | 3.24 | 3.23 | 5 |
| medium | mature | 50 | 39 | 11 | 0 | 0 | 1 | 38 of 45 | 0.77 | 0.43 | 0.44 | 22 |
| medium | nothing | 50 | 1 | 32 | 9 | 8 | 1 | 0 of 0 | 0.35 | -0.11 | -0.11 | 46 |
| medium | ridge | 50 | 44 | 6 | 0 | 0 | 0 | 44 of 50 | 1.91 | 1.68 | 1.67 | 5 |
| medium | all | 250 | 184 | 49 | 9 | 8 | 2 | 182 of 195 | 2.58 | 2.28 | 2.26 | 79 |
| long | far | 50 | 50 | 0 | 0 | 0 | 0 | 50 of 50 | 6.12 | 5.88 | 5.79 | 39 |
| long | many | 50 | 50 | 0 | 0 | 0 | 0 | 50 of 50 | 3.74 | 3.29 | 3.29 | 29 |
| long | mature | 50 | 44 | 6 | 0 | 0 | 0 | 44 of 50 | 1.12 | 0.67 | 0.69 | 34 |
| long | nothing | 50 | 1 | 40 | 4 | 5 | 1 | 0 of 0 | 0.39 | -0.05 | -0.08 | 50 |
| long | ridge | 50 | 45 | 5 | 0 | 0 | 0 | 45 of 50 | 2.21 | 1.86 | 1.82 | 31 |
| long | all | 250 | 190 | 51 | 4 | 5 | 1 | 189 of 200 | 2.76 | 2.38 | 2.35 | 183 |

## What ending early costs evolvekit's search

| Budget | Problem | Studies | Ended early | Short of the best, as shipped | Without the early stop | What ending early cost (points) | Runs, as shipped | Runs without |
|---|---|---|---|---|---|---|---|---|
| short | far | 50 | 1 | 0.50 | 0.48 | 0.02 (0.00 to 0.05) | 179 | 180 |
| short | many | 50 | 4 | 0.43 | 0.41 | 0.02 (0.00 to 0.05) | 183 | 186 |
| short | mature | 50 | 33 | 1.10 | 1.01 | 0.09 (0.05 to 0.14) | 139 | 181 |
| short | nothing | 50 | 46 | 0.08 | 0.10 | -0.03 (-0.05 to 0.00) | 117 | 180 |
| short | ridge | 50 | 12 | 0.87 | 0.83 | 0.04 (0.01 to 0.08) | 169 | 180 |
| short | all | 250 | 96 | 0.60 | 0.57 | 0.03 (0.01 to 0.05) | 157 | 182 |
| medium | far | 50 | 1 | 0.23 | 0.23 | 0.00 (0.00 to 0.00) | 356 | 357 |
| medium | many | 50 | 5 | 0.20 | 0.20 | 0.00 (0.00 to 0.00) | 356 | 364 |
| medium | mature | 50 | 22 | 0.93 | 0.85 | 0.09 (0.04 to 0.14) | 302 | 355 |
| medium | nothing | 50 | 46 | 0.10 | 0.07 | 0.03 (0.01 to 0.05) | 233 | 351 |
| medium | ridge | 50 | 5 | 0.51 | 0.46 | 0.06 (0.00 to 0.13) | 342 | 353 |
| medium | all | 250 | 79 | 0.40 | 0.36 | 0.03 (0.02 to 0.05) | 318 | 356 |
| long | far | 50 | 39 | 0.16 | 0.15 | 0.01 (-0.00 to 0.03) | 653 | 802 |
| long | many | 50 | 29 | 0.14 | 0.12 | 0.02 (0.00 to 0.04) | 689 | 800 |
| long | mature | 50 | 34 | 0.69 | 0.43 | 0.25 (0.17 to 0.33) | 599 | 814 |
| long | nothing | 50 | 50 | 0.07 | 0.06 | 0.01 (-0.02 to 0.03) | 392 | 802 |
| long | ridge | 50 | 31 | 0.35 | 0.30 | 0.06 (0.02 to 0.10) | 699 | 802 |
| long | all | 250 | 183 | 0.28 | 0.21 | 0.07 (0.05 to 0.09) | 606 | 804 |

## Which operator proposed the final combination

| Budget | Arm | Studies | human-seed | param_cross | param_lhs | param_local | param_tpe |
|---|---|---|---|---|---|---|---|
| short | full | 250 | 9 | 21 | 8 | 164 | 48 |
| short | shipped | 250 | 22 | 17 | 6 | 160 | 45 |
| medium | full | 250 | 5 | 38 | 7 | 143 | 57 |
| medium | shipped | 250 | 8 | 32 | 6 | 148 | 56 |
| long | full | 250 | 2 | 37 | 0 | 135 | 76 |
| long | shipped | 250 | 5 | 36 | 0 | 149 | 60 |
