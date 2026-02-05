import json
import os
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

BASE_URL = "https://www.federalregister.gov/api/v1/documents.json"


def load_env_file(path: str) -> None:
    if not os.path.exists(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
    except OSError:
        return


def load_env() -> None:
    here = os.path.dirname(__file__)
    load_env_file(os.path.join(here, "..", ".env"))
    load_env_file(os.path.join(here, "..", "..", ".env"))


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        load_env()
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        term = params.get("q", ["artificial intelligence"])[0]
        days_raw = params.get("days", ["30"])[0]
        per_page_raw = params.get("per_page", ["20"])[0]

        try:
            days = max(1, min(int(days_raw), 365))
        except ValueError:
            days = 30
        try:
            per_page = max(1, min(int(per_page_raw), 50))
        except ValueError:
            per_page = 20

        start_date = (date.today() - timedelta(days=days)).isoformat()

        query = [
            ("per_page", per_page),
            ("order", "newest"),
            ("conditions[term]", term),
            ("conditions[publication_date][gte]", start_date),
            ("fields[]", "title"),
            ("fields[]", "document_number"),
            ("fields[]", "publication_date"),
            ("fields[]", "type"),
            ("fields[]", "html_url"),
            ("fields[]", "pdf_url"),
            ("fields[]", "agencies"),
            ("fields[]", "abstract"),
            ("fields[]", "excerpts"),
        ]

        url = f"{BASE_URL}?{urlencode(query, doseq=True)}"
        req = Request(url, headers={"User-Agent": "penn-ai-policy-app/1.0"})

        try:
            with urlopen(req, timeout=30) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            self.send_response(502)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(exc)}).encode("utf-8"))
            return

        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(json.dumps(payload).encode("utf-8"))
