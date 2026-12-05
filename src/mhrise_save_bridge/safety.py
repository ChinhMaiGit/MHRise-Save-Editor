"""Safety net around writes: backups, atomic replace, running-game check, Cloud reminder, live-folder guard."""

import datetime as dt
import os
import shutil

from pathlib import Path

from mhrise_save_bridge import steam
from mhrise_save_bridge.constants import RISE_APP_ID

CLOUD_REMINDER = (
    "Before continuing: turn Steam Cloud OFF for Monster Hunter Rise\n"
    "  (Steam > Library > right-click Monster Hunter Rise > Properties > General >\n"
    "   untick 'Keep games saves in the Steam Cloud'), otherwise Steam may restore the old save."
)


class SafetyError(Exception):
    """A safety check refused the operation."""


def backup_root():
    """~/mhrise-save-bridge-backups, or the folder in $MHRISE_BACKUP_DIR."""
    override = os.environ.get("MHRISE_BACKUP_DIR")
    return Path(override) if override else Path.home() / "mhrise-save-bridge-backups"


def make_backup(save_dir):
    """Copy the whole target folder to a timestamped folder; returns its path."""
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    target = backup_root() / stamp
    shutil.copytree(
        src = save_dir,
        dst = target,
    )
    return target


def make_file_backup(files, label = "edit"):
    """Copy just the files about to change into <backup root>/<time>-<label>/."""
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    target = backup_root() / f"{stamp}-{label}"
    target.mkdir(
        parents = True,
        exist_ok = False,
    )
    for source in files:
        shutil.copy2(
            src = source,
            dst = target / Path(source).name,
        )
    return target


def write_atomic(path, data):
    path = Path(path)
    temp = path.with_name(path.name + ".tmp")
    temp.write_bytes(data)
    os.replace(
        src = temp,
        dst = path,
    )


def is_live(directory):
    """True when the folder is (inside) a real Steam userdata Rise save folder."""
    parts = Path(directory).resolve().parts
    return "userdata" in parts and RISE_APP_ID in parts and "remote" in parts


def check_writable(directory, force_live):
    """The editor only writes into the live Steam folder with --force-live, and never while Steam or the game runs."""
    if not is_live(directory = directory):
        return
    if not force_live:
        raise SafetyError("this is the live Steam save folder: copy it first, or pass --force-live")
    blockers = steam.running_blockers()
    if blockers:
        raise SafetyError(f"close Steam and the game first (still running: {', '.join(blockers)})")


def refuse_if_running():
    blockers = steam.running_blockers()
    if blockers:
        raise SafetyError(
            "Close Steam completely (right-click its tray icon > Exit) and the game first. "
            f"Still running: {', '.join(blockers)}. Use --skip-process-check to override.",
        )


def confirm_cloud_off(assume_yes):
    print(CLOUD_REMINDER)
    if assume_yes:
        return
    if input("Type yes once Steam Cloud is off: ").strip().lower() != "yes":
        raise SafetyError("stopped: Steam Cloud not confirmed off")
