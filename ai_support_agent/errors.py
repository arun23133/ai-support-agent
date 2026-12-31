"""Typed errors raised by the AI Support Agent platform."""


class SupportAgentError(Exception):
    """Base error; ``status`` maps cleanly onto HTTP responses."""

    status = 400


class ValidationError(SupportAgentError):
    status = 422


class NotFoundError(SupportAgentError):
    status = 404


class ConflictError(SupportAgentError):
    status = 409
