import socket
import ssl
from urllib.parse import urlparse
from datetime import datetime
import dns.resolver


def check_certificate(url):
    """
    Returns:
        {
            "hostname": str,
            "expiry": datetime,
            "days_left": int
        }

    Returns None if the certificate cannot be read.
    """

    try:
        hostname = urlparse(url).hostname

        if hostname is None:
            return None

        # Resolve using Google's DNS
        resolver = dns.resolver.Resolver(configure=False)
        resolver.nameservers = ["8.8.8.8"]

        answer = resolver.resolve(hostname, "A")
        ip = answer[0].to_text()

        context = ssl.create_default_context()

        with socket.create_connection((ip, 443), timeout=10) as sock:
            with context.wrap_socket(sock, server_hostname=hostname) as ssock:
                cert = ssock.getpeercert()

        expiry = datetime.strptime(
            cert["notAfter"],
            "%b %d %H:%M:%S %Y %Z"
        )

        days_left = (expiry - datetime.utcnow()).days

        return {
            "hostname": hostname,
            "expiry": expiry,
            "days_left": days_left,
        }

    except Exception as e:
        print(f"Error checking {url}: {e}")
        return None
