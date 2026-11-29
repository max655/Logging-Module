"""Демо-сервіс B: «платежі». Надсилає текстові рядки через HTTP API та дублює їх у файл
(який можна імпортувати через веб-інтерфейс або scripts/import_file.py)."""
from __future__ import annotations

import os
import random
import time
from datetime import datetime, timezone

from demo_services.shipper import Shipper

SOURCE = "payments-service"


def make_line(rng: random.Random) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S,%f")[:-3]
    pid = rng.randint(100000, 999999)
    roll = rng.random()
    if roll < 0.60:
        return f"{ts} [INFO] {SOURCE}: Платіж {pid} проведено amount={rng.randint(10, 5000)} currency=UAH"
    if roll < 0.85:
        return f"{ts} [WARN] {SOURCE}: Повторна спроба платежу {pid} attempt={rng.randint(2, 4)}"
    if roll < 0.95:
        return f"{ts} [ERROR] {SOURCE}: Банк відхилив платіж {pid} code={rng.choice(['05', '51', '91'])}"
    if roll < 0.98:   # демонстрація маскування секретів
        return f"{ts} [INFO] {SOURCE}: Авторизація в банку user=svc password=hunter2 token=abc123def456"
    return "це некоректний рядок без часу та рівня"    # перевірка обробки помилок


def main() -> None:
    url = os.environ.get("LOG_URL", "http://logging-module:8000")
    shipper = Shipper(url, os.environ["INGEST_API_KEY"], kind="text")
    rng = random.Random()
    interval = float(os.environ.get("INTERVAL", 1.5))
    path = os.environ.get("LOG_FILE")
    while True:
        lines = [make_line(rng) for _ in range(rng.randint(1, 4))]
        for line in lines:
            shipper.emit(line)
        if path:
            with open(path, "a", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
        shipper.flush()
        time.sleep(interval)


if __name__ == "__main__":
    main()
