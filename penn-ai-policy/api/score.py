import json
import os
import hashlib
from http.server import BaseHTTPRequestHandler
from urllib.request import Request, urlopen

OPENAI_ENDPOINT = "https://api.openai.com/v1/chat/completions"
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o")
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
    load_env_file(os.path.join(here, "..", ".env"))
    load_env_file(os.path.join(here, "..", "..", ".env"))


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


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        load_env()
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
        response_payload = {"cached": False, **result}
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(json.dumps(response_payload).encode("utf-8"))
