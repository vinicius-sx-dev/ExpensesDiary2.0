"""Local STARTTLS SMTP sink for synthetic browser tests only."""
import os
import re
import signal
import ssl
from pathlib import Path

from aiosmtpd.controller import Controller


class FixtureMailbox:
    async def handle_DATA(self, server, session, envelope):
        if len(envelope.rcpt_tos)!=1 or not re.fullmatch(r"mvp-e2e(?:-[0-9]{1,3})?@example\.com",envelope.rcpt_tos[0]):
            return "550 Fixture recipient only"
        if envelope.mail_from != "fixture@example.com":
            return "550 Fixture sender only"
        match = re.search(rb"\b[0-9]{6}\b", envelope.content)
        if not match:
            return "550 Invalid test message"
        output = Path(os.environ["MVP_E2E_MAILBOX"])
        temporary = output.with_suffix(".new")
        temporary.write_bytes(match.group())
        temporary.replace(output)
        return "250 accepted"


context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain(os.environ["MVP_E2E_CERT"], os.environ["MVP_E2E_KEY"])
controller = Controller(FixtureMailbox(), hostname="127.0.0.1", port=2526,
                        tls_context=context, require_starttls=True)
controller.start()
try:
    signal.pause()
finally:
    controller.stop()
