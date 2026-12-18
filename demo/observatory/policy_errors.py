"""Operator-facing errors for Task Execution."""


class ActionError(ValueError):
    """An expected failure described by a safe, operator-facing message."""
