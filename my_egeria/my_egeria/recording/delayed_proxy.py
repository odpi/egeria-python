"""
SPDX-License-Identifier: Apache-2.0
Copyright Contributors to the ODPi Egeria project.

A stand-in for "Egeria starting up" when recording the Launch scene.

Nothing listens on the listen port for the first DELAY seconds, so My Profile sees a refused
connection, exactly as when Egeria isn't running. After that, every connection is forwarded,
byte for byte (TLS included), to the real platform port, so My Profile's next retry succeeds.

Usage: python delayed_proxy.py [LISTEN_PORT] [TARGET_PORT] [DELAY_SECONDS] [LIFETIME_SECONDS]
       defaults: 9999 9443 15 180; the proxy exits by itself after LIFETIME seconds.

Author: Peter Coldicott
"""
import asyncio
import sys


async def pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    """Copy bytes from reader to writer until either side closes."""
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        writer.close()


async def forward(client_reader, client_writer, target_port: int) -> None:
    """Connect the accepted client to localhost:target_port and copy in both directions."""
    try:
        target_reader, target_writer = await asyncio.open_connection("127.0.0.1", target_port)
    except OSError:
        client_writer.close()
        return
    await asyncio.gather(pipe(client_reader, target_writer), pipe(target_reader, client_writer))


async def main(listen_port: int, target_port: int, delay: float, lifetime: float) -> None:
    """Wait delay seconds, then forward listen_port to target_port until lifetime seconds have passed."""
    await asyncio.sleep(delay)
    server = await asyncio.start_server(lambda r, w: forward(r, w, target_port), "127.0.0.1", listen_port)
    async with server:
        await asyncio.sleep(max(lifetime - delay, 1))


if __name__ == "__main__":
    args = [float(a) for a in sys.argv[1:5]]
    listen, target, wait, life = (args + [9999, 9443, 15, 180][len(args):])[:4]
    asyncio.run(main(int(listen), int(target), wait, life))
