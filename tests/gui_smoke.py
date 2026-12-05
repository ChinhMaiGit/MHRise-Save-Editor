"""Offscreen GUI check (nothing appears on screen): drives the real MainWindow on a synthetic save folder,
stages a hunter value + an item + a charm, saves, checks the file and writes screenshots.
Run:  QT_QPA_PLATFORM=offscreen <python with PySide6+pycryptodome> tests/gui_smoke.py <outdir>
(PYTHONPATH must contain src/ and the repo root.)"""

import os
import sys
import tempfile
import time

from pathlib import Path

from PySide6.QtCore import (
    QSettings,
    QThreadPool,
)
from PySide6.QtWidgets import QApplication

out = Path(sys.argv[1])
out.mkdir(parents = True, exist_ok = True)
QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, tempfile.mkdtemp())  # never touch the real settings
work = Path(tempfile.mkdtemp())
os.environ["MHRISE_BACKUP_DIR"] = str(work / "backups")
os.environ.setdefault("MHRISE_CACHE_DIR", str(work / "no-cache"))  # a real names cache only if the caller sets one

from mhrise_save_bridge import (
    gui,
    session,
    talismans,
)
from tests import editor_fixtures as fixtures

import faulthandler
faulthandler.dump_traceback_later(240, exit = True)  # a hang shows its stack instead of blocking
app = QApplication([])
from PySide6.QtWidgets import QMessageBox


def _no_modal(name):
    def show(*args, **kwargs):
        raise SystemExit(f"unexpected {name} dialog: {args[1:3]}")
    return staticmethod(show)


for _name in ("warning", "information", "question"):
    setattr(QMessageBox, _name, _no_modal(_name))  # a modal box would hang the offscreen run
gui.apply_theme(app, True)
folder = fixtures.make_folder(work / "copy")
window = gui.MainWindow(
    folder = str(folder),
    slot = 2,
    steam_id = str(fixtures.FAKE_STEAM_ID64),
)
window.resize(1000, 700)
window.show()


def settle():
    for _ in range(100):
        QThreadPool.globalInstance().waitForDone()
        app.processEvents()
        if not window.busy:
            return
        time.sleep(0.05)
    raise SystemExit("window stayed busy")


window.start()
settle()
settle()
assert window.session is not None, "session did not open"
assert not window.session.read_only
window.live_box.setEnabled(False)

box = window.hunter_edits["zenny"]
box.setText("424242")
box.editingFinished.emit()
settle()
assert window.session.dirty

# a refused value shows its reason as a dialog in real use; here call the session path directly
try:
    window.session.set_hunter(name = "hr", text = "99999")
except session.SessionError as error:
    print("refused as expected:", error)

item = window.session.items()[0]
window.session.set_item_count(item_id = item[1], count = 321)
charm_dialog = gui.CharmDialog(window)
print("charm dialog valid:", charm_dialog.buttons.button(gui.QDialogButtonBox.Ok).isEnabled(), charm_dialog.problem.text())
assert charm_dialog.buttons.button(gui.QDialogButtonBox.Ok).isEnabled()
window.session.add_charm(charm = charm_dialog.result_charm())
window.refresh_all()
for index, name in enumerate(("hunter", "items", "decos", "equip", "charms")):
    window.tabs.setCurrentIndex(index)
    app.processEvents()
    window.grab().save(str(out / f"{index + 1}-{name}-staged.png"))

preview = gui.PreviewDialog(window, *window.session.preview(), "smoke")
preview.grab().save(str(out / "6-preview.png"))

result = {}
window.run_job(window.session.save, lambda value: result.setdefault("r", value), "saving")
settle()
assert "r" in result, "save did not finish"
print("backup:", result["r"].backup, "changed:", result["r"].changed)
check = session.EditSession.open(directory = folder, slot = 2, steam_id64 = fixtures.FAKE_STEAM_ID64)
assert check.hunter_value(name = "zenny") == 424242
assert {row[1]: row[3] for row in check.items()}[item[1]] == 321
assert any(c["levels"] == charm_dialog.result_charm()["levels"] for _, c, _ in check.charms())
window.tabs.setCurrentIndex(0)
window.grab().save(str(out / "7-after-save.png"))

# live read-only banner
live = work / "userdata" / "1" / "1446780" / "remote" / "win64_save"
import shutil
shutil.copytree(folder, live)
window.session = session.EditSession.open(directory = live, slot = 2, steam_id64 = fixtures.FAKE_STEAM_ID64)
window.refresh_all()
window.grab().save(str(out / "8-live-readonly.png"))
assert not window.save_button.isEnabled()
assert window.hunter_edits["zenny"].isReadOnly()

# undo
window.session = session.EditSession.open(directory = folder, slot = 2, steam_id64 = fixtures.FAKE_STEAM_ID64)
window.session.set_hunter(name = "zenny", text = "7")
window.session.save()
window.refresh_all()
assert window.undo_button.isEnabled()
window.session.undo_last_save()
assert window.session.hunter_value(name = "zenny") == 424242

