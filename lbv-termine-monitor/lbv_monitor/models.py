"""Datenmodelle."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional, Dict, Any


@dataclass(frozen=True)
class Appointment:
    """Ein einzelner, auf der Website gefundener freier Termin."""

    service: str
    appointment_date: date
    time: Optional[str]  # z.B. "09:30", None falls auf der Seite nicht erkennbar
    location: Optional[str]
    url: str

    def identity(self) -> tuple:
        """Eindeutige Kennung eines Termins, um Duplikate zu erkennen."""
        return (self.service, self.appointment_date.isoformat(), self.time, self.location)

    def to_state_dict(self) -> Dict[str, Any]:
        return {
            "service": self.service,
            "date": self.appointment_date.isoformat(),
            "time": self.time,
            "location": self.location,
            "url": self.url,
            "notified_at": datetime.now().isoformat(timespec="seconds"),
        }

    @staticmethod
    def from_state_dict(data: Dict[str, Any]) -> "Appointment":
        return Appointment(
            service=data["service"],
            appointment_date=date.fromisoformat(data["date"]),
            time=data.get("time"),
            location=data.get("location"),
            url=data.get("url", ""),
        )
