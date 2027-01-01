from __future__ import annotations

import importlib
import json
from collections.abc import Mapping
from typing import Any

from ..errors import ConfigurationError
from .base import TransportResponse

__all__ = ["WorkersFetchTransport"]


class WorkersFetchTransport:
    """HTTP transport for Cloudflare Python Workers.

    Uses pyodide.http.pyfetch when available and falls back to js.fetch with to_js.
    Raise ConfigurationError when invoked outside a Pyodide runtime.
    """

    async def post_json(
        self,
        url: str,
        payload: Mapping[str, Any],
    ) -> TransportResponse:
        body_json = json.dumps(payload, separators=(",", ":"))
        headers = {"Content-Type": "application/json"}

        try:
            pyodide_http = importlib.import_module("pyodide.http")
        except ImportError:
            pyodide_http = None

        pyfetch = getattr(pyodide_http, "pyfetch", None)
        if pyfetch is not None:
            response = await pyfetch(
                url,
                method="POST",
                headers=headers,
                body=body_json,
            )

            return TransportResponse(
                status=int(response.status),
                body=await response.string(),
            )

        try:
            js_module = importlib.import_module("js")
            pyodide_ffi = importlib.import_module("pyodide.ffi")
        except ImportError as err:
            raise ConfigurationError(
                "WorkersFetchTransport requires Cloudflare Python Workers or Pyodide. "
                "Inject a custom Transport or MemoryTransport outside Workers."
            ) from err

        init = pyodide_ffi.to_js(
            {"method": "POST", "headers": headers, "body": body_json},
            dict_converter=js_module.Object.fromEntries,
        )

        response = await js_module.fetch(url, init)

        return TransportResponse(
            status=int(response.status),
            body=str(await response.text()),
        )
