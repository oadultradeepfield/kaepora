from __future__ import annotations

import re
from dataclasses import dataclass

from ..errors import ConfigurationError

__all__ = ["CallbackPattern"]

_TOKEN_RE = re.compile(r"\{(\*?)([A-Za-z_][A-Za-z0-9_]*)\}")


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

        regex_parts: list[str] = ["^"]
        seen_names: set[str] = set()
        cursor = 0

        for match in _TOKEN_RE.finditer(pattern):
            literal = pattern[cursor : match.start()]
            if "{" in literal or "}" in literal:
                raise ConfigurationError(f"Invalid brace syntax in pattern {pattern!r}.")

            regex_parts.append(re.escape(literal))

            wildcard, name = match.group(1), match.group(2)
            if name in seen_names:
                raise ConfigurationError(
                    f"Duplicate parameter {name!r} in callback pattern {pattern!r}."
                )

            seen_names.add(name)
            segment_expr = ".+" if wildcard else "[^:]+"
            regex_parts.append(f"(?P<{name}>{segment_expr})")
            cursor = match.end()

        tail = pattern[cursor:]
        if "{" in tail or "}" in tail:
            raise ConfigurationError(f"Invalid brace syntax in pattern {pattern!r}.")

        regex_parts.append(re.escape(tail))
        regex_parts.append("$")
        return cls(raw=pattern, _regex=re.compile("".join(regex_parts)))

    def match(self, data: str) -> dict[str, str] | None:
        if self._regex is None:
            return {} if data == self.raw else None

        matched = self._regex.match(data)
        return matched.groupdict() if matched is not None else None
