"""Retry-/Backoff-Hilfsfunktionen für alle Netzwerkoperationen.

Sowohl der HTTP-Scraper, der Browser-Scraper als auch die Telegram-
Benachrichtigung können durch temporäre Netzwerkprobleme (Timeouts,
DNS-Fehler, 5xx-Antworten) fehlschlagen. Anstatt das Skript dann sofort
abstürzen zu lassen, wird die Operation mit exponentiellem Backoff
automatisch wiederholt (Anforderung 7: "Behandle Netzwerkfehler automatisch
mit Retry-Mechanismus").

Die eigentliche Wiederholungslogik übernimmt die bewährte Bibliothek
"tenacity". Diese Datei bündelt lediglich eine für dieses Projekt passend
vorkonfigurierte Version davon, damit der Rest des Codes nicht bei jedem
Aufruf erneut Attempts/Backoff/Exceptions konfigurieren muss.
"""
from __future__ import annotations

import logging
from typing import Callable, Type, Tuple

from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
    before_sleep_log,
)

logger = logging.getLogger("lbv_monitor.retry")


def network_retry(
    *,
    max_attempts: int,
    backoff_base_seconds: float,
    exceptions: Tuple[Type[BaseException], ...],
):
    """Erzeugt einen Retry-Decorator mit exponentiellem Backoff.

    Beispiel: 3 Versuche, Basis 2s -> Wartezeiten ca. 2s, 4s (max. 30s Deckel).
    Jeder erneute Versuch wird als WARNING geloggt, damit im Betrieb
    nachvollziehbar bleibt, wann und warum die Website nicht erreichbar war.
    """

    return retry(
        reraise=True,
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential(multiplier=backoff_base_seconds, min=1, max=30),
        retry=retry_if_exception_type(exceptions),
        before_sleep=before_sleep_log(logger, logging.WARNING),
    )
