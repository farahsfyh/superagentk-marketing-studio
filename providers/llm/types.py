from dataclasses import dataclass


class ModelError(Exception):
    """A sanitized error code suitable for the usage ledger."""


@dataclass
class Usage:
    input_tokens: int | None = None
    output_tokens: int | None = None

    def set_counts(self, input_tokens, output_tokens):
        self.input_tokens = input_tokens if type(input_tokens) is int and input_tokens >= 0 else None
        self.output_tokens = output_tokens if type(output_tokens) is int and output_tokens >= 0 else None
