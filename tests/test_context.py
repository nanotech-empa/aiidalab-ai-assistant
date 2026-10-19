from aiidalab_ai_assistant.context import retrieve


def test_retrieve_returns_relevant_memory_and_source():
    result = retrieve("Why is my process paused after SSH expired?")
    assert "Memory source" in result
    assert "SSH" in result
