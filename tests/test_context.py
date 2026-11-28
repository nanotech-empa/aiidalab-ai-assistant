from aiidalab_ai_assistant.context import retrieve


def test_retrieve_returns_relevant_memory_and_source():
    result = retrieve("Why is my process paused after SSH expired?")
    assert "Memory source" in result
    assert "SSH" in result


def test_retrieval_uses_multiple_sources_and_skips_generic_words(tmp_path, monkeypatch):
    monkeypatch.setenv("AIIDALAB_ASSISTANT_MEMORY", str(tmp_path))
    (tmp_path / "one.md").write_text(
        "\n".join(f"# Quartzprobe {i}\nQuartzprobe fact." for i in range(8))
    )
    (tmp_path / "two.md").write_text("# Quartzprobe\nA second reference.")
    (tmp_path / "noise.md").write_text(
        "# Generic\nPlease can you tell me what you know."
    )
    result = retrieve("Please can you tell me about quartzprobe")
    assert "two.md@" in result and result.count("one.md@") <= 2
    assert "noise.md@" not in result
    assert retrieve("quartzprobe", limit=0) == ""


def test_private_checkout_excluded_by_default(tmp_path, monkeypatch):
    from pathlib import Path

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("AIIDALAB_ASSISTANT_MEMORY", raising=False)
    path = tmp_path / "opt/aiida-aiidalab-dev/aiida-aiidalab-dev/references"
    path.mkdir(parents=True)
    (path / "internal.md").write_text("# Syntheticprivatequery\nInternal text")
    assert "Internal text" not in retrieve("Syntheticprivatequery")
