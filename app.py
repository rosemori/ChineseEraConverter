"""Minimal web server and JSON API for the Chinese chronology converter."""

from __future__ import annotations

import argparse
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from era_converter import ConversionError, EraConverter, parse_western_date


STATIC_DIR = Path(__file__).with_name("static")
CONVERTER = EraConverter()


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def _json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        calendar = params.get("calendar", ["gregorian"])[0]
        if parsed.path == "/api/convert":
            self._run(lambda: CONVERTER.convert(params.get("q", [""])[0], calendar))
        elif parsed.path == "/api/reverse":
            self._run(lambda: CONVERTER.reverse_date(parse_western_date(params.get("date", params.get("year", [""]))[0]), calendar))
        elif parsed.path == "/api/health":
            self._json({"status": "ok", "era_count": len(CONVERTER.eras), "month_count": len(CONVERTER.months)})
        else:
            super().do_GET()

    def _run(self, operation) -> None:
        try:
            self._json(operation())
        except ConversionError as error:
            self._json({"status": "error", "message": str(error)}, 400)


def main() -> None:
    parser = argparse.ArgumentParser(description="中国历史纪年 ↔ 公元纪年转换器")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    print(f"打开 http://{args.host}:{args.port}")
    try:
        ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止。")


if __name__ == "__main__":
    main()
