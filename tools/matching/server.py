"""A page on this computer to label one product at a time. Every answer is saved at once."""

import json
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .labels import LabelError, Labels
from .products import Product

PAGE = Path(__file__).with_name("page.html")


def _product(product: Product) -> dict:
    return asdict(product) | {"id": product.id}


def make_server(labels: Labels, port: int) -> HTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def _reply(self, status: int, content_type: str = "text/plain", body: bytes = b"") -> None:
            self.send_response(status)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path == "/":
                self._reply(200, "text/html", PAGE.read_bytes())
            elif self.path == "/cases":
                cases = [
                    {
                        "query": _product(case.query),
                        "options": [_product(option) for option in case.options],
                        "answer": answer,
                    }
                    for case, answer in zip(labels.cases, labels.answers, strict=True)
                ]
                self._reply(200, "application/json", json.dumps({"cases": cases}).encode())
            else:
                self._reply(404)

        def do_POST(self) -> None:
            # Read it even to refuse it: closing with unread data cuts the connection.
            data = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            # A page of another site cannot send this content type without permission.
            if self.path != "/answer" or self.headers.get_content_type() != "application/json":
                return self._reply(400)
            try:
                body = json.loads(data)
                labels.answer(body["case"], body["answer"])
            except (LabelError, KeyError, TypeError, ValueError) as error:
                return self._reply(400, body=str(error).encode())
            self._reply(204)

        def log_message(self, *_: object) -> None:
            pass

    return HTTPServer(("127.0.0.1", port), Handler)
