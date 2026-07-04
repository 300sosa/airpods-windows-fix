from datetime import date, timedelta
from pathlib import Path

from lbv_monitor.models import Appointment
from lbv_monitor.state_store import StateStore


def make_appt(days_from_today: int, time: str = "09:00") -> Appointment:
    return Appointment(
        service="Fahrzeug ummelden",
        appointment_date=date.today() + timedelta(days=days_from_today),
        time=time,
        location=None,
        url="https://example.test",
    )


def test_should_notify_true_when_no_state_yet(tmp_path: Path):
    store = StateStore(tmp_path / "state.json")
    assert store.should_notify(make_appt(10)) is True


def test_should_not_notify_same_appointment_again(tmp_path: Path):
    store = StateStore(tmp_path / "state.json")
    appt = make_appt(10)
    store.save(appt)
    assert store.should_notify(appt) is False


def test_should_notify_when_earlier_appointment_found(tmp_path: Path):
    store = StateStore(tmp_path / "state.json")
    store.save(make_appt(10))
    assert store.should_notify(make_appt(5)) is True


def test_should_not_notify_when_later_appointment_found(tmp_path: Path):
    store = StateStore(tmp_path / "state.json")
    store.save(make_appt(5))
    assert store.should_notify(make_appt(10)) is False


def test_should_notify_when_stored_appointment_is_in_the_past(tmp_path: Path):
    store = StateStore(tmp_path / "state.json")
    store.save(make_appt(-3))
    assert store.should_notify(make_appt(20)) is True


def test_state_persists_across_instances(tmp_path: Path):
    state_file = tmp_path / "state.json"
    StateStore(state_file).save(make_appt(7))
    reloaded = StateStore(state_file).load()
    assert reloaded is not None
    assert reloaded.appointment_date == date.today() + timedelta(days=7)


def test_corrupt_state_file_is_ignored(tmp_path: Path):
    state_file = tmp_path / "state.json"
    state_file.write_text("not valid json", encoding="utf-8")
    store = StateStore(state_file)
    assert store.load() is None
    assert store.should_notify(make_appt(1)) is True
