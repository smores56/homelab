# agent-runtime

Retired custom image unit. This directory keeps only the unit metadata and this
note; the custom Python 3.14 runtime Containerfile and its build-context files
are removed as part of the bare-minimum architecture. Agent containers now use
upstream bases directly and mount the component's read-only entrypoint/config
from Materia; there is no `python-base` image or catalog row.
