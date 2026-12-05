#!/usr/bin/env bash
# Launcher for the editor window on NixOS: runs the Nix package straight from this repo, so edits here are live.
# Backups go to ~/Backups/Save (not a loose folder in ~); the names/rules cache is read from the default cache dir.
export MHRISE_BACKUP_DIR="${MHRISE_BACKUP_DIR:-$HOME/Backups/Save}"
exec nix run "path:$(dirname "$(readlink -f "$0")")#mhrise-save-bridge-gui" -- "$@"
