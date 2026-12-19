class ToolError(Exception):
    """A failure the LLM (or a person) can act on: what went wrong, then how to correct it."""

    def __init__(self, message: str, hint: str = ""):
        self.message = message
        self.hint = hint
        super().__init__(f"{message} {hint}".strip())
