from aiidalab_ai_assistant.rendering import render_text


def test_bold_app_link_preserves_the_session_and_continue_instruction():
    url = "../orca/orca.ipynb?assistant_session=example-session"
    text = render_text(f"**[Open ORCA]({url})**, then press **Continue**.")
    assert text == (
        f'<strong><a href="{url}" target="_blank" rel="noopener noreferrer">'
        "Open ORCA</a></strong>, then press <strong>Continue</strong>."
    )


def test_link_formatting_inside_inline_code_stays_literal():
    text = render_text("**Use `[example](../app)`**")
    assert text == "<strong>Use <code>[example](../app)</code></strong>"


def test_scientific_reply_formats_emphasis_code_and_tables():
    text = render_text(
        "**Paused**: inspect `process UUID`.\n\n"
        "| Model | State |\n|---|---|\n| Chain | **Ready** |"
    )
    assert "<strong>Paused</strong>" in text
    assert "<code>process UUID</code>" in text
    assert "<table" in text and "<strong>Ready</strong>" in text
    assert "**" not in text


def test_untrusted_html_urls_and_code_remain_inert():
    text = render_text(
        "<img src=x onerror=alert(1)> **<script>x</script>** [bad](javascript:alert) "
        "[ok](https://example.org/?q=%22)\n```html\n"
        "<script>danger()</script> [text](https://example.org/)\n```"
    )
    assert "<img" not in text and "<script>" not in text
    assert 'href="javascript:' not in text
    assert "&lt;script&gt;" in text
    assert text.count("<a ") == 1
    assert "[text](https://example.org/)" in text
    assert 'rel="noopener noreferrer"' in text


def test_markup_inside_url_is_not_reparsed_as_html():
    text = render_text("[record](https://example.org/?x=**label**)")
    assert "<strong>" not in text
    assert 'href="https://example.org/?x=**label**"' in text
