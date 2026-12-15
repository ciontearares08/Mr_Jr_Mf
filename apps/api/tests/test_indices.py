import math

import pytest

from api.satellite.indices import ndre, ndvi, ndwi, reci

# One hand-calculated example and the zero case for each index.


def test_ndvi() -> None:
    # (0.40 - 0.05) / (0.40 + 0.05) = 0.35 / 0.45
    assert ndvi(b8=0.40, b4=0.05) == pytest.approx(7 / 9)


def test_ndvi_is_none_when_both_bands_are_zero() -> None:
    assert ndvi(b8=0.0, b4=0.0) is None


def test_ndre() -> None:
    # (0.40 - 0.10) / (0.40 + 0.10) = 0.30 / 0.50
    assert ndre(b8a=0.40, b5=0.10) == pytest.approx(0.6)


def test_ndre_is_none_when_both_bands_are_zero() -> None:
    assert ndre(b8a=0.0, b5=0.0) is None


def test_reci() -> None:
    # 0.40 / 0.10 - 1
    assert reci(b8a=0.40, b5=0.10) == pytest.approx(3.0)


def test_reci_is_none_when_red_edge_is_zero() -> None:
    assert reci(b8a=0.40, b5=0.0) is None


def test_ndwi() -> None:
    # (0.40 - 0.20) / (0.40 + 0.20) = 0.20 / 0.60
    assert ndwi(b8a=0.40, b11=0.20) == pytest.approx(1 / 3)


def test_ndwi_is_none_when_both_bands_are_zero() -> None:
    assert ndwi(b8a=0.0, b11=0.0) is None


# A date where every pixel is masked gives NaN means; NaN cannot be sent as JSON.
@pytest.mark.parametrize("bad", [math.nan, math.inf, None, -0.01])
@pytest.mark.parametrize(
    "index",
    [
        lambda bad: ndvi(b8=bad, b4=0.05),
        lambda bad: ndre(b8a=0.40, b5=bad),
        lambda bad: reci(b8a=bad, b5=0.10),
        lambda bad: ndwi(b8a=0.40, b11=bad),
    ],
    ids=["ndvi", "ndre", "reci", "ndwi"],
)
def test_index_is_none_for_a_missing_nan_or_negative_band(index, bad) -> None:
    assert index(bad) is None
