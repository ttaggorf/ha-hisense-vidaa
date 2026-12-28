"""Constants for the Hisense VIDAA integration."""

DOMAIN = "hisense_vidaa_local"
DEFAULT_NAME = "Hisense TV"

CONF_MAC = "mac"
CONF_USE_TLS = "use_tls"
CONF_CERTFILE = "certfile"
CONF_KEYFILE = "keyfile"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"

APP_SOURCE_PREFIX = "App: "
HOME_SOURCE = "Home / Apps"

# Keys offered by the remote entity (VIDAA names). Anything starting with KEY_ is passed through.
KNOWN_KEYS = [
    "KEY_POWER", "KEY_UP", "KEY_DOWN", "KEY_LEFT", "KEY_RIGHT", "KEY_OK", "KEY_MENU",
    "KEY_RETURNS", "KEY_EXIT", "KEY_HOME", "KEY_VOLUMEUP", "KEY_VOLUMEDOWN", "KEY_MUTE",
    "KEY_CHANNELUP", "KEY_CHANNELDOWN", "KEY_PLAY", "KEY_PAUSE", "KEY_STOP",
    "KEY_FORWARDS", "KEY_BACK", "KEY_SUBTITLE", "KEY_0", "KEY_1", "KEY_2", "KEY_3",
    "KEY_4", "KEY_5", "KEY_6", "KEY_7", "KEY_8", "KEY_9",
]

# Friendly aliases accepted by remote.send_command
KEY_ALIASES = {
    "power": "KEY_POWER", "up": "KEY_UP", "down": "KEY_DOWN", "left": "KEY_LEFT",
    "right": "KEY_RIGHT", "ok": "KEY_OK", "select": "KEY_OK", "enter": "KEY_OK",
    "menu": "KEY_MENU", "back": "KEY_RETURNS", "return": "KEY_RETURNS",
    "exit": "KEY_EXIT", "home": "KEY_HOME", "volume_up": "KEY_VOLUMEUP",
    "volume_down": "KEY_VOLUMEDOWN", "mute": "KEY_MUTE", "channel_up": "KEY_CHANNELUP",
    "channel_down": "KEY_CHANNELDOWN", "play": "KEY_PLAY", "pause": "KEY_PAUSE",
    "stop": "KEY_STOP", "fast_forward": "KEY_FORWARDS", "rewind": "KEY_BACK",
    "subtitle": "KEY_SUBTITLE",
}
