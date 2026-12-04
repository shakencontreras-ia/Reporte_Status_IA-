"""Ventanas de tiempo y utilidades de fechas compartidas por el análisis."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import pandas as pd


@dataclass(frozen=True, slots=True)
class Period:
    """Intervalo semiabierto [start, end) en UTC."""

    start: datetime
    end: datetime

    @classmethod
    def last_days(cls, days: int, *, now: datetime) -> Period:
        return cls(start=now - timedelta(days=days), end=now)

    @property
    def days(self) -> int:
        return (self.end - self.start).days

    @property
    def weeks(self) -> float:
        return max(1.0, (self.end - self.start) / timedelta(weeks=1))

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


def week_start(timestamps: pd.Series) -> pd.Series:
    """Lunes de la semana de cada fecha (sin zona horaria, para agrupar y graficar)."""
    weeks: pd.Series = timestamps.dt.tz_localize(None).dt.to_period("W-SUN").dt.start_time
    return weeks


def week_range(period: Period) -> pd.DatetimeIndex:
    return pd.period_range(
        period.start.replace(tzinfo=None), period.end.replace(tzinfo=None), freq="W-SUN"
    ).start_time
