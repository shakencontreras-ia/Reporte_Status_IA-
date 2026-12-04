"""Ventanas de tiempo y utilidades de fechas compartidas por el análisis."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from enum import StrEnum

import pandas as pd

#: Hasta este largo, los gráficos se agrupan por día; por encima, por semana.
DAILY_MAX_DAYS = 15


class Granularity(StrEnum):
    DAY = "D"
    WEEK = "W-SUN"

    @property
    def label(self) -> str:
        return "día" if self is Granularity.DAY else "semana"


@dataclass(frozen=True, slots=True)
class Period:
    """Intervalo semiabierto [start, end) en UTC."""

    start: datetime
    end: datetime

    @classmethod
    def last_days(cls, days: int, *, now: datetime) -> Period:
        return cls(start=now - timedelta(days=days), end=now)

    @classmethod
    def from_dates(cls, first: date, last: date, *, now: datetime, tz: tzinfo) -> Period:
        """Días calendario completos [first, last] en la zona `tz`, sin pasar de `now`."""
        start = datetime.combine(first, time.min, tzinfo=tz).astimezone(UTC)
        end = datetime.combine(last + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC)
        return cls(start=start, end=min(end, now))

    @property
    def days(self) -> int:
        """Duración en días, redondeada hacia arriba (un rango de hoy hasta ahora cuenta 1)."""
        return max(1, -((self.start - self.end) // timedelta(days=1)))

    @property
    def weeks(self) -> float:
        return (self.end - self.start) / timedelta(weeks=1)

    @property
    def granularity(self) -> Granularity:
        return Granularity.DAY if self.days <= DAILY_MAX_DAYS else Granularity.WEEK

    def buckets(self) -> pd.DatetimeIndex:
        """Inicio de cada día o semana del periodo (sin zona horaria, para graficar)."""
        return pd.period_range(
            self.start.replace(tzinfo=None), self.end.replace(tzinfo=None), freq=self.granularity
        ).start_time

    def previous(self) -> Period:
        return Period(start=self.start - (self.end - self.start), end=self.start)

    def mask(self, column: pd.Series) -> pd.Series:
        return column.ge(self.start) & column.lt(self.end)

    def trailing_windows(self, *, points: int, length_days: int) -> list[Period]:
        """`points` ventanas de `length_days`, que cierran cada semana hasta `end`."""
        return [
            Period.last_days(length_days, now=self.end - timedelta(weeks=offset))
            for offset in reversed(range(points))
        ]


def hours_between(start: pd.Series, end: pd.Series | pd.Timestamp) -> pd.Series:
    return (end - start).dt.total_seconds() / 3600


def bucket_start(timestamps: pd.Series, granularity: Granularity) -> pd.Series:
    """Inicio del día o de la semana (lunes) de cada fecha, sin zona horaria."""
    buckets: pd.Series = timestamps.dt.tz_localize(None).dt.to_period(granularity).dt.start_time
    return buckets
