"""Application constants and user configuration."""

from pathlib import Path

from sycm import ConfigManager

cfg = ConfigManager("config.yml", defaults=Path("defaults") / "config.yml")

APP_ID = "com.example.MinecraftLauncher"
APP_NAME = "Minecraft Launcher"
PROFILE_MARKER = ".pythongi"
USERS_FILE = "launcher_users.json"

WINDOW_SIZE = (820, 560)
SIDEBAR_MIN_WIDTH = 200
SIDEBAR_MAX_WIDTH = 260
COLLAPSE_BREAKPOINT = "max-width: 620sp"
CONTENT_MAX_WIDTH = 560
CONTENT_SPACING = 24
CONTENT_MARGIN = 24
BAR_SPACING = 12
TOAST_TIMEOUT = 3
AVATAR_HEADER = 22
AVATAR_ROW = 32
POPOVER_WIDTH = 260
SPINNER_SIZE = 16
NICK_MAX_WIDTH = 12

VANILLA = "vanilla"
LOADERS: tuple[tuple[str, str], ...] = (
    (VANILLA, "Vanilla"),
    ("fabric", "Fabric"),
    ("forge", "Forge"),
    ("neoforge", "NeoForge"),
)
LOADER_NAMES = dict(LOADERS)

ICON_SIDEBAR_SHOW = "sidebar-show-symbolic"
ICON_SIDEBAR_HIDE = "sidebar-hide-symbolic"
ICON_FOLDER = "folder-symbolic"
ICON_FOLDER_OPEN = "folder-open-symbolic"
ICON_DOWNLOAD = "folder-download-symbolic"
ICON_PLAY = "media-playback-start-symbolic"
ICON_ADD = "list-add-symbolic"
ICON_REMOVE = "user-trash-symbolic"
ICON_CHECK = "object-select-symbolic"

OFFLINE_UUID = "00000000-0000-0000-0000-000000000000"
OFFLINE_TOKEN = "0"
DEFAULT_USERNAME = "Player"
