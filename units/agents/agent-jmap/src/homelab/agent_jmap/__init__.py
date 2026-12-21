"""Secret-free-at-rest REST adapter for Fastmail's JMAP mail API.

The broker injects the API token in the private ``x-fastmail-api-token``
header per request; the adapter sends it as ``Authorization: Bearer`` only to
the fixed ``https://api.fastmail.com`` session origin and the session-selected
regional ``api.fastmail.com`` API origin, and keeps no credential, secret mount
or state.
"""
