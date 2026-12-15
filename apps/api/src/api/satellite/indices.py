"""Sentinel-2 vegetation indices for one field and one date.

Each function takes the mean L2A surface reflectance of two bands over the
field (0 to 1). The arguments are keyword-only, so two bands cannot be swapped
by mistake.

A function returns None instead of a number when the divisor is zero, or when
a band is missing, NaN or negative. The Statistical API gives NaN when every
pixel of a date is masked, and NaN cannot be sent as JSON. Reflectance is
never below zero, and a negative band pushes a normalized difference outside
-1 to 1.

The red-edge and water indices use B8A, the narrow near-infrared band, because
B5 and B11 are 20 m bands too. Only NDVI uses the 10 m bands B4 and B8.

Bands: B4 red, B5 red edge (705 nm), B8 near-infrared, B8A narrow
near-infrared (865 nm), B11 short-wave infrared (1610 nm).
"""

import math


def _usable(*bands: float | None) -> bool:
    return all(b is not None and math.isfinite(b) and b >= 0 for b in bands)


def _normalized_difference(a: float | None, b: float | None) -> float | None:
    if not _usable(a, b) or a + b == 0:
        return None
    return (a - b) / (a + b)


def ndvi(*, b8: float | None, b4: float | None) -> float | None:
    """NDVI = (B8 - B4) / (B8 + B4). Green biomass; saturates in a dense canopy."""
    return _normalized_difference(b8, b4)


def ndre(*, b8a: float | None, b5: float | None) -> float | None:
    """NDRE = (B8A - B5) / (B8A + B5). Chlorophyll; saturates later than NDVI."""
    return _normalized_difference(b8a, b5)


def reci(*, b8a: float | None, b5: float | None) -> float | None:
    """RECI = B8A / B5 - 1. Red-edge chlorophyll index (Gitelson et al., 2003).

    Same bands as NDRE, so the two can be compared. Not bounded above.
    """
    if not _usable(b8a, b5) or b5 == 0:
        return None
    return b8a / b5 - 1


def ndwi(*, b8a: float | None, b11: float | None) -> float | None:
    """NDWI = (B8A - B11) / (B8A + B11). Water in the leaves (Gao, 1996).

    Sentinel Hub calls this NIR-SWIR index NDMI. It is not McFeeters' NDWI
    (green and near-infrared), which maps open water.
    """
    return _normalized_difference(b8a, b11)
