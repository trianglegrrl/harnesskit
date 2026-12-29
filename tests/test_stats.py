"""The two statistics the export uses, checked from first principles."""

import pytest

from harnesskit import stats

Z = 1.959963984540054  # the 0.975 quantile of the standard normal


@pytest.mark.parametrize("k, n", [(0, 10), (1, 8), (7, 8), (10, 10), (50, 100), (3, 1000)])
def test_wilson_bounds_are_the_roots_of_the_score_equation(k, n):
    """Wilson's interval is every p with (k/n - p)^2 <= z^2 p (1 - p) / n."""
    low, high = stats.wilson(k, n)
    for bound in (low, high):
        assert (k / n - bound) ** 2 == pytest.approx(Z**2 * bound * (1 - bound) / n, abs=1e-12)
    assert 0 <= low <= k / n <= high <= 1


def test_wilson_at_the_edges():
    low, high = stats.wilson(0, 10)
    assert low == 0 and high == pytest.approx(Z**2 / (10 + Z**2))
    assert stats.wilson(0, 0) is None


@pytest.mark.parametrize("k, n", [(-1, 3), (4, 3)])
def test_wilson_refuses_impossible_counts(k, n):
    with pytest.raises(ValueError):
        stats.wilson(k, n)


@pytest.mark.parametrize(
    "b, c, p",
    [
        (1, 5, 2 * (1 + 6) / 2**6),  # C(6,0) + C(6,1)
        (5, 1, 2 * (1 + 6) / 2**6),
        (0, 10, 2 * 1 / 2**10),
        (2, 8, 2 * (1 + 10 + 45) / 2**10),
        (3, 3, 1.0),  # twice the lower tail passes 1
        (0, 0, 1.0),  # nothing discordant, no evidence
    ],
)
def test_mcnemar_is_the_two_sided_binomial_on_discordant_pairs(b, c, p):
    assert stats.mcnemar_exact(b, c) == p
