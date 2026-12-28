# Hisense VIDAA TV for Home Assistant

A Home Assistant integration for Hisense TVs running **VIDAA**. It connects
**directly** to the TV's built-in MQTT broker, so there is no Mosquitto bridge
and no MQTT integration to set up.

> **Status:** works on a 2022 Hisense VIDAA TV (UK model 75A77GQTUK). Other VIDAA models
> will probably work but are untested. Reports and fixes are welcome.

## Features

- **Media player:** power, volume (see the soundbar note below), mute, input selection,
  installed apps as sources, channel change, and what's currently playing.
- **Remote:** send any remote-control key with `remote.send_command`.
- **Power on** via Wake-on-LAN, with a power-key fallback for TVs that only half-sleep.
- Local push updates, no cloud, no polling.

## Before you install: do you need a client certificate?

Many VIDAA TVs only accept MQTT connections from clients presenting a TLS client
certificate. The certificate comes from Hisense's own RemoteNOW app, and **it is not
included in this repository**. Check whether your TV needs one with the diagnostic tool:

```
pip install paho-mqtt
python tools/diagnose.py <TV_IP>
```

Turn the TV fully on first. If the result is `SSLV3_ALERT_HANDSHAKE_FAILURE`, your TV
needs the certificate. Community projects such as
[d3nd3/Hisense-mqtt-keyfiles](https://github.com/d3nd3/Hisense-mqtt-keyfiles) document where
to find it. Then run:

```
python tools/diagnose.py <TV_IP> --cert client_cert.pem --key client_key.pkcs8
```

The tool tells you which connection style works and walks you through pairing. Paste its
output into an issue if you need help.

## Install

### HACS (custom repository)

1. HACS → three-dot menu → **Custom repositories**.
2. Add `https://github.com/ttaggorf/ha-hisense-vidaa` as type **Integration**.
3. Install **Hisense VIDAA TV** and restart Home Assistant.

### Manual

Copy `custom_components/hisense_vidaa_local` into your `config/custom_components/` folder and
restart.

### Using it next to the community "VIDAA Smart TV" integration

This integration's domain is `hisense_vidaa_local`, so it can sit alongside the
community `vidaa` integration (for example one TV on each). Versions before 0.1.1 used the
domain `hisense_vidaa`, which the community integration also treats as its old name and
may try to migrate. If you installed 0.1.0, rename the folder to `hisense_vidaa_local`,
remove the old config entry and add the TV again.

## Set up

1. Put the certificate files (if needed) somewhere under `/config`, e.g. `/config/hisense/`.
2. Settings → Devices & services → **Add integration** → *Hisense VIDAA TV*.
3. Enter the TV's IP address and MAC address (used for Wake-on-LAN), and the certificate
   paths if the diagnostic tool said you need them. Relative paths are relative to `/config`.
4. Keep the TV fully on. Enter the 4-digit code shown on the TV if you're asked for one.

Give the TV a DHCP reservation so its IP doesn't change.

## Usage

Switch input (source names depend on your TV, see the `source_list` attribute):

```yaml
action: media_player.select_source
target:
  entity_id: media_player.living_room_tv
data:
  source: HDMI1
```

Launch an app:

```yaml
action: media_player.play_media
target:
  entity_id: media_player.living_room_tv
data:
  media_content_type: app
  media_content_id: Netflix
```

Press remote keys (`home`, `back`, `ok`, `up`, `down`, `left`, `right`, `menu`, `mute`,
`play`, `pause`, ... or raw `KEY_*` names):

```yaml
action: remote.send_command
target:
  entity_id: remote.living_room_tv_remote
data:
  command: [home, down, ok]
  delay_secs: 0.5
```

## Notes and known limits

- **Powering on is Wake-on-LAN only.** The TV must have Wake-on-LAN / network standby
  enabled, and Home Assistant must be on the same network segment (or you need a WoL relay).
  Wake-on-LAN over **Ethernet is far more reliable** than Wi-Fi; many TVs switch their Wi-Fi
  radio off in deep standby, and then nothing can wake them. Use the MAC for the connection
  the TV actually uses.
- **Soundbar over HDMI-ARC/eARC:** the TV's volume level only affects its own speakers, so
  the volume slider won't change a soundbar's volume (mute still works). Combine this entity
  with your soundbar's entity using Home Assistant's
  [Universal Media Player](https://www.home-assistant.io/integrations/universal/).
- A TV that is off is shown as `off`, never `unavailable`.
- Different firmware reports some values differently (e.g. the volume level arrives as
  `volume_type` 0 on some TVs and 1 on others; both are handled). If something doesn't show up,
  enable debug logging and open an issue:

```yaml
logger:
  logs:
    custom_components.hisense_vidaa_local: debug
```

## Credits

The VIDAA MQTT protocol is documented by the community. This integration's own code is
original, but it would not exist without the groundwork in
[sehaas/ha_hisense_tv](https://github.com/sehaas/ha_hisense_tv),
[newAM/hisensetv](https://github.com/newAM/hisensetv),
[Krazy998/mqtt-hisensetv](https://github.com/Krazy998/mqtt-hisensetv) and
[d3nd3/Hisense-mqtt-keyfiles](https://github.com/d3nd3/Hisense-mqtt-keyfiles).

This project is not affiliated with or endorsed by Hisense.

## Licence

MIT, see [LICENSE](LICENSE).
