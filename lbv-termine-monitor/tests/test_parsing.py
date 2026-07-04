from datetime import date
from pathlib import Path

from lbv_monitor.scraper.parsing import find_available_appointments, page_has_no_slots

FIXTURES = Path(__file__).parent / "fixtures"


def _read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_page_has_no_slots_detects_known_phrase():
    html = _read("no_slots.html")
    assert page_has_no_slots(html) is True


def test_page_has_no_slots_is_false_when_slots_exist():
    html = _read("slots_available.html")
    assert page_has_no_slots(html) is False


def test_find_available_appointments_returns_earliest_first():
    html = _read("slots_available.html")
    appointments = find_available_appointments(html, "Fahrzeug ummelden", "https://example.test")

    assert len(appointments) > 0
    earliest = appointments[0]
    assert earliest.appointment_date == date(2099, 3, 15)
    assert earliest.time == "14:15"


def test_find_available_appointments_ignores_disabled_and_past_slots():
    html = _read("slots_available.html")
    appointments = find_available_appointments(html, "Fahrzeug ummelden", "https://example.test")

    assert all(a.appointment_date >= date.today() for a in appointments)
    assert all(a.time != "10:00" for a in appointments)


def test_find_available_appointments_empty_on_no_slots_page():
    html = _read("no_slots.html")
    appointments = find_available_appointments(html, "Fahrzeug ummelden", "https://example.test")
    assert appointments == []
