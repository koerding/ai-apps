#!/usr/bin/env python3
import json
import os
import hashlib
from datetime import date, timedelta
from http.server import HTTPServer, SimpleHTTPRequestHandler
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

BASE_URL = "https://www.federalregister.gov/api/v1/documents.json"
STATIC_DIR = os.path.join(os.path.dirname(__file__), "public")
CACHE_PATH = os.path.join(os.path.dirname(__file__), "score_cache.json")
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o")
OPENAI_ENDPOINT = "https://api.openai.com/v1/chat/completions"

score_cache = {}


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
    load_env_file(os.path.join(here, ".env"))
    load_env_file(os.path.join(here, "..", ".env"))


def load_cache() -> None:
    global score_cache
    if not os.path.exists(CACHE_PATH):
        score_cache = {}
        return
    try:
        with open(CACHE_PATH, "r", encoding="utf-8") as handle:
            score_cache = json.load(handle)
    except (OSError, json.JSONDecodeError):
        score_cache = {}


def save_cache() -> None:
    try:
        with open(CACHE_PATH, "w", encoding="utf-8") as handle:
            json.dump(score_cache, handle, indent=2)
    except OSError:
        return


def score_document(title: str, abstract: str) -> dict:
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set.")

    system_msg = (
        "You are a careful political science analyst. "
        "Given a policy document title and abstract, output JSON only with "
        "two fields: score (integer 1-10) and justification (1-2 sentences). "
        "Score 1 = left extreme, 10 = right extreme, by US standards. "
        "If unclear, use score 5 and say why. Return JSON only."
    )
    user_msg = f"Title: {title}\nAbstract: {abstract or 'None provided.'}"

    model = os.environ.get("OPENAI_MODEL", OPENAI_MODEL)
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.2,
        "max_tokens": 200,
    }

    req = Request(
        OPENAI_ENDPOINT,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )

    with urlopen(req, timeout=30) as resp:
        response_data = json.loads(resp.read().decode("utf-8"))

    content = (
        response_data.get("choices", [{}])[0]
        .get("message", {})
        .get("content", "")
    )

    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        parsed = {"score": 5, "justification": "Unable to parse model output."}

    score = parsed.get("score", 5)
    try:
        score = int(score)
    except (TypeError, ValueError):
        score = 5
    score = max(1, min(score, 10))

    justification = str(parsed.get("justification", "")).strip() or "No justification provided."

    return {"score": score, "justification": justification}


class AppHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=STATIC_DIR, **kwargs)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path in ("/api", "/api/fr"):
            return self.handle_api(parsed)
        if parsed.path == "/":
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path in ("/score", "/api/score"):
            return self.handle_score()
        self.send_response(404)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(json.dumps({"error": "Not Found"}).encode("utf-8"))

    def handle_api(self, parsed):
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

    def handle_score(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(body.decode("utf-8"))
        except json.JSONDecodeError:
            payload = {}

        title = str(payload.get("title", "")).strip()
        abstract = str(payload.get("abstract", "")).strip()
        document_number = str(payload.get("document_number", "")).strip()

        if not title and not abstract:
            self.send_response(400)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(json.dumps({"error": "Title or abstract required."}).encode("utf-8"))
            return

        if document_number:
            cache_key = document_number
        else:
            digest = hashlib.sha256(f"{title}\n{abstract}".encode("utf-8")).hexdigest()
            cache_key = digest

        if cache_key in score_cache:
            cached = score_cache[cache_key]
            response_payload = {
                "score": cached.get("score"),
                "justification": cached.get("justification", ""),
                "cached": True,
            }
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(json.dumps(response_payload).encode("utf-8"))
            return

        try:
            result = score_document(title, abstract)
        except Exception as exc:
            self.send_response(502)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(exc)}).encode("utf-8"))
            return

        score_cache[cache_key] = result
        save_cache()

        response_payload = {"cached": False, **result}
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(json.dumps(response_payload).encode("utf-8"))


def main():
    load_env()
    load_cache()
    port = int(os.environ.get("PORT", "8000"))
    server = HTTPServer(("", port), AppHandler)
    print(f"Penn AI Policy Digest running at http://localhost:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
