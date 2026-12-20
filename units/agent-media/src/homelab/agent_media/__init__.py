"""The agent-media MCP sidecar.

One process that holds the Immich API key and the Thundermail app password and serves
typed tools to the sealed personal agent, so the agent gets capabilities rather
than credentials. Applications import ``agent_media.server``; the image runs
``python3 -m homelab.agent_media``.
"""
