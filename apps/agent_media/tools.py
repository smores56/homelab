"""The tool registry and the Immich album tools.

A tool is a name, a JSON Schema and a handler over the client. The registry is
what makes the enabled-tools list load-bearing: a tool that is registered but
not enabled is invisible to ``tools/list`` and refused by ``tools/call``, so a
deployment enables exactly the capability it was reviewed for.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from .immich import Immich, ImmichError


class ToolError(Exception):
    """A bad argument or a refused operation, reported as an MCP tool error."""


class UnknownTool(Exception):
    """A name that is not registered or not enabled."""


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: dict
    handler: Callable[[Mapping[str, Any], Immich], str]


class Registry:
    def __init__(self, tools, enabled, client):
        self._tools = {tool.name: tool for tool in tools}
        self._client = client
        unknown = sorted(set(enabled) - set(self._tools))
        if unknown:
            raise ValueError(f"enabled tool is not registered: {', '.join(unknown)}")
        self.enabled = tuple(name for name in enabled if name in self._tools)

    def listed(self):
        return [
            {
                "name": self._tools[name].name,
                "description": self._tools[name].description,
                "inputSchema": self._tools[name].input_schema,
            }
            for name in self.enabled
        ]

    def call(self, name, arguments):
        if name not in self.enabled:
            raise UnknownTool(name)
        return self._tools[name].handler(arguments, self._client)


def _json(value):
    return json.dumps(value)


def _string(arguments, key):
    value = arguments.get(key)
    if not isinstance(value, str) or not value:
        raise ToolError(f"{key} is required and must be a non-empty string")
    return value


def _strings(arguments, key):
    value = arguments.get(key)
    if (
        not isinstance(value, list)
        or not value
        or not all(isinstance(item, str) and item for item in value)
    ):
        raise ToolError(f"{key} is required and must be a non-empty list of ids")
    return value


def _schema(properties, required=()):
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


ALBUM_ID = {"album_id": {"type": "string", "description": "Immich album id."}}
ASSET_IDS = {
    "asset_ids": {
        "type": "array",
        "items": {"type": "string"},
        "description": "Immich asset ids.",
    }
}

ALBUM_TOOLS = (
    Tool(
        "immich_album_list",
        "List the albums in the library.",
        _schema({}),
        lambda _arguments, client: _json(client.request("GET", "/api/albums")),
    ),
    Tool(
        "immich_album_create",
        "Create an album.",
        _schema({"name": {"type": "string", "description": "Album name."}}, ("name",)),
        lambda arguments, client: _json(
            client.request("POST", "/api/albums", {"albumName": _string(arguments, "name")})
        ),
    ),
    Tool(
        "immich_album_rename",
        "Rename an album.",
        _schema(
            {**ALBUM_ID, "name": {"type": "string", "description": "New name."}},
            ("album_id", "name"),
        ),
        lambda arguments, client: _json(
            client.request(
                "PATCH",
                f"/api/albums/{_string(arguments, 'album_id')}",
                {"albumName": _string(arguments, "name")},
            )
        ),
    ),
    Tool(
        "immich_album_delete",
        "Delete an album. Its assets are kept; only the album goes.",
        _schema(ALBUM_ID, ("album_id",)),
        lambda arguments, client: _json(
            client.request("DELETE", f"/api/albums/{_string(arguments, 'album_id')}")
        ),
    ),
    Tool(
        "immich_album_add_asset",
        "Add assets to an album.",
        _schema({**ALBUM_ID, **ASSET_IDS}, ("album_id", "asset_ids")),
        lambda arguments, client: _json(
            client.request(
                "PUT",
                f"/api/albums/{_string(arguments, 'album_id')}/assets",
                {"ids": _strings(arguments, "asset_ids")},
            )
        ),
    ),
    Tool(
        "immich_album_remove_asset",
        "Remove assets from an album. The assets stay in the library.",
        _schema({**ALBUM_ID, **ASSET_IDS}, ("album_id", "asset_ids")),
        lambda arguments, client: _json(
            client.request(
                "DELETE",
                f"/api/albums/{_string(arguments, 'album_id')}/assets",
                {"ids": _strings(arguments, "asset_ids")},
            )
        ),
    ),
    Tool(
        "immich_asset_search",
        "Search the library for assets.",
        _schema({"query": {"type": "string", "description": "Search text."}}, ("query",)),
        lambda arguments, client: _json(
            client.request("POST", "/api/search/metadata", {"query": _string(arguments, "query")})
        ),
    ),
)


def build_registry(enabled, client):
    return Registry(ALBUM_TOOLS, enabled, client)


__all__ = [
    "ALBUM_TOOLS",
    "ImmichError",
    "Registry",
    "Tool",
    "ToolError",
    "UnknownTool",
    "build_registry",
]
