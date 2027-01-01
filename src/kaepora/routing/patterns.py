from __future__ import annotations

import re
from dataclasses import dataclass

from ..errors import ConfigurationError

__all__ = ["CallbackPattern"]

_PLACEHOLDER_SPLIT_RE = re.compile(r"(\{[^{}]*\})")


@dataclass(frozen=True, slots=True)
class _Placeholder:
    name: str
    wildcard: bool


@dataclass(frozen=True, slots=True)
class CallbackPattern:
    """Compile callback_data templates with {param} and {*param} captures.

    {param} matches one colon-delimited segment. {*param} matches the remaining text,
    including colons. Literal characters are regex-escaped. Invalid brace syntax or
    duplicate parameter names raise ConfigurationError at registration time.
    """

    raw: str
    _regex: re.Pattern[str] | None = None

    @classmethod
    def compile(cls, pattern: str) -> CallbackPattern:
        if not pattern:
            raise ConfigurationError("Callback pattern must not be empty.")

        if "{" not in pattern and "}" not in pattern:
            return cls(raw=pattern, _regex=None)

        tokens = _tokenize(pattern)
        _ensure_unique_names(tokens, pattern)
        return cls(raw=pattern, _regex=_build_regex(tokens))

    def match(self, data: str) -> dict[str, str] | None:
        if self._regex is None:
            return {} if data == self.raw else None

        matched = self._regex.match(data)
        return matched.groupdict() if matched is not None else None


def _tokenize(pattern: str) -> list[str | _Placeholder]:
    tokens: list[str | _Placeholder] = []

    for part in _PLACEHOLDER_SPLIT_RE.split(pattern):
        if not part:
            continue

        if part.startswith("{") and part.endswith("}"):
            tokens.append(_parse_placeholder(part, pattern))
        else:
            tokens.append(_validate_literal(part, pattern))

    return tokens


def _parse_placeholder(token: str, pattern: str) -> _Placeholder:
    inner = token[1:-1]
    wildcard = inner.startswith("*")
    name = inner[1:] if wildcard else inner

    if not name or not name.isascii() or not name.isidentifier():
        raise ConfigurationError(f"Invalid placeholder {token!r} in pattern {pattern!r}.")

    return _Placeholder(name=name, wildcard=wildcard)


def _validate_literal(text: str, pattern: str) -> str:
    if "{" in text or "}" in text:
        raise ConfigurationError(f"Invalid brace syntax in pattern {pattern!r}.")

    return text


def _ensure_unique_names(tokens: list[str | _Placeholder], pattern: str) -> None:
    seen: set[str] = set()

    for token in tokens:
        if not isinstance(token, _Placeholder):
            continue

        if token.name in seen:
            raise ConfigurationError(
                f"Duplicate parameter {token.name!r} in callback pattern {pattern!r}."
            )

        seen.add(token.name)


def _build_regex(tokens: list[str | _Placeholder]) -> re.Pattern[str]:
    parts = ["^"]

    for token in tokens:
        if isinstance(token, _Placeholder):
            expr = ".+" if token.wildcard else "[^:]+"
            parts.append(f"(?P<{token.name}>{expr})")
        else:
            parts.append(re.escape(token))

    parts.append("$")
    return re.compile("".join(parts))
