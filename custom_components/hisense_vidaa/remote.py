"""Remote entity: send any remote-control key to the TV."""
from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Any

from homeassistant.components.remote import ATTR_DELAY_SECS, ATTR_NUM_REPEATS, RemoteEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import HisenseVidaaConfigEntry
from .const import KEY_ALIASES
from .entity import HisenseVidaaEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: HisenseVidaaConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([HisenseVidaaRemote(entry, entry.runtime_data)])


class HisenseVidaaRemote(HisenseVidaaEntity, RemoteEntity):
    _attr_name = "Remote"

    def __init__(self, entry, client) -> None:
        super().__init__(entry, client)
        self._attr_unique_id = f"{self._mac}_remote"

    @property
    def is_on(self) -> bool:
        return self.tv_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.async_wake()

    async def async_turn_off(self, **kwargs: Any) -> None:
        if self.tv_on:
            self._client.send_key("KEY_POWER")

    async def async_send_command(self, command: Iterable[str], **kwargs: Any) -> None:
        repeats = int(kwargs.get(ATTR_NUM_REPEATS, 1))
        delay = float(kwargs.get(ATTR_DELAY_SECS, 0.3))
        for _ in range(repeats):
            for cmd in command:
                key = KEY_ALIASES.get(cmd.lower(), cmd)
                if not key.upper().startswith("KEY_"):
                    key = f"KEY_{key.upper()}"
                self._client.send_key(key.upper())
                await asyncio.sleep(delay)
