"""Простий тест навантаження: N потоків надсилають партії, потім міряємо читання.
python scripts/load_test.py --url http://localhost:8000 --threads 8 --batches 50 --batch-size 200"""
import argparse
import json
import os
import statistics
import threading
import time
import urllib.request
from datetime import datetime, timezone


def post(url, key, batch):
    req = urllib.request.Request(url + "/api/v1/logs", data=json.dumps(batch).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-API-Key": key})
    t = time.perf_counter()
    with urllib.request.urlopen(req) as r:
        r.read()
    return time.perf_counter() - t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--batches", type=int, default=50)
    ap.add_argument("--batch-size", type=int, default=200)
    a = ap.parse_args()
    ikey, rkey = os.environ["INGEST_API_KEY"], os.environ["READ_API_KEY"]
    lat, lock, run_id = [], threading.Lock(), int(time.time())

    def worker(w):
        for b in range(a.batches):
            now = datetime.now(timezone.utc).isoformat()
            batch = [{"timestamp": now, "level": "INFO", "source": f"load-{w}",
                      "message": f"load run {run_id} w{w} b{b} n{n}"} for n in range(a.batch_size)]
            d = post(a.url, ikey, batch)
            with lock:
                lat.append(d)

    t0 = time.perf_counter()
    ths = [threading.Thread(target=worker, args=(w,)) for w in range(a.threads)]
    [t.start() for t in ths]; [t.join() for t in ths]
    total = a.threads * a.batches * a.batch_size
    el = time.perf_counter() - t0
    lat.sort()
    print(f"записано {total} логів за {el:.1f} с ({total / el:.0f}/с); "
          f"p50={statistics.median(lat)*1000:.0f} мс p95={lat[int(len(lat)*.95)-1]*1000:.0f} мс")
    req = urllib.request.Request(a.url + f"/api/v1/logs?q=run%20{run_id}&page_size=50",
                                 headers={"X-API-Key": rkey})
    t = time.perf_counter()
    with urllib.request.urlopen(req) as r:
        total_found = json.load(r)["total"]
    print(f"пошук: знайдено {total_found} за {(time.perf_counter()-t)*1000:.0f} мс")


if __name__ == "__main__":
    main()
