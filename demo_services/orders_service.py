"""Демо-сервіс A: «замовлення». Надсилає структуровані JSON-логи через HTTP API."""
from __future__ import annotations

import os
import random
import time
import uuid
from datetime import datetime, timezone

from demo_services.shipper import Shipper

SOURCE = "orders-service"


def make_record(rng: random.Random) -> dict:
    roll = rng.random()
    order_id = rng.randint(1000, 9999)
    base = {"timestamp": datetime.now(timezone.utc).isoformat(), "source": SOURCE,
            "order_id": order_id, "request_id": uuid.uuid4().hex[:12]}
    if roll < 0.65:
        return {**base, "level": "INFO", "message": f"Замовлення #{order_id} створено",
                "total": round(rng.uniform(10, 900), 2), "currency": "UAH"}
    if roll < 0.90:
        return {**base, "level": "WARNING", "message": f"Низький залишок товару для замовлення #{order_id}",
                "stock": rng.randint(0, 3)}
    if roll < 0.98:
        return {**base, "level": "ERROR", "message": f"Не вдалося обробити замовлення #{order_id}",
                "error": rng.choice(["timeout", "db_conflict", "invalid_address"])}
    # навмисно некоректний запис (без level) — перевіряє обробку помилок
    return {**base, "message": "запис без рівня"}


def main() -> None:
    url = os.environ.get("LOG_URL", "http://logging-module:8000")
    shipper = Shipper(url, os.environ["INGEST_API_KEY"], kind="json")
    rng = random.Random()
    interval = float(os.environ.get("INTERVAL", 1.0))
    while True:
        for _ in range(rng.randint(1, 5)):
            shipper.emit(make_record(rng))
        shipper.flush()
        time.sleep(interval)


if __name__ == "__main__":
    main()
