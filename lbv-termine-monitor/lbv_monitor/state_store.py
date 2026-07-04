"""Persistiert den zuletzt gemeldeten Termin lokal (Anforderung 5).

Ohne diesen Speicher würde das Skript bei jedem Durchlauf erneut eine
Telegram-Nachricht für denselben, bereits bekannten Termin verschicken.
Die Datei wird atomar geschrieben (erst in eine .tmp-Datei, dann
umbenannt), damit ein Absturz mitten im Schreibvorgang nicht zu einer
korrupten/halb geschriebenen JSON-Datei führt.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import date
from pathlib import Path
from typing import Optional

from .models import Appointment

logger = logging.getLogger("lbv_monitor.state")


class StateStore:
    def __init__(self, state_file: Path):
        self.state_file = state_file

    def load(self) -> Optional[Appointment]:
        if not self.state_file.exists():
            return None
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            return Appointment.from_state_dict(data)
        except (json.JSONDecodeError, KeyError, ValueError) as exc:
            logger.warning(
                "Zustandsdatei %s konnte nicht gelesen werden (%s). "
                "Ignoriere gespeicherten Zustand und starte neu.",
                self.state_file,
                exc,
            )
            return None

    def save(self, appointment: Appointment) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = self.state_file.with_suffix(".tmp")
        tmp_file.write_text(
            json.dumps(appointment.to_state_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp_file, self.state_file)
        logger.debug("Zustand gespeichert: %s", appointment.identity())

    def should_notify(self, candidate: Appointment) -> bool:
        """Entscheidet, ob für `candidate` eine neue Benachrichtigung nötig ist.

        Regel (siehe Anforderung): benachrichtige, wenn
        - noch nie ein Termin gemeldet wurde, ODER
        - der zuvor gemeldete Termin bereits in der Vergangenheit liegt
          (also ohnehin nicht mehr buchbar/aktuell ist), ODER
        - der neue Termin FRÜHER liegt als der zuletzt gemeldete.
        Ist der neue Termin gleich oder später als der zuletzt gemeldete,
        wurde er bereits (oder ein besserer) gemeldet -> keine erneute
        Benachrichtigung.
        """
        last = self.load()
        if last is None:
            return True
        if last.appointment_date < date.today():
            return True
        if candidate.appointment_date < last.appointment_date:
            return True
        if (
            candidate.appointment_date == last.appointment_date
            and candidate.identity() != last.identity()
        ):
            # Gleicher Tag, aber z.B. eine frühere Uhrzeit oder ein anderer
            # Standort -> ebenfalls als (leicht) verbesserten Fund werten.
            return candidate.time is not None and (
                last.time is None or candidate.time < last.time
            )
        return False
