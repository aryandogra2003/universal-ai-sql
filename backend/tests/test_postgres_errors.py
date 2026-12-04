"""User-facing messages for hosted-Postgres failures (no database needed)."""

import socket
import ssl

from app.connectors import ConnectionParams
from app.connectors.postgres import describe_error

SUPABASE = ConnectionParams("postgres", "db.abcd.supabase.co", 5432, "postgres", "postgres", "pw", "require")


def test_unresolvable_supabase_host_suggests_the_pooler():
    msg = describe_error(socket.gaierror(11001, "getaddrinfo failed"), SUPABASE, 5)
    assert "IPv6" in msg and "Session pooler" in msg


def test_certificate_failure_suggests_require():
    err = ssl.SSLCertVerificationError("bad cert")
    err.verify_message = "self-signed certificate in certificate chain"
    msg = describe_error(err, SUPABASE, 5)
    assert "could not be verified" in msg and "'require'" in msg
