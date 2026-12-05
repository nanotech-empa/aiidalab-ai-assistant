"""Launcher shown on the standard AiiDAlab Home page."""

from html import escape

import ipywidgets as ipw

__version__ = "0.4.0"


def get_start_widget(appbase, jupbase, notebase):
    url = escape(f"{appbase}/start.ipynb", quote=True)
    directory = escape(appbase.rstrip("/").rsplit("/", 1)[-1], quote=True)
    files = f"{escape(jupbase, quote=True)}/files/apps/{directory}"
    logo = f"{files}/aiidalab_ai_assistant/logo.png"
    return ipw.HTML(
        f'<a href="{url}" target="_blank" rel="noopener" '
        'style="display:inline-flex;align-items:center;gap:0.6em">'
        f'<img src="{logo}" width="64" height="64" alt="">Open AI Assistant</a>'
        f'<p><a href="{url}?feedback=1" target="_blank" rel="noopener">'
        'Give app feedback</a></p>'
    )
