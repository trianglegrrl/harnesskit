"""The two statistics every export computes the same way, from counts."""

from __future__ import annotations

import math

_Z95 = 1.959963984540054  # the 0.975 quantile of the standard normal


def wilson(k: int, n: int, z: float = _Z95) -> tuple[float, float] | None:
    """Wilson score interval for k successes in n trials; None when n is 0.

    Wilson, E. B. (1927), J. Am. Stat. Assoc. 22:209. The bounds are
    (p + z^2/2n -+ z sqrt(p(1-p)/n + z^2/4n^2)) / (1 + z^2/n), with p = k/n.
    """
    if not 0 <= k <= n:
        raise ValueError(f"{k} successes in {n} trials")
    if n == 0:
        return None
    p = k / n
    centre = p + z * z / (2 * n)
    spread = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    scale = 1 + z * z / n
    low = 0.0 if k == 0 else (centre - spread) / scale
    high = 1.0 if k == n else (centre + spread) / scale
    return low, high


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p value from the two discordant counts.

    McNemar (1947), Psychometrika 12:153; exact form: under the null the
    smaller count is Binomial(b + c, 1/2), so p = min(1, 2 P(X <= min(b, c))).
    """
    n = b + c
    tail = sum(math.comb(n, i) for i in range(min(b, c) + 1))
    return min(1.0, 2 * tail / 2**n)
