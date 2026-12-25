"""One error type for business rules, so REST and MCP report failures the same way."""


class DomainError(Exception):
    def __init__(self, code: str, message: str, status: int = 409, details: list | None = None):
        super().__init__(message)
        self.code, self.message, self.status, self.details = code, message, status, details or []

    def as_dict(self) -> dict:
        return {"error": self.code, "message": self.message, "details": self.details}
