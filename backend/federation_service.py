import httpx
from httpx import AsyncClient, AsyncHTTPTransport
from fastapi import Request, HTTPException
import utils
from fastapi.responses import StreamingResponse
import socket
import ipaddress
import logging

logger = logging.getLogger(__name__)


class SSRFGuardTransport(AsyncHTTPTransport):
    """
    Custom transport that validates resolved IPs at connection time to prevent
    TOCTOU SSRF attacks. This checks the IP after DNS resolution but before
    establishing the TCP connection.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout=None,
        local_address=None,
        socket_options=None,
    ):
        """Override to validate IP before connecting."""
        # Resolve hostname to IPs
        try:
            addr_info = socket.getaddrinfo(host, port, socket.AF_UNSPEC, socket.SOCK_STREAM)
        except socket.gaierror as e:
            raise httpx.ConnectError(f"DNS resolution failed for {host}:{port}: {e}") from e

        # Validate all resolved IPs
        for res in addr_info:
            ip = res[4][0]
            try:
                ip_obj = ipaddress.ip_address(ip)
                if (
                    ip_obj.is_private
                    or ip_obj.is_loopback
                    or ip_obj.is_link_local
                    or ip_obj.is_multicast
                    or ip_obj.is_unspecified
                    or ip_obj.is_reserved
                ):
                    logger.warning(f"[SSRF Guard] Blocked connection to private/reserved IP: {host} -> {ip}")
                    raise httpx.ConnectError(f"Connection to private/reserved IP blocked: {ip}")
            except ValueError:
                # Invalid IP format, let it fail naturally
                pass

        # All IPs are safe, proceed with connection
        return await super().connect_tcp(host, port, timeout, local_address, socket_options)


# Global client with SSRF protection - reuses connections and validates IPs at connect time
client = AsyncClient(
    transport=SSRFGuardTransport(),
    timeout=30.0,
    limits=httpx.Limits(max_keepalive_connections=20, max_connections=100)
)


async def proxy_request(node_url: str, api_token: str, path: str, request: Request):
    """
    Proxies an incoming FastAPI Request to a remote federated node.
    """
    if not utils.is_safe_webhook_url(node_url):
        raise HTTPException(status_code=400, detail="Invalid or unsafe Node URL.")

    # Clean up base URL and path to avoid double slashes
    base_url = node_url.rstrip("/")
    if not path.startswith("api/"):
        path = f"api/{path}"

    target_url = f"{base_url}/{path}"

    # We copy the query params
    params = dict(request.query_params)

    # We strip headers that could cause issues (Host, Content-Length)
    # and we inject the API Token as X-API-Key for the remote node
    headers = dict(request.headers)
    headers.pop("host", None)
    headers.pop("content-length", None)
    # Remove local authorization header
    headers.pop("authorization", None)
    if api_token:
        headers["x-api-key"] = str(api_token)
        headers["x-federation-proxy"] = "true"

    # Read the body if it exists
    body = await request.body()

    try:
        req_kwargs = {
            "method": request.method,
            "url": target_url,
            "params": params,
            "headers": headers
        }
        if request.method not in ["GET", "HEAD", "OPTIONS"]:
            req_kwargs["content"] = body

        req = client.build_request(**req_kwargs)

        response = await client.send(req, stream=True)

        # Release the upstream connection as soon as the body is fully consumed
        async def _stream_and_close():
            try:
                async for chunk in response.aiter_raw():
                    yield chunk
            finally:
                await response.aclose()

        return StreamingResponse(
            _stream_and_close(),
            status_code=response.status_code,
            headers={k: v for k, v in response.headers.items() if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")}
        )

    except httpx.ConnectError as exc:
        # SSRF Guard blocks private IPs with ConnectError
        if "private" in str(exc).lower() or "reserved" in str(exc).lower():
            raise HTTPException(status_code=400, detail="Connection blocked: target resolves to private/reserved IP")
        raise HTTPException(status_code=502, detail=f"Bad Gateway: Error communicating with federated node. {str(exc)}")
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail=f"Bad Gateway: Error communicating with federated node. {str(exc)}")
    except Exception as exc:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Internal proxy error: {str(exc)}")


import websockets
import asyncio
from fastapi import WebSocket, WebSocketDisconnect


async def proxy_websocket(node_url: str, api_token: str, path: str, websocket: WebSocket):
    """
    Proxies an incoming WebSocket connection to a remote federated node.
    Includes SSRF protection for WebSocket connections.
    """
    if not utils.is_safe_webhook_url(node_url):
        await websocket.close(code=1008, reason="Invalid or unsafe Node URL")
        return

    base_url = node_url.rstrip("/")
    if not path.startswith("api/"):
        path = f"api/{path}"

    # Convert http:// to ws://
    if base_url.startswith("http://"):
        target_ws_url = base_url.replace("http://", "ws://", 1)
    elif base_url.startswith("https://"):
        target_ws_url = base_url.replace("https://", "wss://", 1)
    else:
        target_ws_url = f"ws://{base_url}"

    target_ws_url = f"{target_ws_url}/{path}"

    # Append query params if any
    query = websocket.scope.get("query_string", b"").decode()
    if query:
        target_ws_url += f"?{query}"

    # SSRF Protection for WebSocket: resolve and validate IP before connecting
    from urllib.parse import urlparse
    parsed = urlparse(target_ws_url)
    ws_host = parsed.hostname
    ws_port = parsed.port or (443 if parsed.scheme == "wss" else 80)

    if ws_host:
        try:
            addr_info = socket.getaddrinfo(ws_host, ws_port, socket.AF_UNSPEC, socket.SOCK_STREAM)
            for res in addr_info:
                ip = res[4][0]
                try:
                    ip_obj = ipaddress.ip_address(ip)
                    if (
                        ip_obj.is_private
                        or ip_obj.is_loopback
                        or ip_obj.is_link_local
                        or ip_obj.is_multicast
                        or ip_obj.is_unspecified
                        or ip_obj.is_reserved
                    ):
                        logger.warning(f"[SSRF Guard] Blocked WebSocket connection to private/reserved IP: {ws_host} -> {ip}")
                        await websocket.close(code=1008, reason="Connection blocked: target resolves to private/reserved IP")
                        return
                except ValueError:
                    pass
        except socket.gaierror as e:
            logger.error(f"[SSRF Guard] DNS resolution failed for WebSocket: {ws_host}:{ws_port} - {e}")
            await websocket.close(code=1008, reason="DNS resolution failed")
            return

    headers = {"x-api-key": str(api_token)}

    await websocket.accept()

    try:
        async with websockets.connect(target_ws_url, additional_headers=headers) as remote_ws:
            async def forward_to_remote():
                try:
                    while True:
                        msg = await websocket.receive()
                        if "bytes" in msg:
                            await remote_ws.send(msg["bytes"])
                        elif "text" in msg:
                            await remote_ws.send(msg["text"])
                except WebSocketDisconnect:
                    pass
                except Exception as e:
                    logging.error(f"WS Proxy forward error: {e}")

            async def forward_to_client():
                try:
                    while True:
                        msg = await remote_ws.recv()
                        if isinstance(msg, bytes):
                            await websocket.send_bytes(msg)
                        else:
                            await websocket.send_text(msg)
                except websockets.exceptions.ConnectionClosed:
                    pass
                except Exception as e:
                    logging.error(f"WS Proxy receive error: {e}")

            # Run both forwarding tasks concurrently
            await asyncio.gather(
                forward_to_remote(),
                forward_to_client()
            )
    except Exception as e:
        logging.error(f"Failed to connect to remote websocket {target_ws_url}: {e}")
    finally:
        try:
            await websocket.close()
        except Exception:
            pass