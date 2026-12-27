"""Regression tests verifying the engine is never exposed via frontend Nginx."""
import re
from pathlib import Path

ROOT = Path(__file__).parents[2]
NGINX_CONF = ROOT / "frontend" / "nginx.conf"


def test_engine_is_not_proxied_by_nginx():
    config = NGINX_CONF.read_text(encoding="utf-8")
    assert not re.search(r"proxy_pass\s+http://engine", config), (
        "frontend/nginx.conf must never proxy requests directly to the unauthenticated engine"
    )


def test_engine_and_hls_paths_return_404():
    config = NGINX_CONF.read_text(encoding="utf-8")
    match = re.search(
        r"location\s+~\s+\^/\(engine\|hls\)\(/\|\$\)\s*\{[^}]*return\s+404;",
        config,
    )
    assert match is not None, (
        "frontend/nginx.conf must explicitly return 404 for /engine and /hls paths"
    )
