"""Start the mobile app server.

  python mobile/serve.py           HTTPS on 0.0.0.0:8443 with a self-signed certificate
                                   (phones only allow camera/microphone on HTTPS pages)
  python mobile/serve.py --http    HTTP on 0.0.0.0:8000 (desktop / browser-pane testing)

On the phone (same Wi-Fi as this PC) open the "Phone URL" printed below and accept
the certificate warning once (Advanced -> Proceed).
"""
import argparse
import datetime
import ipaddress
import socket
import sys
from pathlib import Path

import uvicorn

HERE = Path(__file__).resolve().parent
CERT_DIR = HERE / "certs"


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no packet is sent; just picks the outgoing interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def make_cert(ip):
    """Self-signed certificate for localhost + this PC's LAN IP (demo only)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    CERT_DIR.mkdir(exist_ok=True)
    key_p, cert_p, ip_p = CERT_DIR / "key.pem", CERT_DIR / "cert.pem", CERT_DIR / "ip.txt"
    if cert_p.exists() and ip_p.exists() and ip_p.read_text() == ip:
        return key_p, cert_p
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "field-service-demo")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=30))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"),
                                                        x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
                                                        x509.IPAddress(ipaddress.ip_address(ip))]), critical=False)
            .sign(key, hashes.SHA256()))
    key_p.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                        serialization.NoEncryption()))
    cert_p.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    ip_p.write_text(ip)
    return key_p, cert_p


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--http", action="store_true")
    ap.add_argument("--port", type=int)
    a = ap.parse_args()
    sys.path.insert(0, str(HERE))
    ip = lan_ip()
    if a.http:
        port = a.port or 8000
        print(f"\n  Desktop URL: http://localhost:{port}\n", flush=True)
        uvicorn.run("api:app", host="0.0.0.0", port=port, app_dir=str(HERE))
    else:
        port = a.port or 8443
        key, cert = make_cert(ip)
        print(f"\n  Phone URL:   https://{ip}:{port}   (same Wi-Fi; accept the certificate warning once)"
              f"\n  Desktop URL: https://localhost:{port}\n", flush=True)
        uvicorn.run("api:app", host="0.0.0.0", port=port, app_dir=str(HERE),
                    ssl_keyfile=str(key), ssl_certfile=str(cert))
