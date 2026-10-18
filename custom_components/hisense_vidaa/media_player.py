"""Media player entity for a Hisense VIDAA TV."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import HisenseVidaaConfigEntry
from .const import APP_SOURCE_PREFIX, HOME_SOURCE
from .entity import HisenseVidaaEntity

_LOGGER = logging.getLogger(__name__)

SUPPORTED = (
    MediaPlayerEntityFeature.TURN_ON
    | MediaPlayerEntityFeature.TURN_OFF
    | MediaPlayerEntityFeature.VOLUME_SET
    | MediaPlayerEntityFeature.VOLUME_STEP
    | MediaPlayerEntityFeature.VOLUME_MUTE
    | MediaPlayerEntityFeature.SELECT_SOURCE
    | MediaPlayerEntityFeature.PLAY_MEDIA
)


async def async_setup_entry(
    hass: HomeAssistant, entry: HisenseVidaaConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([HisenseVidaaMediaPlayer(entry, entry.runtime_data)])


class HisenseVidaaMediaPlayer(HisenseVidaaEntity, MediaPlayerEntity):
    """The TV."""

    _attr_name = None  # use the device name
    _attr_device_class = MediaPlayerDeviceClass.TV
    _attr_supported_features = SUPPORTED

    def __init__(self, entry, client) -> None:
        super().__init__(entry, client)
        self._attr_unique_id = f"{self._mac}_media_player"

    # ------------------------------------------------------------------ state
    @property
    def state(self) -> MediaPlayerState:
        return MediaPlayerState.ON if self.tv_on else MediaPlayerState.OFF

    @property
    def volume_level(self) -> float | None:
        v = self._client.volume
        return None if v is None else v / 100

    @property
    def is_volume_muted(self) -> bool | None:
        return self._client.muted

    @property
    def source_list(self) -> list[str]:
        names = [s.get("sourcename") for s in self._client.sources if s.get("sourcename")]
        apps = [APP_SOURCE_PREFIX + a["name"] for a in self._client.apps if a.get("name")]
        return names + [HOME_SOURCE] + apps

    @property
    def source(self) -> str | None:
        if not self.tv_on:
            return None
        cur = self._client.current
        stype = cur.get("statetype")
        if stype == "sourceswitch":
            return cur.get("sourcename")
        if stype == "livetv":
            return "TV"
        if stype == "app":
            return APP_SOURCE_PREFIX + str(cur.get("name"))
        if stype == "remote_launcher":
            return HOME_SOURCE
        return None

    @property
    def media_title(self) -> str | None:
        if not self.tv_on:
            return None
        cur = self._client.current
        stype = cur.get("statetype")
        if stype == "livetv":
            return cur.get("progname")
        if stype == "app":
            return cur.get("name")
        if stype == "sourceswitch":
            return cur.get("displayname")
        if stype == "remote_launcher":
            return "Home"
        return None

    @property
    def media_channel(self) -> str | None:
        if not self.tv_on:
            return None
        cur = self._client.current
        if cur.get("statetype") == "livetv":
            name, num = cur.get("channel_name"), cur.get("channel_num")
            return f"{name} ({num})" if num else name
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"mqtt_connected": self._client.connected, "tv_state": self._client.current}

    # --------------------------------------------------------------- commands
    async def async_turn_on(self) -> None:
        await self.async_wake()

    async def async_turn_off(self) -> None:
        if self.tv_on:
            self._client.send_key("KEY_POWER")

    async def async_set_volume_level(self, volume: float) -> None:
        self._client.volume = int(volume * 100)
        self._client.set_volume(self._client.volume)
        self.async_write_ha_state()

    async def async_volume_up(self) -> None:
        self._client.send_key("KEY_VOLUMEUP")

    async def async_volume_down(self) -> None:
        self._client.send_key("KEY_VOLUMEDOWN")

    async def async_mute_volume(self, mute: bool) -> None:
        # The TV only offers a toggle, so avoid toggling the wrong way.
        if self._client.muted is None or self._client.muted != mute:
            self._client.send_key("KEY_MUTE")
        self._client.muted = mute
        self.async_write_ha_state()

    async def async_select_source(self, source: str) -> None:
        if source == HOME_SOURCE:
            self._client.send_key("KEY_HOME")
            return
        if source.startswith(APP_SOURCE_PREFIX):
            name = source[len(APP_SOURCE_PREFIX):]
            app = next((a for a in self._client.apps if a.get("name") == name), None)
            if app:
                self._client.launch_app(app)
            else:
                _LOGGER.warning("Unknown app %s", name)
            return
        src = next((s for s in self._client.sources if s.get("sourcename") == source), None)
        if src:
            self._client.change_source(src)
        else:
            _LOGGER.warning("Unknown source %s", source)

    async def async_play_media(self, media_type: str, media_id: str, **kwargs: Any) -> None:
        """media_type 'app' (name or appId) or 'channel' (channel_param)."""
        if media_type == MediaType.APP or media_type == "app":
            wanted = media_id.lower()
            app = next(
                (
                    a
                    for a in self._client.apps
                    if str(a.get("appId", "")).lower() == wanted or str(a.get("name", "")).lower() == wanted
                ),
                None,
            )
            if app is None:
                _LOGGER.warning("App %s not found. Known: %s", media_id, [a.get("name") for a in self._client.apps])
                return
            self._client.launch_app(app)
        elif media_type == MediaType.CHANNEL or media_type == "channel":
            self._client.publish("ui_service", "changechannel", {"channel_param": media_id})
        else:
            _LOGGER.warning("Unsupported media_type %s (use 'app' or 'channel')", media_type)
