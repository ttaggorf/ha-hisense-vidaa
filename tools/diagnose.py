#!/usr/bin/env python3
"""Hisense VIDAA connection diagnostic.

Run this from any machine on the same network as the TV (a laptop is fine).
It works out WHICH connection style your TV accepts and prints exactly where
things break, so you are not guessing.

    pip install paho-mqtt
    python diagnose.py 192.168.1.50
    python diagnose.py 192.168.1.50 --cert client.pem --key client.key
    python diagnose.py 192.168.1.50 --pin 1234        # if the TV shows a code

Turn the TV fully ON first (not standby).
"""
from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import pathlib
import socket
import sys

HERE = pathlib.Path(__file__).resolve().parent
CLIENT_PY = HERE.parent / "custom_components" / "hisense_vidaa_local" / "vidaa_client.py"


def load_client_module():
    spec = importlib.util.spec_from_file_location("vidaa_client", CLIENT_PY)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["vidaa_client"] = mod
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def hr(title: str) -> None:
    print(f"\n=== {title} ===")


def tcp_check(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=4):
            return True
    except OSError as err:
        print(f"  FAIL  cannot open TCP {host}:{port} -> {err}")
        return False


async def try_variant(vc, host, port, label, **kw):
    client = vc.VidaaClient(host, port=port, loop=asyncio.get_running_loop(), **kw)
    try:
        await client.async_connect_once(timeout=8)
    except vc.VidaaConnectError as err:
        print(f"  FAIL  {label}: {err}")
        await client.async_disconnect()
        return None
    print(f"  OK    {label}: MQTT login accepted")
    return client


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("host")
    ap.add_argument("--port", type=int, default=36669)
    ap.add_argument("--cert", help="TLS client certificate (PEM), if your TV needs one")
    ap.add_argument("--key", help="TLS client key (PEM)")
    ap.add_argument("--user", default=None)
    ap.add_argument("--password", default=None)
    ap.add_argument("--pin", help="4-digit pairing code shown on the TV")
    args = ap.parse_args()

    vc = load_client_module()
    user = args.user or vc.DEFAULT_USERNAME
    pw = args.password or vc.DEFAULT_PASSWORD

    hr("1. Is the TV's MQTT port reachable?")
    if not tcp_check(args.host, args.port):
        print(
            "\nThe TV is not listening. Check: TV is fully on (not standby), the IP is right,\n"
            "and nothing (VLAN/firewall) blocks TCP 36669 between this machine and the TV."
        )
        return 1
    print(f"  OK    TCP {args.host}:{args.port} is open")

    hr("2. Which connection style does the TV accept?")
    variants = [
        ("TLS, no client cert", dict(use_tls=True)),
        ("plain TCP (no TLS)", dict(use_tls=False)),
    ]
    if args.cert:
        variants.insert(0, ("TLS + your client cert", dict(use_tls=True, certfile=args.cert, keyfile=args.key)))
    client = None
    for label, kw in variants:
        client = await try_variant(vc, args.host, args.port, label, username=user, password=pw, **kw)
        if client:
            break
    if client is None:
        print(
            "\nNo variant connected.\n"
            "  * 'TLS handshake failed ... certificate required' => your TV needs a client\n"
            "    certificate: rerun with --cert and --key.\n"
            "  * 'Broker refused the login' => username/password differ on your firmware;\n"
            "    try --user / --password.\n"
            "  * Everything times out => try power-cycling the TV, then rerun."
        )
        return 2

    seen: list[tuple[str, object]] = []
    client.add_raw_listener(lambda t, p: seen.append((t, p)))

    hr("3. Pairing")
    status = await client.async_check_auth(timeout=6)
    print(f"  TV says: {status}")
    if status in ("pin", "silent") and (status == "pin" or args.pin):
        pin = args.pin or input("  A 4-digit code should be on the TV screen. Enter it: ").strip()
        try:
            reply = await client.async_send_pin(pin)
            print(f"  PIN reply: {json.dumps(reply)}")
            if str(reply.get("result")) != "1":
                print("  Pairing was rejected - check the code and rerun.")
        except vc.VidaaTimeout as err:
            print(f"  FAIL  {err}")
    elif status == "silent":
        print("  The TV did not answer. It may still be waking up - rerun in a minute,")
        print("  or it uses different topics (the traffic dump below will show).")

    hr("4. What does the TV tell us?")
    client.refresh()
    await asyncio.sleep(4)
    print(f"  volume : {client.volume}   muted: {client.muted}")
    print(f"  sources: {[s.get('sourcename') for s in client.sources]}")
    print(f"  apps   : {[a.get('name') for a in client.apps][:20]}")
    print(f"  state  : {json.dumps(client.current)}")

    hr("5. Raw traffic (paste this back if anything above looks wrong)")
    for topic, payload in seen[-40:]:
        text = json.dumps(payload) if not isinstance(payload, str) else payload
        print(f"  {topic}\n      {text[:300]}")
    if not seen:
        print("  (nothing received)")

    await client.async_disconnect()
    print("\nDone.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
