"""Launcher shown on the standard AiiDAlab Home page."""

from html import escape

import ipywidgets as ipw

__version__ = "0.3.0"


def get_start_widget(appbase, jupbase, notebase):
    url = escape(f"{appbase}/start.ipynb", quote=True)
    return ipw.HTML(
        f'<a href="{url}" target="_blank" rel="noopener">Open AI Assistant</a>'
    )
