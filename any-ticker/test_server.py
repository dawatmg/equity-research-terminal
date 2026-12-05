import json
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from server import ModelServer
from test_adapter import FakeClient


def test_http_model_and_download(tmp_path):
    server = ModelServer(("127.0.0.1", 0), root=tmp_path, client=FakeClient())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urlopen(base + "/") as response:
            assert b"SEC Equity Model" in response.read()
        request = Request(base + "/api/model", json.dumps({"ticker": "TGT", "price": 50}).encode(), {"Content-Type": "application/json"})
        with urlopen(request) as response:
            result = json.load(response)
        assert result["ok"] is True
        assert len(result["view"]["three_statement"]["years"]) == 5
        with urlopen(base + result["download"]) as response:
            assert response.read(2) == b"PK"
        bad = Request(base + "/api/model", json.dumps({"ticker": "../TGT", "price": 50}).encode(), {"Content-Type": "application/json"})
        try:
            urlopen(bad)
            assert False
        except HTTPError as error:
            assert error.code == 422
        assert len(list(tmp_path.glob("*/*.xlsx"))) == 1
    finally:
        server.shutdown()
        server.server_close()
