"""Config flow: connect straight to the TV, then pair with the on-screen PIN."""
from __future__ import annotations

import logging
import os
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PIN, CONF_PORT
from homeassistant.helpers.device_registry import format_mac

from .const import (
    CONF_CERTFILE,
    CONF_KEYFILE,
    CONF_MAC,
    CONF_PASSWORD,
    CONF_USE_TLS,
    CONF_USERNAME,
    DEFAULT_NAME,
    DOMAIN,
)
from .vidaa_client import (
    DEFAULT_PORT,
    VidaaClient,
    VidaaConnectError,
    VidaaTimeout,
)

_LOGGER = logging.getLogger(__name__)


class HisenseVidaaConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for a Hisense VIDAA TV."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._client: VidaaClient | None = None
        self._pin_note = False

    async def _close_client(self) -> None:
        if self._client is not None:
            await self._client.async_disconnect()
            self._client = None

    def _user_schema(self, defaults: dict[str, Any] | None = None) -> vol.Schema:
        d = defaults or {}
        return vol.Schema(
            {
                vol.Required(CONF_HOST, default=d.get(CONF_HOST, "")): str,
                vol.Required(CONF_MAC, default=d.get(CONF_MAC, "")): str,
                vol.Optional(CONF_NAME, default=d.get(CONF_NAME, DEFAULT_NAME)): str,
                vol.Optional(CONF_USE_TLS, default=d.get(CONF_USE_TLS, True)): bool,
                vol.Optional(CONF_CERTFILE, default=d.get(CONF_CERTFILE, "")): str,
                vol.Optional(CONF_KEYFILE, default=d.get(CONF_KEYFILE, "")): str,
            }
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"error": ""}

        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            mac = format_mac(user_input[CONF_MAC].strip())
            certfile = (user_input.get(CONF_CERTFILE) or "").strip()
            keyfile = (user_input.get(CONF_KEYFILE) or "").strip()

            # Relative paths are relative to the HA config directory.
            if certfile and not os.path.isabs(certfile):
                certfile = self.hass.config.path(certfile)
            if keyfile and not os.path.isabs(keyfile):
                keyfile = self.hass.config.path(keyfile)

            for path in (certfile, keyfile):
                if path and not await self.hass.async_add_executor_job(os.path.isfile, path):
                    errors["base"] = "cert_not_found"
                    placeholders["error"] = path

            if len(mac.replace(":", "")) != 12:
                errors[CONF_MAC] = "invalid_mac"

            if not errors:
                await self.async_set_unique_id(mac)
                self._abort_if_unique_id_configured(updates={CONF_HOST: host})

                self._data = {
                    CONF_HOST: host,
                    CONF_PORT: DEFAULT_PORT,
                    CONF_MAC: mac,
                    CONF_NAME: user_input.get(CONF_NAME) or DEFAULT_NAME,
                    CONF_USE_TLS: user_input.get(CONF_USE_TLS, True),
                    CONF_CERTFILE: certfile,
                    CONF_KEYFILE: keyfile,
                    CONF_USERNAME: "",
                    CONF_PASSWORD: "",
                }
                await self._close_client()
                self._client = VidaaClient(
                    host,
                    use_tls=self._data[CONF_USE_TLS],
                    certfile=certfile or None,
                    keyfile=keyfile or None,
                    loop=self.hass.loop,
                )
                try:
                    await self._client.async_connect_once()
                except VidaaConnectError as err:
                    _LOGGER.warning("Could not connect to %s: %s", host, err)
                    errors["base"] = "cannot_connect"
                    placeholders["error"] = str(err)
                    await self._close_client()
                else:
                    status = await self._client.async_check_auth()
                    _LOGGER.debug("auth status: %s", status)
                    if status == "ok":
                        return await self._finish()
                    self._pin_note = status == "silent"
                    return await self.async_step_pin()

        return self.async_show_form(
            step_id="user",
            data_schema=self._user_schema(user_input),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_pin(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        assert self._client is not None

        if user_input is not None:
            pin = str(user_input.get(CONF_PIN) or "").strip()
            if not pin:
                # User chose to skip (TV already paired / showed no code).
                return await self._finish()
            try:
                reply = await self._client.async_send_pin(pin)
            except VidaaTimeout:
                errors["base"] = "no_reply"
            else:
                if str(reply.get("result")) == "1":
                    # Keep anything extra the TV hands back; some firmwares add tokens.
                    extra = {k: v for k, v in reply.items() if k != "result"}
                    if extra:
                        self._data["pairing_extra"] = extra
                    return await self._finish()
                errors["base"] = "invalid_pin"
                # Ask the TV to show a fresh code.
                await self._client.async_check_auth()

        return self.async_show_form(
            step_id="pin",
            data_schema=vol.Schema({vol.Optional(CONF_PIN): str}),
            errors=errors,
            description_placeholders={
                "note": (
                    "The TV did not answer the pairing check. If a 4-digit code is "
                    "showing on the TV, enter it; otherwise leave this empty to continue."
                    if self._pin_note
                    else "A 4-digit code should be showing on the TV. Enter it below."
                )
            },
        )

    async def _finish(self) -> ConfigFlowResult:
        await self._close_client()
        return self.async_create_entry(title=self._data[CONF_NAME], data=self._data)
