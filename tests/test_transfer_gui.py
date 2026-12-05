"""Offscreen check of the Transfer window: read both saves, preview, write into a test folder (never into Steam)."""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mhrise_save_bridge import operations  # noqa: E402
from mhrise_save_bridge.transfer_gui import TransferDialog  # noqa: E402
from tests.switch_fixtures import FAKE_STEAM_ID64, make_pc_dir, make_switch_dir  # noqa: E402


def wait_idle(app, dialog, limit = 200):
    for _ in range(limit):
        app.processEvents()
        if not dialog.jobs:
            return
        dialog.pool.waitForDone(100)
    raise AssertionError("worker did not finish")


def test_transfer_window_preview_and_test_folder(tmp_path):
    app = QApplication.instance() or QApplication([])
    switch_dir = tmp_path / "switch"
    pc_dir = tmp_path / "userdata" / "123456789" / "1446780" / "remote" / "win64_save"
    make_switch_dir(directory = switch_dir)
    make_pc_dir(directory = pc_dir)
    dialog = TransferDialog(steam_dir = pc_dir)
    wait_idle(app, dialog)
    assert dialog.steam_id_edit.text() == str(FAKE_STEAM_ID64)
    assert dialog.pc_combo.count() == 3
    dialog.switch_edit.setText(str(switch_dir))
    dialog.read_switch()
    wait_idle(app, dialog)
    assert dialog.switch_combo.count() >= 1
    assert "(empty)" not in dialog.switch_combo.itemText(0)
    assert not dialog.install_button.isEnabled()
    dialog.preview()
    wait_idle(app, dialog)
    assert dialog.plan is not None and "data002Slot.bin" in dialog.plan.files
    out = tmp_path / "out"
    before = sorted(path.name for path in pc_dir.iterdir())
    dialog.output_edit.setText(str(out))
    dialog.install()
    wait_idle(app, dialog)
    assert any(path.name.endswith("Slot.bin") for path in out.iterdir())
    assert sorted(path.name for path in pc_dir.iterdir()) == before
    assert "Steam folder was not touched" in dialog.report.toPlainText()


def test_window_reopens_after_a_transfer_into_its_folder_and_refuses_with_staged_edits(tmp_path, monkeypatch):
    """The editor window must re-read a folder a transfer wrote into, and must not open Transfer over staged edits."""
    from types import SimpleNamespace

    from PySide6.QtWidgets import QMessageBox

    from mhrise_save_bridge import gui, transfer_gui

    app = QApplication.instance() or QApplication([])
    shown = []
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *args, **kwargs: shown.append(args[1])))
    folder = tmp_path / "save"
    folder.mkdir()
    window = gui.MainWindow()
    reloaded = []
    monkeypatch.setattr(window, "load_slots", lambda preferred = None: reloaded.append(preferred))
    opened = []

    def fake_exec(dialog):
        opened.append(dialog)
        dialog.installed.append(folder)
        return 0

    monkeypatch.setattr(transfer_gui.TransferDialog, "exec", fake_exec)
    monkeypatch.setattr(transfer_gui.TransferDialog, "__init__", lambda self, parent = None, steam_dir = None: (
        setattr(self, "installed", []) or None
    ))
    window.session = SimpleNamespace(dirty = True, directory = folder, slot = 2)
    window.open_transfer()
    assert shown == ["Unsaved edits"] and not opened and not reloaded
    window.session = SimpleNamespace(dirty = False, directory = folder, slot = 2)
    window.open_transfer()
    assert opened and reloaded == [2]
    window.session = SimpleNamespace(dirty = False, directory = tmp_path / "elsewhere", slot = 2)
    window.open_transfer()
    assert reloaded == [2]  # a transfer into another folder leaves the open save alone
    app.processEvents()
