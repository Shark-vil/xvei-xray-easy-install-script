"""Loopback SOCKS5 CONNECT backend for an autonomous Turnable server."""
import asyncio
import ipaddress
import socket
import struct
import sys


async def connect(reader):
    version, count = await reader.readexactly(2)
    if version != 5:
        raise ValueError("invalid SOCKS version")
    methods = await reader.readexactly(count)
    return 0 in methods


async def destination(reader):
    version, command, reserved, kind = await reader.readexactly(4)
    if version != 5 or reserved or command != 1:
        raise ValueError("only SOCKS5 CONNECT is supported")
    if kind == 3:
        size = (await reader.readexactly(1))[0]
        host = (await reader.readexactly(size)).decode("ascii")
    elif kind in (1, 4):
        size = 4 if kind == 1 else 16
        host = str(ipaddress.ip_address(await reader.readexactly(size)))
    else:
        raise ValueError("invalid SOCKS address type")
    port, = struct.unpack("!H", await reader.readexactly(2))
    addresses = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    for family, _, _, _, address in addresses:
        ip = ipaddress.ip_address(address[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if ip.is_global and not ip.is_multicast:
            try:
                # Dial the checked IP, so a second DNS lookup cannot change the destination.
                return await asyncio.open_connection(address[0], port, family=family,
                                                     flags=socket.AI_NUMERICHOST)
            except OSError:
                continue
    raise OSError("no reachable public destination")


async def relay(reader, writer):
    while True:
        chunk = await reader.read(65536)
        if not chunk:
            writer.write_eof()
            return
        writer.write(chunk)
        await writer.drain()


async def serve_client(reader, writer):
    upstream = None
    try:
        if not await asyncio.wait_for(connect(reader), 10):
            writer.write(b"\x05\xff")
            await writer.drain()
            return
        writer.write(b"\x05\x00")
        await writer.drain()
        try:
            response, upstream = await asyncio.wait_for(destination(reader), 10)
        except (ValueError, OSError, asyncio.TimeoutError):
            writer.write(b"\x05\x02\x00\x01" + bytes(6))
            await writer.drain()
            return
        writer.write(b"\x05\x00\x00\x01" + bytes(6))
        await writer.drain()
        await asyncio.gather(relay(reader, upstream), relay(response, writer))
    except (ValueError, OSError, asyncio.IncompleteReadError, asyncio.TimeoutError):
        pass
    finally:
        writer.close()
        if upstream:
            upstream.close()


async def main(port):
    server = await asyncio.start_server(serve_client, "127.0.0.1", port)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1])))
