#!/usr/bin/env python3
"""Einstiegspunkt: startet den LBV-Termin-Monitor.

Aufruf:
    python main.py                  # nutzt .env im aktuellen Verzeichnis
    python main.py --env .env.prod  # alternative Konfigurationsdatei
    python main.py --once           # führt genau eine Prüfung aus und beendet sich
                                     # (nützlich für Cron/systemd-Timer, siehe README)
"""
from __future__ import annotations

import argparse
import logging
import sys

from lbv_monitor.config import ConfigError, load_config
from lbv_monitor.logging_setup import setup_logging
from lbv_monitor.monitor import run_forever, run_single_check
from lbv_monitor.scraper.facade import AppointmentScraper
from lbv_monitor.state_store import StateStore
from lbv_monitor.telegram_notifier import TelegramNotifier


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="LBV Hamburg Termin-Monitor")
    parser.add_argument(
        "--env", default=".env", help="Pfad zur .env-Konfigurationsdatei (Standard: .env)"
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Nur eine einzelne Prüfung durchführen und beenden (statt Dauerbetrieb)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    try:
        if args.once:
            config = load_config(args.env)
            setup_logging(config.log_file, config.log_level)
            scraper = AppointmentScraper(config)
            notifier = TelegramNotifier(
                config.telegram_bot_token,
                config.telegram_chat_id,
                timeout_seconds=config.request_timeout_seconds,
                max_retries=config.max_retries,
                backoff_base_seconds=config.retry_backoff_base_seconds,
            )
            store = StateStore(config.state_file)
            run_single_check(config, scraper, notifier, store)
        else:
            run_forever(args.env)
    except ConfigError as exc:
        print(f"Konfigurationsfehler: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        logging.getLogger("lbv_monitor").info("Beendet durch Nutzer (Strg+C).")
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
