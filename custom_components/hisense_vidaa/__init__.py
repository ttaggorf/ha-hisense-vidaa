"""Hisense VIDAA TV integration - talks to the TV's own MQTT broker directly."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant

from .const import CONF_CERTFILE, CONF_KEYFILE, CONF_PASSWORD, CONF_USE_TLS, CONF_USERNAME
from .vidaa_client import (
    DEFAULT_PASSWORD,
    DEFAULT_PORT,
    DEFAULT_USERNAME,
    VidaaClient,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.MEDIA_PLAYER, Platform.REMOTE]

type HisenseVidaaConfigEntry = ConfigEntry[VidaaClient]


def client_from_entry(hass: HomeAssistant, entry: ConfigEntry) -> VidaaClient:
    data = entry.data
    return VidaaClient(
        data[CONF_HOST],
        port=data.get(CONF_PORT, DEFAULT_PORT),
        username=data.get(CONF_USERNAME) or DEFAULT_USERNAME,
        password=data.get(CONF_PASSWORD) or DEFAULT_PASSWORD,
        use_tls=data.get(CONF_USE_TLS, True),
        certfile=data.get(CONF_CERTFILE) or None,
        keyfile=data.get(CONF_KEYFILE) or None,
        loop=hass.loop,
    )


async def async_setup_entry(hass: HomeAssistant, entry: HisenseVidaaConfigEntry) -> bool:
    """Start the background MQTT connection (never fails just because the TV is off)."""
    client = client_from_entry(hass, entry)
    await client.async_start()
    entry.runtime_data = client
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HisenseVidaaConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await entry.runtime_data.async_disconnect()
    return ok
