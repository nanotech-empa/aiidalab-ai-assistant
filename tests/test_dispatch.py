"""Application callbacks must support AiiDA's synchronous async bridge."""

import asyncio
import threading

import plumpy
import pytest

from aiidalab_ai_assistant.panel import AssistantPanel
from aiidalab_ai_assistant.sessions import SessionStore


def test_worker_dispatch_can_run_awaitable_on_widget_thread(tmp_path):
    if not hasattr(plumpy, "run_with_portal"):
        pytest.skip("This plumpy version predates the portal bridge")

    async def scenario():
        panel = AssistantPanel(store=SessionStore(tmp_path), autoconnect=False)
        owner = threading.get_ident()

        async def result():
            await asyncio.sleep(0)
            return "review prepared"

        def callback():
            assert threading.get_ident() == owner
            awaitable = result()
            try:
                return plumpy.run_until_complete(asyncio.get_running_loop(), awaitable)
            finally:
                awaitable.close()

        try:
            value = await asyncio.to_thread(panel._dispatch, callback)
            assert value == "review prepared"
        finally:
            panel.close()

    asyncio.run(scenario())
