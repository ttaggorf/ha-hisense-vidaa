"""Direct MQTT client for Hisense VIDAA TVs.

No Home Assistant imports in this file on purpose: the standalone
tools/diagnose.py script loads it directly, and so does the integration.

How the TV works (as far as the open-source ecosystem has documented it):
  * The TV runs an MQTT broker on TCP 36669 (usually TLS, certificate not
    verifiable) protected by a fixed username/password. Some models also
    insist on a TLS *client* certificate.
  * We publish commands to   /remoteapp/tv/<service>/<client>/actions/<action>
  * The TV answers/pushes on /remoteapp/mobile/<client>/...  (replies to us)
                         and /remoteapp/mobile/broadcast/... (state changes)
  * First use needs pairing: the TV shows a 4-digit PIN which we send back
    with the `authenticationcode` action.
"""
from __future__ import annotations

import asyncio
import collections
import json
import logging
import ssl
import threading
import time
from typing import Any, Callable

import paho.mqtt.client as mqtt

_LOGGER = logging.getLogger(__name__)

DEFAULT_PORT = 36669
DEFAULT_USERNAME = "hisenseservice"
DEFAULT_PASSWORD = "multimqttservice"
DEFAULT_CLIENT_ID = "HomeAssistant"

_PAHO_V2 = hasattr(mqtt, "CallbackAPIVersion")
_TIMEOUT = object()  # sentinel: a wait timed out (distinct from a None payload)


class VidaaError(Exception):
    """Base error."""


class VidaaConnectError(VidaaError):
    """Could not open the MQTT connection (message explains why)."""


class VidaaTimeout(VidaaError):
    """TV did not answer in time."""


def build_ssl_context(certfile: str | None = None, keyfile: str | None = None) -> ssl.SSLContext:
    """TLS context that accepts the TV's self-signed cert and legacy ciphers.

    Blocking (reads files) - call from an executor inside Home Assistant.
    """
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        # Older TV firmwares offer weak parameters that OpenSSL rejects by default.
        ctx.set_ciphers("DEFAULT:@SECLEVEL=0")
    except ssl.SSLError:  # pragma: no cover
        pass
    try:
        ctx.minimum_version = ssl.TLSVersion.TLSv1
    except (ValueError, AttributeError):  # pragma: no cover
        pass
    if certfile:
        ctx.load_cert_chain(certfile, keyfile or None)
    return ctx


