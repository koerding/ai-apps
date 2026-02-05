#!/usr/bin/env python3
import json
import os
from http.server import HTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse
from urllib.request import Request, urlopen

STATIC_DIR = os.path.join(os.path.dirname(__file__), "public")
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o")
OPENAI_ENDPOINT = "https://api.openai.com/v1/chat/completions"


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


def generate_story(keywords: list[str]) -> str:
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set.")

    system_msg = (
        "You are a speculative fiction writer. "
        "Write a vivid, coherent short story (400-700 words) about how AI, "
        "in the context of the provided three keywords, leads to the doom of mankind. "
        "Make it serious and haunting, not comedic. "
        "Include a clear causal chain and end with a chilling final paragraph."
    )
    user_msg = "Keywords: " + ", ".join(keywords)

    model = os.environ.get("OPENAI_MODEL", OPENAI_MODEL)
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg},
        ],
        "temperature": 0.7,
        "max_tokens": 900,
    }

    req = Request(
        OPENAI_ENDPOINT,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )

    with urlopen(req, timeout=60) as resp:
        response_data = json.loads(resp.read().decode("utf-8"))

    content = (
        response_data.get("choices", [{}])[0]
        .get("message", {})
        .get("content", "")
    )
    return content.strip()


class AppHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=STATIC_DIR, **kwargs)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path not in ("/story", "/api/story"):
            self.send_response(404)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(json.dumps({"error": "Not Found"}).encode("utf-8"))
            return

        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(body.decode("utf-8"))
        except json.JSONDecodeError:
            payload = {}

        keywords = payload.get("keywords") or []
        keywords = [str(k).strip() for k in keywords if str(k).strip()]
        keywords = keywords[:3]

        if len(keywords) != 3:
            self.send_response(400)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                json.dumps({"error": "Please provide exactly three keywords."}).encode("utf-8")
            )
            return

        try:
            story = generate_story(keywords)
        except Exception as exc:
            self.send_response(502)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(exc)}).encode("utf-8"))
            return

        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(json.dumps({"story": story}).encode("utf-8"))


def main():
    load_env()
    port = int(os.environ.get("PORT", "8002"))
    server = HTTPServer(("", port), AppHandler)
    print(f"Doom by AI running at http://localhost:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
