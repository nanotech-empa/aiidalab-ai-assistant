import json
import stat
import subprocess
import sys

import pytest

from aiidalab_ai_assistant.connections import ConnectionStore
from aiidalab_ai_assistant.cscs import ENDPOINT, KIMI
from aiidalab_ai_assistant.panel import AssistantPanel
from aiidalab_ai_assistant.sessions import SessionStore


def test_credentials_are_private_and_scoped_to_provider_and_full_url(tmp_path):
    connections = ConnectionStore(tmp_path)
    connections.save("cscs", ENDPOINT, "synthetic-secret")
    assert stat.S_IMODE(connections.directory.stat().st_mode) == 0o700
    assert stat.S_IMODE(connections.path.stat().st_mode) == 0o600
    assert connections.get("cscs", ENDPOINT + "/") == "synthetic-secret"
    assert not connections.get("openai", ENDPOINT)
    assert not connections.get("cscs", "https://other.example/v1")
    assert not connections.get("cscs", ENDPOINT + "/other")
    with pytest.raises(ValueError):
        connections.save("cscs", "http://other.example/v1", "secret")
    # Another notebook kernel/interpreter reads the same private store.
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from aiidalab_ai_assistant.connections import ConnectionStore; "
            "import sys; s=ConnectionStore(sys.argv[1]); "
            "assert s.get('cscs',sys.argv[2]) == 'synthetic-secret'",
            str(tmp_path),
            ENDPOINT,
        ],
        check=False,
        capture_output=True,
    )
    assert result.returncode == 0


def test_handoff_reload_forget_and_history_boundaries(tmp_path):
    store = SessionStore(tmp_path)
    home = AssistantPanel(store=store, autoconnect=False)
    home.provider.value = "cscs"
    home.model.value = KIMI
    home.api_key.value = "synthetic-secret"
    assert home._client().key == "synthetic-secret"
    assert home.api_key.value == ""  # Not echoed into later widget state.
    orca = AssistantPanel(store=SessionStore(tmp_path), autoconnect=False)
    assert orca._client().key == "synthetic-secret"
    assert not orca.api_key.value
    assert orca.connection.get_title(0) == "Connection · saved"
    assert "synthetic-secret" not in json.dumps(store.settings(home.service.session_id))
    assert "synthetic-secret" not in store.path.read_bytes().decode(errors="ignore")
    store.delete_all()
    assert home._client().key == "synthetic-secret"
    orca.forget_connection.click()
    with pytest.raises(ValueError, match="Enter an API key"):
        home._client()
    assert not ConnectionStore(tmp_path).get("cscs", ENDPOINT)
    home.close()
    orca.close()


def test_endpoint_change_cannot_forward_a_key_to_another_server(tmp_path):
    panel = AssistantPanel(store=SessionStore(tmp_path), autoconnect=False)
    panel.provider.value = "cscs"
    panel.api_key.value = "unsaved-key"
    panel.endpoint.value = "https://other.example/v1"
    assert not panel.api_key.value
    with pytest.raises(ValueError, match="Enter an API key"):
        panel._client()
    panel.endpoint.value = ENDPOINT
    panel.api_key.value = "saved-key"
    panel._client()
    panel.endpoint.value = "https://other.example/v1"
    with pytest.raises(ValueError, match="Enter an API key"):
        panel._client()
    panel.endpoint.value = ENDPOINT
    assert panel._client().key == "saved-key"
    panel.provider.value = "anthropic"
    with pytest.raises(ValueError, match="Enter an API key"):
        panel._client()
    panel.provider.value = "cscs"
    assert panel._client().key == "saved-key"
    panel.close()
