"""Robuste, DOM-unabhängige Erkennung freier Termine.

Terminbuchungsseiten der öffentlichen Verwaltung ändern gelegentlich ihr
Layout, CSS-Klassennamen oder Wortlaut. Ein Scraper, der sich auf eine
einzige, starre CSS-Selector-Kette verlässt (z.B. "div.calendar > table >
tr:nth-child(3) > td:nth-child(2)"), bricht bei der kleinsten Änderung.

Deshalb arbeitet dieses Modul mit mehreren, voneinander unabhängigen
Heuristiken:

1. Text-Heuristik: Eine Liste bekannter "keine Termine frei"-Formulierungen
   wird gegen den gesamten sichtbaren Seitentext geprüft. Das ist die
   zuverlässigste Methode, weil solche Hinweistexte sich selten ändern und
   unabhängig vom HTML-Aufbau sind.
2. Struktur-Heuristik: Falls keine "keine Termine"-Formulierung gefunden
   wird, wird nach klickbaren Elementen (a/button/td/div) gesucht, deren
   Text oder Attribute ein Datum (TT.MM.JJJJ) bzw. eine Uhrzeit (HH:MM)
   enthalten UND die nicht als deaktiviert/ausgebucht markiert sind.

Beide Listen (Phrasen, Marker) lassen sich ohne Code-Änderung über die
.env-Datei erweitern (siehe NO_SLOTS_PHRASES) bzw. hier direkt anpassen,
falls sich herausstellt, dass die Website andere Formulierungen verwendet.
"""
from __future__ import annotations

import logging
import re
from datetime import date
from typing import List, Optional

from bs4 import BeautifulSoup, Tag

from ..models import Appointment

logger = logging.getLogger("lbv_monitor.parsing")

# Bekannte Formulierungen deutscher Terminbuchungssysteme für "kein Termin frei".
# Wird case-insensitiv als Teilstring gegen den gesamten Seitentext geprüft.
DEFAULT_NO_SLOTS_PHRASES = [
    "keine freien termine",
    "keine termine verfügbar",
    "keine termine frei",
    "zurzeit sind keine termine",
    "derzeit sind keine termine",
    "aktuell sind keine termine",
    "es sind aktuell keine termine",
    "es steht aktuell kein termin",
    "kein freier termin",
    "leider sind keine termine",
    "keine buchbaren termine",
    "no appointments available",
    "no available time slots",
]

# CSS-Klassen/Attribut-Fragmente, die typischerweise einen NICHT buchbaren
# Slot kennzeichnen (case-insensitiv als Teilstring geprüft).
NEGATIVE_MARKERS = [
    "disabled",
    "inactive",
    "belegt",
    "ausgebucht",
    "nicht-verfuegbar",
    "not-available",
    "unavailable",
    "gesperrt",
    "blocked",
]

DATE_PATTERN = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{2,4})\b")
TIME_PATTERN = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")


def page_has_no_slots(page_text: str, extra_phrases: Optional[List[str]] = None) -> bool:
    """True, wenn der Seitentext eine bekannte "keine Termine frei"-Formulierung enthält."""
    haystack = page_text.lower()
    phrases = list(DEFAULT_NO_SLOTS_PHRASES)
    if extra_phrases:
        phrases.extend(p.lower() for p in extra_phrases if p.strip())
    return any(phrase in haystack for phrase in phrases)


def _looks_disabled(tag: Tag) -> bool:
    if tag.has_attr("disabled"):
        return True
    class_and_id = " ".join(tag.get("class", []) + [tag.get("id", "")]).lower()
    return any(marker in class_and_id for marker in NEGATIVE_MARKERS)


def _parse_date(day: str, month: str, year: str) -> Optional[date]:
    try:
        year_int = int(year)
        if year_int < 100:
            year_int += 2000
        return date(year_int, int(month), int(day))
    except ValueError:
        return None


def find_available_appointments(
    html: str, service_name: str, source_url: str
) -> List[Appointment]:
    """Sucht im HTML nach buchbaren Terminen (Datum + optional Uhrzeit).

    Gibt eine (ggf. leere) Liste gefundener Termine zurück, sortiert nach
    Datum/Uhrzeit aufsteigend (frühester Termin zuerst).
    """
    soup = BeautifulSoup(html, "lxml")

    candidates: List[Tag] = soup.find_all(["a", "button", "td", "div", "li", "span"])
    found: List[Appointment] = []

    for tag in candidates:
        if _looks_disabled(tag):
            continue

        text = tag.get_text(" ", strip=True)
        attr_text = " ".join(
            str(tag.get(attr, "")) for attr in ("data-date", "data-day", "title", "value")
        )
        combined = f"{text} {attr_text}".strip()
        if not combined:
            continue

        date_match = DATE_PATTERN.search(combined)
        if not date_match:
            continue

        parsed_date = _parse_date(*date_match.groups())
        if parsed_date is None:
            continue

        # Termine aus der Vergangenheit sind Darstellungsartefakte
        # (z.B. eine Monatsübersicht), keine echten freien Termine.
        if parsed_date < date.today():
            continue

        time_match = TIME_PATTERN.search(combined)
        time_str = time_match.group(0) if time_match else None

        found.append(
            Appointment(
                service=service_name,
                appointment_date=parsed_date,
                time=time_str,
                location=None,
                url=source_url,
            )
        )

    # Duplikate entfernen (z.B. wenn Datum und Uhrzeit in verschachtelten
    # Tags mehrfach erfasst wurden) und nach frühestem Termin sortieren.
    unique = {appt.identity(): appt for appt in found}
    ordered = sorted(
        unique.values(), key=lambda a: (a.appointment_date, a.time or "99:99")
    )
    return ordered
