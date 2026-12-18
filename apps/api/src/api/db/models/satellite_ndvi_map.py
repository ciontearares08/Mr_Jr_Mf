import datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, LargeBinary, String, func
from sqlalchemy.orm import Mapped, mapped_column

from api.db.base import Base


class SatelliteNdviMap(Base):
    """Cached per-pixel Sentinel-2 NDVI PNG for one field and one clear date.

    Keyed by (field_id, date). outline_hash encodes both the render version and
    the field polygon WKB, so a changed field boundary or color ramp invalidates
    the cached image automatically.
    """

    __tablename__ = "satellite_ndvi_maps"

    field_id: Mapped[int] = mapped_column(
        ForeignKey("fields.id", ondelete="CASCADE"), primary_key=True
    )
    date: Mapped[datetime.date] = mapped_column(Date, primary_key=True)
    outline_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    png: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    fetched_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
