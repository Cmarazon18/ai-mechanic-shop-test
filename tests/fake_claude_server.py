"""Pretends to be Anthropic's server, on this computer only, for the real `claude` program."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ERRORS = {
    401: ("authentication_error", "OAuth token has expired."),
    404: ("not_found_error", "model: unknown"),
    429: ("rate_limit_error", "This request would exceed your account's rate limit."),
    529: ("overloaded_error", "Overloaded"),
}


class FakeServer:
    """answer is what it sends back: a dictionary, text, or an error number."""

    def __init__(self, answer):
        self.answer = answer
        self.requests = []  # (headers, body) of every question asked
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("content-length", 0)))
                if self.path.split("?")[0] != "/v1/messages":
                    return self.send(200, "application/json", "{}")
                headers = {name.lower(): value for name, value in self.headers.items()}
                fake.requests.append((headers, json.loads(body)))
                if isinstance(fake.answer, int):
                    kind, message = ERRORS[fake.answer]
                    error = {"type": "error", "error": {"type": kind, "message": message}}
                    return self.send(fake.answer, "application/json", json.dumps(error))
                model = fake.requests[-1][1]["model"]
                self.send(200, "text/event-stream", stream(fake.answer, model))

            def send(self, code, kind, text):
                self.send_response(code)
                self.send_header("content-type", kind)
                self.send_header("content-length", str(len(text.encode())))
                self.end_headers()
                self.wfile.write(text.encode())

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *error):
        self.server.shutdown()
        self.server.server_close()


def stream(answer, model):
    """The reply in the piece-by-piece form the real server uses."""
    if isinstance(answer, dict):
        block = {"type": "tool_use", "id": "toolu_1", "name": "StructuredOutput", "input": {}}
        piece = {"type": "input_json_delta", "partial_json": json.dumps(answer)}
        stop = "tool_use"
    else:
        block = {"type": "text", "text": ""}
        piece = {"type": "text_delta", "text": answer}
        stop = "end_turn"
    message = {
        "id": "msg_1", "type": "message", "role": "assistant", "model": model, "content": [],
        "stop_reason": None, "stop_sequence": None,
        "usage": {"input_tokens": 1200, "output_tokens": 1},
    }  # fmt: skip
    events = [
        {"type": "message_start", "message": message},
        {"type": "content_block_start", "index": 0, "content_block": block},
        {"type": "content_block_delta", "index": 0, "delta": piece},
        {"type": "content_block_stop", "index": 0},
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop, "stop_sequence": None},
            "usage": {"output_tokens": 90},
        },
        {"type": "message_stop"},
    ]
    return "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events)
