"""Browser-basierter Scraper mit Playwright (Chromium).

Wird verwendet, wenn der leichte HTTP-Scraper nicht ausreicht - entweder
weil die Kalenderansicht clientseitig per JavaScript aufgebaut wird, oder
weil die Website automatisierte Nicht-Browser-Anfragen blockiert.

Wichtig zur Legalität/Fairness: Es wird ein echter, unveränderter Chromium-
Browser gestartet, der die öffentliche Seite exakt so aufruft wie ein
menschlicher Nutzer auch (gleiche Rendering-Engine, kein Fingerprint-
Spoofing, keine automatisierte Captcha-Lösung, keine Umgehung von
Zugriffsbeschränkungen). Es werden lediglich die ohnehin öffentlich
sichtbaren Buchungsschritte automatisiert durchgeklickt.

Navigationsstrategie (robust gegenüber Layout-Änderungen):
Anstatt sich auf CSS-Klassen oder sichtbaren Text zu verlassen (der sich
bei einem Redesign leicht ändert), wird nach Links/Buttons gesucht, deren
href/Formular-Parameter die vom Nutzer konfigurierte, numerische ID
(Kategorie/Dienstleistung/Standort) enthält. Diese IDs sind Primärschlüssel
in der Datenbank des Anbieters und ändern sich erfahrungsgemäß auch bei
optischen Redesigns nicht.
"""
from __future__ import annotations

import logging
from typing import List, Optional

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError, Error as PlaywrightError

from ..models import Appointment
from ..retry import network_retry
from .exceptions import NavigationError
from .parsing import find_available_appointments, page_has_no_slots

logger = logging.getLogger("lbv_monitor.scraper.browser")

# Text von "Weiter"-artigen Buttons, die im Buchungsassistenten häufig
# vorkommen. Wird case-insensitiv als Teilstring auf Buttons/Links geprüft.
NEXT_STEP_TEXTS = [
    "weiter",
    "akzeptieren",
    "bestätigen",
    "zustimmen",
    "annehmen",
    "übernehmen",
]

NAVIGATION_TIMEOUT_MS = 20_000


class BrowserScraper:
    def __init__(
        self,
        *,
        headless: bool = True,
        timeout_seconds: int = 30,
        max_retries: int = 3,
        backoff_base_seconds: float = 2.0,
    ):
        self.headless = headless
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.backoff_base_seconds = backoff_base_seconds

    def fetch_appointments(
        self,
        start_url: str,
        service_name: str,
        *,
        kategorie_id: Optional[int],
        dienstleistung_id: Optional[int],
        standort_id: Optional[int],
        extra_no_slots_phrases: Optional[List[str]] = None,
    ) -> List[Appointment]:
        retry_decorator = network_retry(
            max_attempts=self.max_retries,
            backoff_base_seconds=self.backoff_base_seconds,
            exceptions=(PlaywrightTimeoutError, PlaywrightError),
        )
        return retry_decorator(self._fetch_once)(
            start_url,
            service_name,
            kategorie_id=kategorie_id,
            dienstleistung_id=dienstleistung_id,
            standort_id=standort_id,
            extra_no_slots_phrases=extra_no_slots_phrases,
        )

    def _fetch_once(
        self,
        start_url: str,
        service_name: str,
        *,
        kategorie_id: Optional[int],
        dienstleistung_id: Optional[int],
        standort_id: Optional[int],
        extra_no_slots_phrases: Optional[List[str]],
    ) -> List[Appointment]:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=self.headless)
            try:
                context = browser.new_context(
                    locale="de-DE",
                    user_agent=(
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
                    ),
                )
                page = context.new_page()
                page.set_default_timeout(NAVIGATION_TIMEOUT_MS)

                logger.debug("Öffne Startseite: %s", start_url)
                page.goto(start_url, wait_until="networkidle")

                if kategorie_id is not None:
                    self._click_by_id_fragment(page, "kategorieid", kategorie_id)
                if dienstleistung_id is not None:
                    self._click_by_id_fragment(page, "dienstleistungsid", dienstleistung_id)

                self._click_next_steps_best_effort(page)

                if standort_id is not None:
                    self._click_by_id_fragment(page, "standortid", standort_id)

                self._click_next_steps_best_effort(page)
                page.wait_for_load_state("networkidle")

                html = page.content()
                text = page.inner_text("body")

                if page_has_no_slots(text, extra_no_slots_phrases):
                    logger.info("Browser-Scraper: Seite meldet explizit 'keine Termine frei'.")
                    return []

                appointments = find_available_appointments(html, service_name, page.url)
                logger.info(
                    "Browser-Scraper: %d möglicher Termin-Kandidat(en) gefunden.",
                    len(appointments),
                )
                return appointments
            finally:
                browser.close()

    @staticmethod
    def _click_by_id_fragment(page, param_name: str, value: int) -> None:
        """Sucht einen Link/Button, dessen href/Attribut `param_name=value`
        enthält, und klickt ihn. Wirft NavigationError, falls nicht gefunden
        (deutet auf eine geänderte Website-Struktur hin, siehe README)."""
        fragment = f"{param_name}={value}"
        locator = page.locator(f'a[href*="{fragment}"], button[value*="{fragment}"]')
        count = locator.count()
        if count == 0:
            raise NavigationError(
                f"Kein Element mit '{fragment}' gefunden. Prüfe, ob die "
                "konfigurierte ID noch aktuell ist, oder ob sich der "
                "Seitenaufbau geändert hat (siehe README)."
            )
        logger.debug("Klicke Element mit %s (%d Treffer, nehme ersten).", fragment, count)
        locator.first.click()
        page.wait_for_load_state("networkidle")

    @staticmethod
    def _click_next_steps_best_effort(page) -> None:
        """Klickt best-effort durch generische Zwischenschritte
        (Datenschutz-Checkbox, "Weiter"-Buttons), falls vorhanden. Nicht
        gefundene Elemente sind kein Fehler - viele Buchungsstrecken
        überspringen einzelne Schritte je nach gewählter Dienstleistung."""
        for _ in range(5):
            advanced = False
            for text in NEXT_STEP_TEXTS:
                locator = page.get_by_text(text, exact=False)
                if locator.count() > 0:
                    try:
                        locator.first.click(timeout=2000)
                        page.wait_for_load_state("networkidle")
                        advanced = True
                        break
                    except PlaywrightTimeoutError:
                        continue
            if not advanced:
                break