# his real sequence: "My Steam save" (two accounts, pick one) -> "Make a copy..." -> copy opens with the SteamID filled in
from PySide6.QtWidgets import QFileDialog, QInputDialog
from mhrise_save_bridge import steam

root = work / "fakesteam"
for account in ("123456789", "987654321"):  # 123456789 = the account the fixture saves were made for
    shutil.copytree(folder, root / "userdata" / account / "1446780" / "remote" / "win64_save")
steam.steam_roots = lambda: [root]
session.steam.steam_roots = steam.steam_roots
window.session = None
window.steam_id_edit.setText("")
QInputDialog.getItem = staticmethod(lambda *args, **kwargs: ("Steam account 123456789", True))
window.use_steam_folder()
settle()
settle()
assert window.session is not None and window.session.read_only, "live account did not open read-only"
dest = work / "copy-of-live"
QFileDialog.getExistingDirectory = staticmethod(lambda *args, **kwargs: str(dest))
window.make_copy()
settle()
settle()
assert window.session is not None and not window.session.read_only, "the copy did not open as editable"
assert str(window.session.directory) == str(dest), window.session.directory
assert window.steam_id_edit.text() == str(fixtures.FAKE_STEAM_ID64), window.steam_id_edit.text()
window.grab().save(str(out / "9-copy-from-live.png"))

# busy: top bar and live checkbox are disabled while a job runs; closing is refused
window.run_job(lambda: time.sleep(0.5), lambda value: None, "busy test")
assert not window.folder_edit.isEnabled() and not window.live_box.isEnabled()
shown = []
QMessageBox.information = staticmethod(lambda *args, **kwargs: shown.append(args[2]))
assert not window.close(), "window closed while busy"
assert shown, "no 'still running' notice"
settle()
assert window.folder_edit.isEnabled()
# augmentation dialog: synthetic rules, a legal armor combo gets staged, an over-capacity one disables OK
from tests import augment_tables
from mhrise_save_bridge.gamedata import augment as augment_rules
from mhrise_save_bridge.gamedata import cache as cache_module
from mhrise_save_bridge import augment as augment_ops
from PySide6.QtWidgets import QDialogButtonBox
cache_module.use(cache_module.GameNames(augment_data = augment_rules.extract(augment_tables.tables())))
rules = cache_module.current().augment
state = window.session.augment_state(index = 1)
dialog = gui.AugmentDialog(window, state = state, rules = rules)
first = dialog.row_boxes[0][0]
first.setCurrentIndex(first.findData(76))
assert dialog.buttons.button(QDialogButtonBox.Ok).isEnabled(), dialog.problem.text()
second = dialog.row_boxes[1][0]
second.setCurrentIndex(second.findData(69))
assert not dialog.buttons.button(QDialogButtonBox.Ok).isEnabled(), "over capacity must disable OK"
second.setCurrentIndex(0)
window.session.set_augment(index = 1, rows = dialog.rows())
assert window.session.augment_state(index = 1)["rows"][0][0] == 76
assert "augment rows" in window.session.augment_summary(index = 1)
# delete-skill flow: the piece (capacity 10) is full of row 76; an extra skill row is over capacity until the lowering row names an own skill
state = window.session.augment_state(index = 1)
dialog = gui.AugmentDialog(window, state = state, rules = rules)
ok = dialog.buttons.button(QDialogButtonBox.Ok)
box1, box2 = dialog.row_boxes[1], dialog.row_boxes[2]
box1[0].setCurrentIndex(box1[0].findData(145))
box1[2].setCurrentIndex(box1[2].findData(6))
assert not ok.isEnabled() and "NEGATIVE" in dialog.problem.text(), dialog.problem.text()
lower = box2[0].findData(149)
assert lower > 0 and "LOWER" in box2[0].itemText(lower) and "-10" in box2[0].itemText(lower)
box2[0].setCurrentIndex(lower)
assert [box2[2].itemData(i) for i in range(box2[2].count())] == [0, 5], "the lowering row offers the piece's own skills only"
box2[2].setCurrentIndex(box2[2].findData(5))
assert ok.isEnabled(), dialog.problem.text()
window.session.set_augment(index = 1, rows = dialog.rows())
assert (149, 0, 5) in window.session.augment_state(index = 1)["rows"]
# plain removal of an augmented skill: entry back to (empty)
state = window.session.augment_state(index = 1)
dialog = gui.AugmentDialog(window, state = state, rules = rules)
for k, (row_id, _, _) in enumerate(state["rows"]):
    if row_id == 145:
        dialog.row_boxes[k][0].setCurrentIndex(0)
assert dialog.buttons.button(QDialogButtonBox.Ok).isEnabled(), dialog.problem.text()
assert all(row[0] != 145 for row in dialog.rows())
cache_module.use(None)
print("GUI smoke OK")
