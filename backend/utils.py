import re
import socket
import ipaddress
from urllib.parse import urlparse, urlunparse


def is_safe_host(hostname: str) -> bool:
    """Check if a hostname or IP is safe from SSRF attacks.
    
    Blocks: private, loopback, link-local, multicast, unspecified, reserved.
    Used for: SFTP, federation proxy, webhooks where private IPs should be blocked.
    """
    if not hostname:
        return False
    try:
        addr_info = socket.getaddrinfo(hostname, None)
    except socket.gaierror:
        return False

    for res in addr_info:
        ip = res[4][0]
        ip_obj = ipaddress.ip_address(ip)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_unspecified
            or ip_obj.is_reserved
        ):
            return False
    return True


def is_safe_camera_host(hostname: str) -> bool:
    """Check if a hostname or IP is safe for camera RTSP connections.
    
    Allows: private IPs (192.168.x.x, 10.x.x.x, 172.16-31.x.x) for local cameras.
    Blocks: loopback, link-local, multicast, unspecified, reserved.
    Used for: Camera RTSP URLs, stream probing where local cameras are expected.
    """
    if not hostname:
        return False
    try:
        addr_info = socket.getaddrinfo(hostname, None)
    except socket.gaierror:
        return False

    for res in addr_info:
        ip = res[4][0]
        ip_obj = ipaddress.ip_address(ip)
        if (
            ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_unspecified
            or ip_obj.is_reserved
        ):
            return False
    return True


def is_safe_webhook_url(url: str) -> bool:
    """Check if a webhook URL is safe from SSRF attacks.
    
    Allows: private IPs (192.168.x.x, 10.x.x.x, 172.16-31.x.x) for local integrations (Home Assistant).
    Blocks: loopback, link-local, multicast, unspecified, reserved.
    """
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False

        hostname = parsed.hostname
        if not hostname:
            return False

        # Allow private IPs for local integrations, block only loopback/link-local/multicast
        return is_safe_camera_host(hostname)
    except Exception:
        return False


def mask_url(text: str) -> str:
    """Mask credentials in RTSP/HTTP URLs for safe logging."""
    if not text:
        return ""
    try:
        parsed = urlparse(text)
        if parsed.username is not None or parsed.password is not None:
            # Reconstruct netloc with masked credentials
            if parsed.password is not None:
                netloc = f"{parsed.username}:***@{parsed.hostname}"
            else:
                netloc = f"{parsed.username}@{parsed.hostname}"
            if parsed.port:
                netloc += f":{parsed.port}"
            # Reconstruct URL with masked credentials
            masked = parsed._replace(netloc=netloc)
            return urlunparse(masked)
        return text
    except Exception:
        return text

import os
from cryptography.fernet import Fernet

def get_encryption_key():
    key_path = "/data/sftp_encryption.key"
    # Fallback for local testing if /data doesn't exist
    if not os.path.exists("/data"):
        key_path = "sftp_encryption.key"
        
    if os.path.exists(key_path):
        with open(key_path, "rb") as f:
            return f.read()
    else:
        key = Fernet.generate_key()
        with open(key_path, "wb") as f:
            f.write(key)
        return key

def encrypt_password(password: str) -> str:
    if not password:
        return password
    f = Fernet(get_encryption_key())
    return f.encrypt(password.encode()).decode()

def decrypt_password(encrypted_password: str) -> str:
    if not encrypted_password:
        return encrypted_password
    f = Fernet(get_encryption_key())
    try:
        return f.decrypt(encrypted_password.encode()).decode()
    except Exception:
        return encrypted_password # Fallback if it was plain text or corrupted