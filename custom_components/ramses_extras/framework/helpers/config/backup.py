"""Config entry options backup before one-way storage migrations.

Migrations (e.g. the spike-config move and the per-fan co2/temp move)
rewrite the config entry options in place.  To keep a downgrade path
open, the pre-migration options are snapshotted into a HA storage file
(``.storage/ramses_extras.config_backup``) before the first write.  Old
versions simply ignore the file; restoring is a manual but possible
operation.
"""

from __future__ import annotations

import logging
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any

from homeassistant.helpers.storage import Store

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
STORAGE_KEY = "ramses_extras.config_backup"

# Keep a bounded history: the first entry is the original pre-migration
# config, later entries cover subsequent upgrades.
MAX_BACKUPS_PER_ENTRY = 5


async def async_backup_options_before_migration(
    hass: Any,
    entry: Any,
    migration_names: list[str],
) -> bool:
    """Snapshot the entry's current options before a migration writes.

    Appends a timestamped record (capped per entry) to the backup store.
    Failures are logged but never block the migration itself — losing a
    backup is preferable to breaking setup.

    :param hass: Home Assistant instance
    :param entry: Config entry being migrated
    :param migration_names: Names of the migrations about to run
    :return: Whether a backup record was written
    """
    try:
        store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        data = await store.async_load() or {}
        entries = data.setdefault("entries", {})
        record = entries.setdefault(entry.entry_id, {"backups": []})
        backups = record.setdefault("backups", [])

        backups.append(
            {
                "at": datetime.now(UTC).isoformat(),
                "migrations": list(migration_names),
                "options": deepcopy(dict(entry.options or {})),
                "data": deepcopy(dict(entry.data or {})),
            }
        )
        del backups[:-MAX_BACKUPS_PER_ENTRY]

        await store.async_save(data)
        _LOGGER.info(
            "Backed up config entry options before migration (%s); "
            "stored in .storage/%s",
            ", ".join(migration_names),
            STORAGE_KEY,
        )
        return True
    except Exception as err:  # backup must never break setup
        _LOGGER.warning("Config backup before migration failed: %s", err)
        return False


__all__ = ["async_backup_options_before_migration"]
