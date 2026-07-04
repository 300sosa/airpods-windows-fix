"""Ausnahmen der Scraper-Schicht."""


class ScraperError(Exception):
    """Basisklasse für alle Scraper-Fehler."""


class RequiresBrowserError(ScraperError):
    """Signalisiert, dass die leichte HTTP-Anfrage nicht ausreicht

    (z.B. weil die Seite clientseitiges JavaScript zum Rendern des Kalenders
    benötigt, oder weil eine Bot-Schutzmaßnahme eine einfache Anfrage ohne
    echten Browser blockiert). Der Aufrufer (siehe scraper/__init__ bzw.
    monitor.py) fängt diese Ausnahme ab und wechselt automatisch auf den
    Playwright-basierten Browser-Scraper.
    """


class NavigationError(ScraperError):
    """Die Buchungsstrecke konnte nicht wie erwartet durchlaufen werden

    (z.B. weil ein erwarteter Link/Button/Selektor nicht gefunden wurde).
    Deutet meist auf eine Änderung am Seitenaufbau hin -> siehe README,
    Abschnitt "Wenn sich die Website ändert".
    """
