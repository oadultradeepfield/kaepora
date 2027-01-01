from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .keys import StateScope
from .scoped import ScopedState

__all__ = ["Session", "SessionState"]


@dataclass(frozen=True, slots=True)
class SessionState:
    step: str | None = None
    history: tuple[str, ...] = ()
    data: dict[str, Any] = field(default_factory=dict)

    @property
    def previous(self) -> str | None:
        return self.history[-1] if self.history else None


class Session:
    """Single-key multi-step conversation session with bounded step history.

    Stores step, history, and data as one JSON blob so each transition uses one KV read
    and one KV write. One key prevents partial updates under Cloudflare KV eventual
    consistency.
    """

    def __init__(
        self,
        state: ScopedState,
        *,
        key: str = "__session__",
        scope: StateScope | None = None,
        max_history: int = 10,
        ttl: int | None = None,
    ) -> None:
        if max_history < 0:
            raise ValueError("max_history must be non-negative.")

        self._state = state
        self._key = key
        self._scope = scope
        self._max_history = max_history
        self._ttl = ttl

    async def get(self) -> SessionState:
        raw = await self._state.get(self._key, scope=self._scope)
        # Treat corrupt or non-mapping values as an empty session so users do not get stuck.
        if not isinstance(raw, Mapping):
            return SessionState()

        step_raw = raw.get("step")
        step = step_raw if isinstance(step_raw, str) else None

        history_raw = raw.get("history")

        history = (
            tuple(str(item) for item in history_raw)
            if isinstance(history_raw, (list, tuple))
            else ()
        )

        data_raw = raw.get("data")
        data = dict(data_raw) if isinstance(data_raw, Mapping) else {}

        return SessionState(step=step, history=history, data=data)

    async def goto(
        self,
        step: str,
        *,
        data: Mapping[str, Any] | None = None,
        merge: bool = True,
    ) -> SessionState:
        current_state = await self.get()
        history = list(current_state.history)

        # Skip pushing the current step on self-transitions to keep back() meaningful.
        if current_state.step is not None and current_state.step != step:
            history.append(current_state.step)
            if self._max_history == 0:
                history.clear()
            elif len(history) > self._max_history:
                history = history[-self._max_history :]

        updated = SessionState(
            step=step,
            history=tuple(history),
            data=_merge_data(current_state.data, data, merge=merge),
        )

        await self._save(updated)
        return updated

    async def back(
        self,
        *,
        data: Mapping[str, Any] | None = None,
        merge: bool = True,
    ) -> SessionState:
        """Pop the previous step from history into step, or set step to None."""
        current_state = await self.get()
        if current_state.history:
            next_step: str | None = current_state.history[-1]
            next_history = current_state.history[:-1]
        else:
            next_step = None
            next_history = ()

        updated = SessionState(
            step=next_step,
            history=next_history,
            data=_merge_data(current_state.data, data, merge=merge),
        )

        await self._save(updated)
        return updated

    async def clear(self) -> None:
        await self._state.delete(self._key, scope=self._scope)

    async def _save(self, session_state: SessionState) -> None:
        payload = {
            "step": session_state.step,
            "history": list(session_state.history),
            "data": session_state.data,
        }

        await self._state.set(
            self._key,
            payload,
            ttl=self._ttl,
            scope=self._scope,
        )


def _merge_data(
    existing: Mapping[str, Any],
    incoming: Mapping[str, Any] | None,
    *,
    merge: bool,
) -> dict[str, Any]:
    if incoming is None:
        return dict(existing) if merge else {}

    if merge:
        return {**existing, **incoming}

    return dict(incoming)
