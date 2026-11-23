"""Synthetic-only MCP stdio subprocess for offline WEB-18 protocol acceptance.

Refuses execution unless invoked by the explicit CI smoke flag. No owner
Chrome, Netcup, real sites, account credentials or external requests.
"""
import os

from ai_agent_engine.browser_chatgpt_mcp import run_private_browser_mcp_stdio
from tests.test_browser_chatgpt_mcp import BrowserChatGPTMCPTests


def main():
    if os.environ.get("AE_WEB18_TEST_STDIO") != "1":
        raise SystemExit("TEST_STDIO_DISABLED")
    fixture = BrowserChatGPTMCPTests(
        methodName="test_real_mcp_protocol_tool_listing_and_lazy_session")
    fixture.setUp()
    try:
        session_factory, _ = fixture.make_factory()
        run_private_browser_mcp_stdio(session_factory)
    finally:
        fixture.tearDown()


if __name__ == "__main__":
    main()
