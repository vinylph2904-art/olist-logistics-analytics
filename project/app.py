"""WSGI entry point for the read-only Olist dashboard on Vercel."""

from http import HTTPStatus
from io import BytesIO
from urllib.parse import quote

from src.api.server import DashboardHandler


class WsgiDashboardRequest(DashboardHandler):
    """Provide the response methods used by the dashboard's HTTP handler."""

    def __init__(self, path):
        self.path = path
        self.wfile = BytesIO()
        self.response_headers = []

    def send_response(self, code, message=None):
        self.response_status = f"{code} {message or HTTPStatus(code).phrase}"

    def send_header(self, keyword, value):
        self.response_headers.append((keyword, value))

    def end_headers(self):
        pass

    def send_error(self, code, message=None, explain=None):
        self.send_json(code, {"error": message or HTTPStatus(code).phrase})


def app(environ, start_response):
    path = quote(environ.get("PATH_INFO") or "/")
    query = environ.get("QUERY_STRING", "")
    request = WsgiDashboardRequest(f"{path}?{query}" if query else path)
    method = environ["REQUEST_METHOD"]
    if method in ("GET", "HEAD"):
        request.do_GET()
    else:
        request.send_header("Allow", "GET, HEAD")
        request.send_error(HTTPStatus.METHOD_NOT_ALLOWED)
    start_response(request.response_status, request.response_headers)
    return [b"" if method == "HEAD" else request.wfile.getvalue()]
