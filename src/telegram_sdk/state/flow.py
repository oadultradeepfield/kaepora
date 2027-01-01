from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .keys import StateScope
from .scoped import ScopedState

__all__ = ["Flow", "FlowSnapshot"]


@dataclass(frozen=True, slots=True)
class FlowSnapshot:
    current: str | None = None
    history: tuple[str, ...] = ()
    data: dict[str, Any] = field(default_factory=dict)

    @property
    def previous(self) -> str | None:
        return self.history[-1] if self.history else None


class Flow:
    """Single-key multi-step flow with a bounded navigation history stack.

    Stores current, history, and data as one JSON blob so each transition uses one KV
    read and one KV write. One key prevents partial updates under Cloudflare KV eventual
    consistency.
    """

    def __init__(
        self,
        state: ScopedState,
        *,
        key: str = "__flow__",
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

    async def load(self) -> FlowSnapshot:
        raw = await self._state.get(self._key, scope=self._scope)
        # Treat corrupt or non-mapping values as an empty flow so users do not get stuck.
        if not isinstance(raw, Mapping):
            return FlowSnapshot()

        current_raw = raw.get("current")
        current = current_raw if isinstance(current_raw, str) else None

        history_raw = raw.get("history")

        history = (
            tuple(str(item) for item in history_raw)
            if isinstance(history_raw, (list, tuple))
            else ()
        )

        data_raw = raw.get("data")
        data = dict(data_raw) if isinstance(data_raw, Mapping) else {}

        return FlowSnapshot(current=current, history=history, data=data)

    async def goto(
        self,
        node: str,
        *,
        data: Mapping[str, Any] | None = None,
        merge: bool = True,
    ) -> FlowSnapshot:
        snapshot = await self.load()
        history = list(snapshot.history)

        # Skip pushing the current node on self-transitions to keep back() meaningful.
        if snapshot.current is not None and snapshot.current != node:
            history.append(snapshot.current)
            if self._max_history == 0:
                history.clear()
            elif len(history) > self._max_history:
                history = history[-self._max_history :]

        updated = FlowSnapshot(
            current=node,
            history=tuple(history),
            data=_merge_data(snapshot.data, data, merge=merge),
        )

        await self._save(updated)
        return updated

    async def back(
        self,
        *,
        data: Mapping[str, Any] | None = None,
        merge: bool = True,
    ) -> FlowSnapshot:
        """Pop the previous node from history into current, or set current to None."""
        snapshot = await self.load()
        if snapshot.history:
            next_current: str | None = snapshot.history[-1]
            next_history = snapshot.history[:-1]
        else:
            next_current = None
            next_history = ()

        updated = FlowSnapshot(
            current=next_current,
            history=next_history,
            data=_merge_data(snapshot.data, data, merge=merge),
        )

        await self._save(updated)
        return updated

    async def reset(self) -> None:
        await self._state.delete(self._key, scope=self._scope)

    async def _save(self, snapshot: FlowSnapshot) -> None:
        payload = {
            "current": snapshot.current,
            "history": list(snapshot.history),
            "data": snapshot.data,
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
