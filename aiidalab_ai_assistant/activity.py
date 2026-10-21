"""Visible request activity and follow-latest behavior for the shared chat."""

from pathlib import Path

import anywidget
import traitlets as tl


class ChatActivity(anywidget.AnyWidget):
    _esm = Path(__file__).with_name("activity.js")
    value = tl.Unicode("").tag(sync=True)
    busy = tl.Bool(False).tag(sync=True)
    started_at = tl.Float(0).tag(sync=True)
    follow = tl.Int(0).tag(sync=True)
