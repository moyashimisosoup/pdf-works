"""The updater's TLS trust set; no network and no real certificate store."""
import base64
import ssl

import pytest

from pdf_works import updater as u

# Two certificates of one made-up CA: same name and key, different end dates.
VALID = base64.b64decode(
    "MIIBnjCCAUWgAwIBAgIUfu03XZHU8jR/Ve+nRamwN6DxhX4wCgYIKoZIzj0EAwIwHDEaMBgGA1UE"
    "AwwRUERGIFdvcmtzIFRlc3QgQ0EwIBcNMjAwMTAxMDAwMDAwWhgPMjEyMDAxMDEwMDAwMDBaMBwx"
    "GjAYBgNVBAMMEVBERiBXb3JrcyBUZXN0IENBMFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEBP+G"
    "DSoFmr3pSyAiq6AUYYFhEMqx37nDhxA2G+It0COpsB2JkuaF/NsT4/NCgLgN993ykM7bbmJcEQWQ"
    "RVEE86NjMGEwHQYDVR0OBBYEFEcbemMSW5dGMlAtirEa7o3+cc+FMB8GA1UdIwQYMBaAFEcbemMS"
    "W5dGMlAtirEa7o3+cc+FMA8GA1UdEwEB/wQFMAMBAf8wDgYDVR0PAQH/BAQDAgEGMAoGCCqGSM49"
    "BAMCA0cAMEQCICwIuDOx65sAIpmzSU/8MDxL8rqhhyWkf0xOYiUtfME+AiAlnHRA6IQuUS2Tcxfp"
    "DrAtHZ+r2EG8AMshBiUsGBQxug=="
)
EXPIRED = base64.b64decode(
    "MIIBnTCCAUOgAwIBAgIUdhPELzr31+SYietquw3aSveobBEwCgYIKoZIzj0EAwIwHDEaMBgGA1UE"
    "AwwRUERGIFdvcmtzIFRlc3QgQ0EwHhcNMTAwMTAxMDAwMDAwWhcNMjAwMTAxMDAwMDAwWjAcMRow"
    "GAYDVQQDDBFQREYgV29ya3MgVGVzdCBDQTBZMBMGByqGSM49AgEGCCqGSM49AwEHA0IABAT/hg0q"
    "BZq96UsgIqugFGGBYRDKsd+5w4cQNhviLdAjqbAdiZLmhfzbE+PzQoC4Dffd8pDO225iXBEFkEVR"
    "BPOjYzBhMB0GA1UdDgQWBBRHG3pjEluXRjJQLYqxGu6N/nHPhTAfBgNVHSMEGDAWgBRHG3pjEluX"
    "RjJQLYqxGu6N/nHPhTAPBgNVHRMBAf8EBTADAQH/MA4GA1UdDwEB/wQEAwIBBjAKBggqhkjOPQQD"
    "AgNIADBFAiBt11LzL5Gplpaq6kx5XXhNhsFTllO9PxTWoLdC72s+lAIhAJkt71rQRxjWAaYmMZfz"
    "ufZ7TIrXfUqiMi1iPEJO/HQE"
)
SERVER = ssl.Purpose.SERVER_AUTH.oid


def install(monkeypatch, **stores):
    def enum_certificates(name):
        entries = stores.get(name, [])
        if isinstance(entries, Exception):
            raise entries
        return entries
    monkeypatch.setattr(ssl, "enum_certificates", enum_certificates, raising=False)
    # Leave out the machine's own certificate files, so only the stores count.
    monkeypatch.setattr(ssl.SSLContext, "set_default_verify_paths", lambda self: None)


def trusted(context):
    return context.get_ca_certs(binary_form=True)


def test_expired_certificates_are_left_out(monkeypatch):
    install(monkeypatch, CA=[(EXPIRED, "x509_asn", True)],
            ROOT=[(VALID, "x509_asn", {SERVER}), (EXPIRED, "x509_asn", {SERVER})])
    assert trusted(u._tls_context()) == [VALID]


def test_verification_stays_on(monkeypatch):
    install(monkeypatch, ROOT=[(VALID, "x509_asn", True)])
    context, default = u._tls_context(), ssl.create_default_context()
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname
    assert context.verify_flags == default.verify_flags
    assert context.minimum_version == default.minimum_version


@pytest.mark.parametrize("entry", [
    (VALID, "pkcs_7_asn", True),
    (VALID, "x509_asn", {"1.3.6.1.5.5.7.3.4"}),  # trusted for mail only
    (b"not a certificate", "x509_asn", True),
])
def test_unusable_entries_are_not_trusted(monkeypatch, entry):
    install(monkeypatch, CA=[entry], ROOT=[])
    monkeypatch.setattr(ssl.SSLContext, "load_default_certs", lambda *args: None)
    assert trusted(u._tls_context()) == []


def test_unreadable_store_does_not_hide_the_other(monkeypatch):
    install(monkeypatch, CA=PermissionError(), ROOT=[(VALID, "x509_asn", True)])
    assert trusted(u._tls_context()) == [VALID]


def test_without_usable_certificates_the_default_is_used(monkeypatch):
    install(monkeypatch, ROOT=[(EXPIRED, "x509_asn", True)])
    default = object()
    monkeypatch.setattr(ssl, "create_default_context", lambda **options: default if not options else None)
    assert u._tls_context() is default


def test_requests_use_the_context_and_keep_the_redirect_check(monkeypatch):
    install(monkeypatch, ROOT=[(VALID, "x509_asn", True)])
    seen = []

    class Opener:
        def open(self, req, timeout):
            return req, timeout

    def build_opener(*handlers):
        seen.extend(handlers)
        return Opener()
    monkeypatch.setattr(u.urllib.request, "build_opener", build_opener)
    assert u._open("request", timeout=15) == ("request", 15)
    redirect, https = seen
    assert isinstance(redirect, u._Redirect)
    assert trusted(https._context) == [VALID]