class VidaaClient:
    """Persistent, auto-reconnecting client with an asyncio-friendly API."""

    def __init__(
        self,
        host: str,
        *,
        port: int = DEFAULT_PORT,
        username: str = DEFAULT_USERNAME,
        password: str = DEFAULT_PASSWORD,
        client_id: str = DEFAULT_CLIENT_ID,
        use_tls: bool = True,
        certfile: str | None = None,
        keyfile: str | None = None,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.client_id = client_id
        self.use_tls = use_tls
        self.certfile = certfile
        self.keyfile = keyfile
        self._loop = loop or asyncio.get_event_loop()

        self.connected = False
        self.last_error: str | None = None
        self.last_message_at: float | None = None
        self.recent: collections.deque = collections.deque(maxlen=60)

        # ---- device state (updated from MQTT messages) ----
        self.volume: int | None = None
        self.muted: bool | None = None
        self.sources: list[dict[str, Any]] = []
        self.apps: list[dict[str, Any]] = []
        self.current: dict[str, Any] = {}  # last ui_service/state payload
        self.asleep: bool = False
        self.auth_needed: bool = False
        self.auth_result: dict[str, Any] | None = None

        self._listeners: list[Callable[[], None]] = []
        self._raw_listeners: list[Callable[[str, Any], None]] = []
        self._pending: dict[str, list[asyncio.Future]] = {}
        self._client: mqtt.Client | None = None
        self._connected_evt = threading.Event()

    # ------------------------------------------------------------------ setup
    def _make_client(self) -> mqtt.Client:
        if _PAHO_V2:
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=self.client_id)
        else:  # paho 1.x
            client = mqtt.Client(client_id=self.client_id)
        client.username_pw_set(self.username, self.password)
        if self.use_tls:
            client.tls_set_context(build_ssl_context(self.certfile, self.keyfile))
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        client.reconnect_delay_set(min_delay=2, max_delay=30)
        return client

    async def async_connect_once(self, timeout: float = 8.0) -> None:
        """Connect and raise a VidaaConnectError with a useful reason on failure.

        Used by the config flow and the diagnose tool. Starts the network loop
        on success.
        """
        self.last_error = None
        self._connected_evt.clear()

        def _blocking() -> None:
            client = self._make_client()
            client.connect(self.host, self.port, keepalive=30)
            self._client = client
            client.loop_start()

        try:
            await self._loop.run_in_executor(None, _blocking)
        except ssl.SSLError as err:
            raise VidaaConnectError(f"TLS handshake failed: {err}") from err
        except (OSError, TimeoutError) as err:
            if self.use_tls and "handshake" in str(err).lower():
                raise VidaaConnectError(
                    f"TLS handshake timed out ({err}). The port may speak plain MQTT, or the TV may "
                    "want a client certificate."
                ) from err
            raise VidaaConnectError(f"TCP connection failed: {err}") from err
        except Exception as err:  # noqa: BLE001
            raise VidaaConnectError(f"Connection failed: {err}") from err

        ok = await self._loop.run_in_executor(None, self._connected_evt.wait, timeout)
        if not ok or not self.connected:
            await self.async_disconnect()
            raise VidaaConnectError(self.last_error or "TV did not accept the MQTT login (no CONNACK)")

    async def async_start(self) -> None:
        """Runtime mode: connect in the background and keep reconnecting forever."""

        def _blocking() -> None:
            client = self._make_client()
            self._client = client
            client.connect_async(self.host, self.port, keepalive=30)
            client.loop_start()

        await self._loop.run_in_executor(None, _blocking)

    async def async_disconnect(self) -> None:
        client, self._client = self._client, None
        self.connected = False
        if client is None:
            return

        def _blocking() -> None:
            try:
                client.disconnect()
            finally:
                client.loop_stop()

        await self._loop.run_in_executor(None, _blocking)

    # -------------------------------------------------------------- listeners
    def add_listener(self, cb: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(cb)
        return lambda: self._listeners.remove(cb) if cb in self._listeners else None

    def add_raw_listener(self, cb: Callable[[str, Any], None]) -> Callable[[], None]:
        self._raw_listeners.append(cb)
        return lambda: self._raw_listeners.remove(cb) if cb in self._raw_listeners else None

    def _notify(self) -> None:
        for cb in list(self._listeners):
            try:
                cb()
            except Exception:  # noqa: BLE001
                _LOGGER.exception("listener failed")

    # ------------------------------------------------------- paho (bg thread)
    def _on_connect(self, client, userdata, flags, rc, props=None) -> None:  # noqa: ANN001
        failed = getattr(rc, "is_failure", None)
        failed = bool(failed) if failed is not None else rc != 0
        if failed:
            self.last_error = f"Broker refused the login: {rc} (bad username/password or client certificate required)"
            _LOGGER.debug(self.last_error)
            self.connected = False
            self._connected_evt.set()
            return
        client.subscribe(f"/remoteapp/mobile/{self.client_id}/#")
        client.subscribe("/remoteapp/mobile/broadcast/#")
        self.connected = True
        self.asleep = False
        self._connected_evt.set()
        self._loop.call_soon_threadsafe(self._notify)

    def _on_disconnect(self, client, userdata, *args) -> None:  # noqa: ANN001
        self.connected = False
        self._connected_evt.clear()
        self._loop.call_soon_threadsafe(self._notify)

    def _on_message(self, client, userdata, msg) -> None:  # noqa: ANN001
        raw = msg.payload.decode("utf-8", errors="replace") if msg.payload else ""
        try:
            payload: Any = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            payload = raw
        self._loop.call_soon_threadsafe(self._handle, msg.topic, payload, bool(msg.retain))

    # ------------------------------------------------- message handling (loop)
    def _handle(self, topic: str, payload: Any, retained: bool) -> None:
        self.last_message_at = time.monotonic()
        self.recent.append((time.strftime("%H:%M:%S"), topic, payload))
        _LOGGER.debug("RX %s %s", topic, payload)
        for cb in list(self._raw_listeners):
            try:
                cb(topic, payload)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("raw listener failed")

        key = None
        if topic.endswith("/data/sourcelist"):
            key = "sourcelist"
            if isinstance(payload, list):
                self.sources = [s for s in payload if isinstance(s, dict)]
                self.asleep = False
        elif topic.endswith("/data/applist"):
            key = "applist"
            if isinstance(payload, list):
                self.apps = [a for a in payload if isinstance(a, dict)]
        elif topic.endswith("/data/authenticationcode"):
            key = "authenticationcode"
            self.auth_result = payload if isinstance(payload, dict) else {"raw": payload}
        elif topic.endswith("/data/authentication"):
            key = "authentication"
            self.auth_needed = True
        elif topic.endswith("/ui_service/state"):
            key = "state"
            if isinstance(payload, dict):
                self.current = payload
                if payload.get("statetype") == "fake_sleep_0":
                    self.asleep = True
                else:
                    self.asleep = False
        elif topic.endswith("/actions/tvsleep"):
            self.asleep = True
        elif topic.endswith("/actions/volumechange") or topic.endswith("/data/getvolume"):
            key = "volume"
            self._apply_volume(payload)
        elif isinstance(payload, dict) and "volume_type" in payload:
            key = "volume"
            self._apply_volume(payload)

        if key:
            for fut in self._pending.pop(key, []):
                if not fut.done():
                    fut.set_result(payload)
        self._notify()

    def _apply_volume(self, payload: Any) -> None:
        if not isinstance(payload, dict):
            return
        vtype, val = payload.get("volume_type"), payload.get("volume_value")
        # Older firmwares report the level as type 0; yours (2022 VIDAA) sends
        # it as type 1. Type 2 is mute on both.
        if vtype in (0, 1) and isinstance(val, (int, float)):
            self.volume = int(val)
        elif vtype == 2:
            self.muted = val == 1

    # ---------------------------------------------------------------- commands
    def publish(self, service: str, action: str, payload: Any = "") -> None:
        """Fire-and-forget command."""
        if self._client is None:
            raise VidaaError("not started")
        if isinstance(payload, (dict, list)):
            payload = json.dumps(payload)
        elif payload is None:
            payload = ""
        topic = f"/remoteapp/tv/{service}/{self.client_id}/actions/{action}"
        _LOGGER.debug("TX %s %s", topic, payload)
        self._client.publish(topic, payload=str(payload), qos=0)

    async def request(
        self, service: str, action: str, payload: Any, key: str, timeout: float = 6.0
    ) -> Any:
        """Publish and wait for the next message of kind `key`."""
        fut = self._loop.create_future()
        self._pending.setdefault(key, []).append(fut)
        self.publish(service, action, payload)
        try:
            return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError as err:
            raise VidaaTimeout(f"no '{key}' reply to {service}/{action} in {timeout:.0f}s") from err
        finally:
            lst = self._pending.get(key, [])
            if fut in lst:
                lst.remove(fut)

    # high level helpers -------------------------------------------------------
    def send_key(self, key: str) -> None:
        self.publish("remote_service", "sendkey", key)

    def set_volume(self, level: int) -> None:
        self.publish("platform_service", "changevolume", str(max(0, min(100, int(level)))))

    def change_source(self, source: dict[str, Any]) -> None:
        self.publish(
            "ui_service",
            "changesource",
            {"sourceid": str(source.get("sourceid")), "sourcename": source.get("sourcename")},
        )

    def launch_app(self, app: dict[str, Any]) -> None:
        self.publish(
            "ui_service",
            "launchapp",
            {"appId": app.get("appId"), "name": app.get("name"), "url": app.get("url")},
        )

    def refresh(self) -> None:
        """Ask the TV to (re)send everything we care about."""
        self.publish("ui_service", "gettvstate", "")
        self.publish("platform_service", "getvolume", "")
        self.publish("ui_service", "sourcelist", "")
        self.publish("ui_service", "applist", "")

    async def async_check_auth(self, timeout: float = 6.0) -> str:
        """Return 'ok', 'pin' or 'silent' after poking the TV."""
        self.auth_needed = False
        # NB: the TV pushes a `state` broadcast to every client on connect, even
        # unpaired ones, so that is NOT proof we are authorised. Only a source
        # list means "paired"; an `authentication` message means "PIN needed".
        waits = {
            "pin": asyncio.ensure_future(self._wait_key("authentication", timeout)),
            "ok": asyncio.ensure_future(self._wait_key("sourcelist", timeout)),
        }
        self.publish("ui_service", "gettvstate", "")
        self.publish("ui_service", "sourcelist", "")
        done, pending = await asyncio.wait(waits.values(), return_when=asyncio.FIRST_COMPLETED)
        for p in pending:
            p.cancel()
        if self.auth_needed or (waits["pin"] in done and waits["pin"].result() is not _TIMEOUT):
            return "pin"
        if waits["ok"] in done and waits["ok"].result() is not _TIMEOUT:
            return "ok"
        return "silent"

    async def _wait_key(self, key: str, timeout: float) -> Any:
        """Wait for a message of kind `key`; returns _TIMEOUT instead of raising."""
        fut = self._loop.create_future()
        self._pending.setdefault(key, []).append(fut)
        try:
            return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            return _TIMEOUT
        finally:
            lst = self._pending.get(key, [])
            if fut in lst:
                lst.remove(fut)

    async def async_send_pin(self, pin: str | int, timeout: float = 8.0) -> dict[str, Any]:
        """Send the 4-digit PIN; returns the TV's reply dict (result==1 means accepted)."""
        reply = await self.request(
            "ui_service", "authenticationcode", {"authNum": str(pin)}, "authenticationcode", timeout
        )
        return reply if isinstance(reply, dict) else {"raw": reply}
