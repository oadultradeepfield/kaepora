from __future__ import annotations

from collections.abc import Mapping
from typing import Self

from .._fp import option, unwrap_or_raise
from ..errors import StateError
from .keys import StateStore
from .scoped import ScopedState

__all__ = ["StateStores"]


class StateStores:
    """Lookup container for primary and named ScopedState views."""

    def __init__(
        self,
        primary: ScopedState | None = None,
        named: Mapping[str, ScopedState] | None = None,
    ) -> None:
        self._primary = primary
        self._named: dict[str, ScopedState] = dict(named) if named is not None else {}

    @classmethod
    def bind(
        cls,
        state_store: StateStore | None = None,
        stores: Mapping[str, StateStore] | None = None,
        *,
        chat_id: int | None = None,
        user_id: int | None = None,
    ) -> Self:
        """Bind StateStore instances to optional chat_id and user_id scopes."""
        primary = (
            option(state_store)
            .map(lambda store: ScopedState(store, chat_id=chat_id, user_id=user_id))
            .to_nullable()
        )

        named = (
            {
                name: ScopedState(store_impl, chat_id=chat_id, user_id=user_id)
                for name, store_impl in stores.items()
            }
            if stores is not None
            else {}
        )

        return cls(primary=primary, named=named)

    @property
    def state(self) -> ScopedState:
        """Return the primary scoped state store, or raise StateError if unconfigured."""
        return unwrap_or_raise(
            option(self._primary).ok_or_else(
                lambda: StateError(
                    "No primary state store configured. Pass state=... to use ctx.state."
                )
            )
        )

    def store(self, name: str) -> ScopedState:
        """Return a named scoped store, or raise StateError if unregistered."""
        return unwrap_or_raise(
            option(self._named.get(name)).ok_or_else(
                lambda: StateError(
                    f"Named store {name!r} is not configured. Register it with stores={{...}}."
                )
            )
        )
