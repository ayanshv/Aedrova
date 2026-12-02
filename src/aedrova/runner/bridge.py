"""The loopback socket for the run tools: the browser's bridge with its own actions and token."""

from aedrova.browser.bridge import BrowserBridge
from aedrova.runner.policy import ACTIONS


class RunBridge(BrowserBridge):
    actions = ACTIONS
    prefix = "RUN"
    module = "aedrova.runner.mcp_server"
    flag = "--run-mcp"
