"""Secret-free-at-rest REST adapter for Thundermail's JMAP mail and Sieve API.

The broker injects the app password in the private ``x-thundermail-password``
header per request; the adapter turns it into HTTP Basic against the fixed
``mail.thundermail.com`` origin and keeps no credential, secret mount or state.
"""
