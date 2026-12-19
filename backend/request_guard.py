"""Local ASGI boundary; not a substitute for deployment authentication."""
import ipaddress
from urllib.parse import urlsplit
from starlette.responses import JSONResponse


def loopback(host):
    if host == 'localhost':
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def authority(value, scheme):
    try:
        parsed = urlsplit(scheme + '://' + value)
        host = parsed.hostname
        if not host or parsed.username is not None or parsed.path or parsed.query or parsed.fragment:
            return None
        if not loopback(host) and host != 'testserver':
            return None
        return host, parsed.port or (443 if scheme == 'https' else 80)
    except ValueError:
        return None


class LocalRequestGuard:
    def __init__(self, app, max_body_bytes):
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope, receive, send):
        if scope['type'] not in {'http', 'websocket'}:
            return await self.app(scope, receive, send)
        if scope['type'] == 'websocket':
            return await send({'type': 'websocket.close', 'code': 1008})

        async def reject(status, code):
            await JSONResponse({'detail': {'code': code}}, status_code=status)(scope, receive, send)

        def headers(key):
            return [value.decode('latin-1') for name, value in scope['headers'] if name.lower() == key]

        peer = (scope.get('client') or ('', 0))[0]
        scheme = scope.get('scheme', 'http')
        hosts = headers(b'host')
        dest = authority(hosts[0], scheme) if len(hosts) == 1 else None
        if not dest or not (loopback(peer) and dest[0] != 'testserver' or
                            peer == 'testclient' and dest[0] == 'testserver'):
            return await reject(403, 'LOCAL_REQUEST_REQUIRED')
        if scope['method'] not in {'GET', 'HEAD', 'OPTIONS'}:
            origins = headers(b'origin')
            if origins and (len(origins) != 1 or not origins[0].startswith(scheme + '://') or
                            authority(origins[0][len(scheme) + 3:], scheme) != dest):
                return await reject(403, 'SAME_ORIGIN_REQUIRED')
        if any(headers(header) for header in (b'forwarded', b'x-forwarded-for', b'x-forwarded-host', b'x-forwarded-proto')):
            return await reject(403, 'LOCAL_REQUEST_REQUIRED')
        lengths = headers(b'content-length')
        if headers(b'transfer-encoding'):
            return await reject(411, 'CONTENT_LENGTH_REQUIRED')
        if lengths:
            length = lengths[0]
            if len(lengths) != 1 or not length.isascii() or not length.isdecimal() or len(length) > 20:
                return await reject(400, 'INVALID_CONTENT_LENGTH')
            if int(length) > self.max_body_bytes:
                return await reject(413, 'UPLOAD_TOO_LARGE')
        return await self.app(scope, receive, send)
