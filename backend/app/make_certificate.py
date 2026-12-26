"""Makes the café's own certificate authority and the https certificate of this server, for use inside the café network.

    python -m app.make_certificate <folder> <address or name> ...

An existing authority is kept, so tablets that trust it go on working when the server certificate is renewed.
"""
from datetime import datetime, timedelta, timezone
import ipaddress
import os
from pathlib import Path
import sys

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

PRIVATE_NETWORKS = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8")
PEM = serialization.Encoding.PEM


def _name(text: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, text)])


def _write(path: Path, data: bytes, secret: bool = False) -> None:
    part = path.with_suffix(path.suffix + ".part")
    part.write_bytes(data)
    os.chmod(part, 0o600 if secret else 0o644)
    part.replace(path)


def _key_pem(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.private_bytes(PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def _san(value: str) -> x509.GeneralName:
    try:
        return x509.IPAddress(ipaddress.ip_address(value))
    except ValueError:
        return x509.DNSName(value.lower())


def make(folder: Path, names: list[str], now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    folder.mkdir(parents=True, exist_ok=True)
    ca_key_file, ca_file = folder / "ca.key", folder / "ca.crt"
    names = list(dict.fromkeys(["localhost", "127.0.0.1", *names]))
    hosts = [n for n in (_san(v) for v in names) if isinstance(n, x509.DNSName)]
    ca_key = ca = None
    if ca_key_file.exists() and ca_file.exists():
        ca_key = serialization.load_pem_private_key(ca_key_file.read_bytes(), None)
        ca = x509.load_pem_x509_certificate(ca_file.read_bytes())
        allowed = ca.extensions.get_extension_for_class(x509.NameConstraints).value.permitted_subtrees or []
        if any(h not in allowed for h in hosts) or ca.not_valid_after_utc < now + timedelta(days=900):
            ca = None
    if ca is None:
        ca_key = ec.generate_private_key(ec.SECP256R1())
        # The authority is good for this server's names and private networks only: with a stolen key nobody can pose as a bank.
        limits = [*hosts, *(x509.IPAddress(ipaddress.ip_network(n)) for n in PRIVATE_NETWORKS)]
        ca = (
            x509.CertificateBuilder()
            .subject_name(_name("CFMS cafe server"))
            .issuer_name(_name("CFMS cafe server"))
            .public_key(ca_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
            .add_extension(x509.NameConstraints(permitted_subtrees=limits, excluded_subtrees=None), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256())
        )
        _write(ca_key_file, _key_pem(ca_key), secret=True)
        _write(ca_file, ca.public_bytes(PEM))
        print("A new certificate authority was made. Tablets must trust it once.")
    key = ec.generate_private_key(ec.SECP256R1())
    # Phones refuse server certificates that are valid for more than 825 days
    cert = (
        x509.CertificateBuilder()
        .subject_name(_name(names[-1]))
        .issuer_name(ca.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=820))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.SubjectAlternativeName([_san(n) for n in names]), critical=False)
        .add_extension(x509.KeyUsage(True, False, False, False, False, False, False, False, False), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    _write(folder / "server.key", _key_pem(key), secret=True)
    _write(folder / "server.crt", cert.public_bytes(PEM) + ca.public_bytes(PEM))
    print(f"https certificate for {', '.join(names)}, valid until {cert.not_valid_after_utc:%d %b %Y}.")


if __name__ == "__main__":
    make(Path(sys.argv[1]), sys.argv[2:])
