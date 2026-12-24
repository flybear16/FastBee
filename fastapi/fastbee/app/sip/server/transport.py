"""The seam where a SIP request leaves the backend: what Java hands the provider over UDP.

The Python SIP stack is a later unit; here the request is logged at debug level and nothing is
sent.  Everything the backend does before this call — the session and invite caches, the
exceptions its code raises first — is the ported code's, and stays.
"""

from __future__ import annotations

import logging

log = logging.getLogger("fastbee.transport")


def send(call_id: str | None, request) -> None:
    """The provider's send of the request (ClientTransaction.sendRequest / Dialog.sendRequest)."""
    log.debug("sip send (dropped, no transport yet) callId=%s request=%s", call_id, request)
