"""Wählt je nach SCRAPER_MODE die passende Scraping-Strategie.

- "http": ausschließlich requests + BeautifulSoup
- "browser": ausschließlich Playwright
- "auto": zuerst requests + BeautifulSoup versuchen; scheitert das (siehe
  RequiresBrowserError - z.B. JS-Anforderung oder Bot-Schutz), automatisch
  und transparent auf Playwright wechseln (Anforderung 2 & 3).
"""
from __future__ import annotations

import logging
from typing import List, Optional

from ..config import Config
from ..models import Appointment
from .browser_scraper import BrowserScraper
from .exceptions import RequiresBrowserError
from .http_scraper import HttpScraper

logger = logging.getLogger("lbv_monitor.scraper")


class AppointmentScraper:
    def __init__(self, config: Config, extra_no_slots_phrases: Optional[List[str]] = None):
        self.config = config
        self.extra_no_slots_phrases = extra_no_slots_phrases
        self.http_scraper = HttpScraper(
            timeout_seconds=config.request_timeout_seconds,
            max_retries=config.max_retries,
            backoff_base_seconds=config.retry_backoff_base_seconds,
        )
        self.browser_scraper = BrowserScraper(
            headless=config.headless,
            timeout_seconds=config.request_timeout_seconds,
            max_retries=config.max_retries,
            backoff_base_seconds=config.retry_backoff_base_seconds,
        )

    def fetch_appointments(self) -> List[Appointment]:
        mode = self.config.scraper_mode
        if mode == "http":
            return self.http_scraper.fetch_appointments(
                self.config.start_url, self.config.service_name, self.extra_no_slots_phrases
            )
        if mode == "browser":
            return self._fetch_with_browser()

        # auto
        try:
            logger.debug("SCRAPER_MODE=auto: versuche zunächst HTTP-Scraper.")
            return self.http_scraper.fetch_appointments(
                self.config.start_url, self.config.service_name, self.extra_no_slots_phrases
            )
        except RequiresBrowserError as exc:
            logger.info(
                "HTTP-Scraper reicht nicht aus (%s). Wechsle auf Playwright-Browser-Scraper.",
                exc,
            )
            return self._fetch_with_browser()

    def _fetch_with_browser(self) -> List[Appointment]:
        return self.browser_scraper.fetch_appointments(
            self.config.start_url,
            self.config.service_name,
            kategorie_id=self.config.kategorie_id,
            dienstleistung_id=self.config.dienstleistung_id,
            standort_id=self.config.standort_id,
            extra_no_slots_phrases=self.extra_no_slots_phrases,
        )
