"""Імпорт файлу логів через API:  python scripts/import_file.py FILE [--url URL] [--source NAME]
Ключ береться зі змінної INGEST_API_KEY."""
import argparse
import json
import os
import urllib.request
import uuid
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--source", default="")
    ap.add_argument("--format", default="auto", choices=["auto", "json", "text"])
    a = ap.parse_args()
    p = Path(a.file)
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in (("format", a.format), ("source", a.source)):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{p.name}"\r\n'
                  f'Content-Type: application/octet-stream\r\n\r\n').encode() + p.read_bytes() + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(a.url.rstrip("/") + "/api/v1/import", data=b"".join(parts), method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}",
                                          "X-API-Key": os.environ["INGEST_API_KEY"]})
    try:
        with urllib.request.urlopen(req) as r:
            print(json.dumps(json.load(r), ensure_ascii=False, indent=2))
    except urllib.error.HTTPError as e:
        print(e.code, e.read().decode())


if __name__ == "__main__":
    main()
