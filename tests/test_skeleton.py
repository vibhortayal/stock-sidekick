import sidekick
from sidekick.errors import ToolError


def test_package_imports():
    assert sidekick.__version__


def test_tool_error_joins_message_and_hint():
    assert str(ToolError("Unknown ticker.", "Use NVDA.")) == "Unknown ticker. Use NVDA."


def test_tool_error_without_hint():
    assert str(ToolError("Source did not answer.")) == "Source did not answer."
