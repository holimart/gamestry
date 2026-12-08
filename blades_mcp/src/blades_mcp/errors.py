class RuleError(Exception):
    """A rules violation. The message explains which rule was broken."""

    def __init__(self, message: str, rule: str = ""):
        super().__init__(message)
        self.rule = rule

    def __str__(self) -> str:  # pragma: no cover - trivial
        base = super().__str__()
        return f"[rule: {self.rule}] {base}" if self.rule else base
