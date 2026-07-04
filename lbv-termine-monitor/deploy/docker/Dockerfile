# Basis-Image mit Python 3.12. Das offizielle Playwright-Python-Image bringt
# bereits Chromium + alle benötigten System-Bibliotheken mit, was den Build
# stark vereinfacht (kein manuelles Installieren von Font-/GTK-Paketen nötig).
FROM mcr.microsoft.com/playwright/python:v1.48.0-jammy

# Playwright-Image bringt Python 3 mit, aber nicht zwingend 3.12 - daher
# stellen wir sicher, dass python3.12 vorhanden ist.
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3.12 python3.12-venv \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN python3.12 -m pip install --no-cache-dir -r requirements.txt

COPY . .

# Läuft als eigener, unprivilegierter Nutzer statt root.
RUN useradd --create-home monitor \
    && mkdir -p /app/data /app/logs \
    && chown -R monitor:monitor /app
USER monitor

ENTRYPOINT ["python3.12", "main.py"]
