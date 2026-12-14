import datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column

from api.db.base import Base


class SatelliteObservation(Base):
    """One Sentinel-2 image of a field: the mean of its clear pixels (S6-37).

    A cloudy date is stored too, so it is never downloaded again. Whether a
    date is clear is decided when it is read, from clear_fraction (see
    api.satellite.sentinel.MIN_CLEAR_FRACTION). The band means are kept so the
    indices can be computed again without a new download.
    """

    __tablename__ = "satellite_observations"

    field_id: Mapped[int] = mapped_column(
        ForeignKey("fields.id", ondelete="CASCADE"), primary_key=True
    )
    date: Mapped[datetime.date] = mapped_column(Date, primary_key=True)
    # The share of the field's area whose pixels were free of clouds, 0 to 1
    clear_fraction: Mapped[float] = mapped_column(Float, nullable=False)
    b04: Mapped[float | None] = mapped_column(Float)
    b05: Mapped[float | None] = mapped_column(Float)
    b08: Mapped[float | None] = mapped_column(Float)
    b8a: Mapped[float | None] = mapped_column(Float)
    b11: Mapped[float | None] = mapped_column(Float)
    # None when no pixel was clear, or a band mean was not usable
    ndvi: Mapped[float | None] = mapped_column(Float)
    ndre: Mapped[float | None] = mapped_column(Float)
    reci: Mapped[float | None] = mapped_column(Float)
    ndwi: Mapped[float | None] = mapped_column(Float)
    fetched_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
