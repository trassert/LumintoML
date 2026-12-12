"""Offline account storage."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from modules import config

if TYPE_CHECKING:
    from modules.settings import Settings


class UserManager:
    """Manage offline accounts in the shared settings store."""

    def __init__(self, settings: Settings):
        self.settings = settings
        data = settings.get(config.cfg.settings.users_key) or {}
        self.users: list[dict] = data.get(config.cfg.settings.users_key, [])
        self.active: str | None = data.get(config.cfg.settings.active_key)
        if not self.users:
            self.add(config.cfg.offline.default_username)

    def save(self) -> None:
        """Save account configuration to the shared settings store."""
        self.settings.set(
            config.cfg.settings.users_key,
            {
                config.cfg.settings.active_key: self.active,
                config.cfg.settings.users_key: self.users,
            },
        )

    def current(self) -> dict:
        """Return active user account dict."""
        for user in self.users:
            if user["name"] == self.active:
                return user
        return self.users[0]

    def names(self) -> list[str]:
        """Return list of registered user names."""
        return [user["name"] for user in self.users]

    def select(self, name: str) -> None:
        """Select active account by name."""
        if name in self.names():
            self.active = name
            self.save()

    def add(self, name: str) -> None:
        """Add a new offline account and select it."""
        if name and name not in self.names():
            self.users.append(
                {
                    "name": name,
                    "uuid": str(uuid.uuid4()),
                    "token": config.cfg.offline.token,
                }
            )
            self.active = name
            self.save()

    def remove(self, name: str) -> None:
        """Remove an account while keeping at least one."""
        if len(self.users) <= 1:
            return
        self.users = [user for user in self.users if user["name"] != name]
        if self.active == name:
            self.active = self.users[0]["name"]
        self.save()
