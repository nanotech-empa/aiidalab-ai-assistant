import io
import json
from unittest.mock import patch

from aiidalab_ai_assistant.client import ResponsesClient, ServiceConfig


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def test_responses_client_extracts_output_text():
    response = Response(json.dumps({"output_text": "Useful answer"}).encode())
    with patch("urllib.request.urlopen", return_value=response) as urlopen:
        result = ResponsesClient(ServiceConfig("secret", "test-model")).ask("i", "p")
    assert result == "Useful answer"
    request = urlopen.call_args.args[0]
    assert request.get_header("Authorization") == "Bearer secret"
    assert json.loads(request.data)["model"] == "test-model"


def test_config_rejects_insecure_remote_endpoint():
    try:
        ServiceConfig("secret", "model", "http://example.com/v1")
    except ValueError as exc:
        assert "HTTPS" in str(exc)
    else:
        raise AssertionError("Expected invalid endpoint")
