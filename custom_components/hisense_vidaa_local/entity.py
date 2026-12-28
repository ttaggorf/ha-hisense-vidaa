"""Shared base entity."""
from __future__ import annotations

import asyncio
import logging

import wakeonlan

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_NAME
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import CONF_MAC, DEFAULT_NAME, DOMAIN
from .vidaa_client import VidaaClient

_LOGGER = logging.getLogger(__name__)


class HisenseVidaaEntity(Entity):
    """Base class: wires the client's push updates into HA state writes."""

    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, entry: ConfigEntry, client: VidaaClient) -> None:
        self._entry = entry
        self._client = client
        self._mac: str = entry.data[CONF_MAC]
        self._was_connected = False
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._mac)},
            connections={(CONNECTION_NETWORK_MAC, self._mac)},
            name=entry.data.get(CONF_NAME, DEFAULT_NAME),
            manufacturer="Hisense",
            model="VIDAA TV",
        )

    @property
    def available(self) -> bool:
        return True  # an unreachable TV is simply "off"

    @property
    def tv_on(self) -> bool:
        return self._client.connected and not self._client.asleep

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._client.add_listener(self._on_client_update))

    def _on_client_update(self) -> None:
        connected = self._client.connected
        if connected and not self._was_connected:
            # (Re)connected: ask the TV for everything after it has settled.
            self.hass.loop.call_later(2, self._client.refresh)
        self._was_connected = connected
        self.async_write_ha_state()

    async def async_wake(self) -> None:
        """Wake-on-LAN. VIDAA TVs often cannot be woken over MQTT."""
        _LOGGER.debug("Sending magic packet to %s", self._mac)
        await self.hass.async_add_executor_job(wakeonlan.send_magic_packet, self._mac)
        # Some VIDAA TVs only "fake sleep": the MQTT broker stays up and the
        # power key wakes them even when the magic packet is ignored.
        if self._client.connected and self._client.asleep:
            _LOGGER.debug("TV is in fake sleep, sending KEY_POWER as well")
            self._client.send_key("KEY_POWER")
        await asyncio.sleep(0)
