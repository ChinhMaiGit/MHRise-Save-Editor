"""Load / re-encode / pack one save file."""

from dataclasses import dataclass
from pathlib import Path

from mhrise_save_bridge import (
    container,
    stream,
)


@dataclass
class SaveFile:
    path: Path
    steam_id64: int
    opened: container.Opened
    entries: list

    @classmethod
    def load(cls, path, steam_id64):
        path = Path(path)
        opened = container.open_save(
            data = path.read_bytes(),
            steam_id64 = steam_id64,
        )
        if opened.flags & container.FLAG_DEFLATE:
            raise container.ContainerError("Switch saves are not supported by the editor yet")
        if not opened.hashes_ok:
            raise container.ContainerError(f"{path.name}: a block checksum (SHA3) does not match")
        entries = stream.parse(
            data = opened.payload,
            origin = opened.origin,
        )
        return cls(
            path = path,
            steam_id64 = steam_id64,
            opened = opened,
            entries = entries,
        )

    def encode(self):
        return stream.encode(
            entries = self.entries,
            origin = self.opened.origin,
        )

    def pack(self):
        return container.pack_pc(
            payload = self.encode(),
            steam_id64 = self.steam_id64,
            curve_index = self.opened.curve_index,
        )
