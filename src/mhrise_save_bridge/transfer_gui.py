"""The Transfer window: bring a Switch character into a PC slot, step by step, with a preview and a backup.

The window only collects choices and shows results; the work is done by `operations` (the same code the
`convert` / `transfer --switch-dir` commands use), in a background thread.
"""

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)
from PySide6.QtCore import QThreadPool

from mhrise_save_bridge import operations, safety, session, steam
from mhrise_save_bridge.gui import Job

KNOWN_ERRORS = (
    operations.OperationError,
    safety.SafetyError,
    steam.SteamError,
    OSError,
    ValueError,
)


class TransferDialog(QDialog):
    """Pick the Switch folder and character, the Steam save folder and slot, preview, then install."""

    def __init__(self, parent = None, steam_dir = None):
        super().__init__(parent)
        self.setWindowTitle("Switch -> PC transfer")
        self.resize(820, 640)
        self.pool = QThreadPool.globalInstance()
        self.jobs = {}
        self.next_job = 0
        self.plan = None
        self.plan_key = None
        self.installed = []  # folders this window wrote into

        grid = QGridLayout()
        self.switch_edit = QLineEdit()
        self.switch_edit.setPlaceholderText("Folder with the Switch save files (contains data00-1.bin)")
        switch_browse = QPushButton("Browse...")
        switch_browse.clicked.connect(self.browse_switch)
        read_switch = QPushButton("Read")
        read_switch.clicked.connect(self.read_switch)
        self.switch_combo = QComboBox()
        grid.addWidget(QLabel("1. Switch save folder"), 0, 0)
        grid.addWidget(self.switch_edit, 0, 1)
        grid.addWidget(switch_browse, 0, 2)
        grid.addWidget(read_switch, 0, 3)
        grid.addWidget(QLabel("   Switch character"), 1, 0)
        grid.addWidget(self.switch_combo, 1, 1, 1, 3)

        self.pc_edit = QLineEdit()
        self.pc_edit.setPlaceholderText("Your Steam save folder (...\\userdata\\<id>\\1446780\\remote\\win64_save)")
        pc_browse = QPushButton("Browse...")
        pc_browse.clicked.connect(self.browse_pc)
        read_pc = QPushButton("Read")
        read_pc.clicked.connect(self.read_pc)
        self.steam_id_edit = QLineEdit()
        self.steam_id_edit.setPlaceholderText("SteamID (filled in from the folder)")
        self.pc_combo = QComboBox()
        self.replace_box = QCheckBox("Replace this slot even though it is used (the old character is lost; the backup keeps it)")
        grid.addWidget(QLabel("2. Steam save folder"), 2, 0)
        grid.addWidget(self.pc_edit, 2, 1)
        grid.addWidget(pc_browse, 2, 2)
        grid.addWidget(read_pc, 2, 3)
        grid.addWidget(QLabel("   SteamID"), 3, 0)
        grid.addWidget(self.steam_id_edit, 3, 1, 1, 3)
        grid.addWidget(QLabel("   PC slot to fill"), 4, 0)
        grid.addWidget(self.pc_combo, 4, 1, 1, 3)
        grid.addWidget(self.replace_box, 5, 1, 1, 3)

        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("Optional: write the new files into this folder instead of Steam (a safe test)")
        output_browse = QPushButton("Browse...")
        output_browse.clicked.connect(self.browse_output)
        grid.addWidget(QLabel("   Test folder"), 6, 0)
        grid.addWidget(self.output_edit, 6, 1, 1, 2)
        grid.addWidget(output_browse, 6, 3)

        self.preview_button = QPushButton("3. Preview (nothing is written)")
        self.preview_button.clicked.connect(self.preview)
        self.report = QTextEdit()
        self.report.setReadOnly(True)
        self.report.setStyleSheet("font-family: monospace")
        self.confirm_box = QCheckBox("Steam and the game are closed, and Steam Cloud is OFF for Monster Hunter Rise")
        self.install_button = QPushButton("4. Back up and install")
        self.install_button.clicked.connect(self.install)
        self.status = QLabel("")
        close = QPushButton("Close")
        close.clicked.connect(self.accept)

        bottom = QHBoxLayout()
        bottom.addWidget(self.status, 1)
        bottom.addWidget(self.install_button)
        bottom.addWidget(close)
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Brings one Nintendo Switch character into a character slot of your Steam save. "
                "Your Steam save folder is backed up first, nothing is written before you press Install.",
            ),
        )
        layout.addLayout(grid)
        layout.addWidget(self.preview_button)
        layout.addWidget(self.report, 1)
        layout.addWidget(self.confirm_box)
        layout.addLayout(bottom)
        self.install_button.setEnabled(False)
        self.confirm_box.toggled.connect(self.refresh_install)
        for widget in (self.switch_edit, self.pc_edit, self.steam_id_edit):
            widget.textChanged.connect(self.invalidate)
        for combo in (self.switch_combo, self.pc_combo):
            combo.currentIndexChanged.connect(self.invalidate)
        self.replace_box.toggled.connect(self.invalidate)
        self.output_edit.textChanged.connect(self.refresh_install)

        if steam_dir is None:
            try:
                steam_dir = steam.find_save_dir()
            except steam.SteamError as error:
                self.report.setPlainText(f"Steam save folder not found automatically ({error}). Pick it with Browse.")
        if steam_dir is not None:
            self.pc_edit.setText(str(steam_dir))
            self.read_pc()

    # ---- helpers ----

    def run_job(self, function, on_done, text):
        self.next_job += 1
        job = Job(self.next_job, function)
        self.jobs[job.job_id] = (job, on_done)
        job.signals.done.connect(self.job_done)
        job.signals.failed.connect(self.job_failed)
        self.set_busy(True, text)
        self.pool.start(job)

    def job_done(self, job_id, result):
        _, on_done = self.jobs.pop(job_id)
        self.set_busy(False, "")
        on_done(result)

    def job_failed(self, job_id, message):
        self.jobs.pop(job_id, None)
        self.set_busy(False, "")
        self.status.setText("")
        QMessageBox.warning(self, "Stopped", message)

    def set_busy(self, busy, text):
        self.status.setText(text)
        self.preview_button.setEnabled(not busy)
        self.install_button.setEnabled(not busy and self.can_install())

    def guarded(self, function):
        """Run function on the worker thread; the project's known errors reach the user as a message."""

        def run():
            try:
                return function()
            except KNOWN_ERRORS as error:
                raise session.SessionError(str(error)) from error

        return run

    def can_install(self):
        return self.plan is not None and (self.confirm_box.isChecked() or bool(self.output_edit.text().strip()))

    def refresh_install(self, *_):
        self.install_button.setEnabled(self.can_install())

    def invalidate(self, *_):
        self.plan = None
        self.refresh_install()

    def current_key(self):
        return (
            self.switch_edit.text().strip(),
            self.switch_combo.currentData(),
            self.pc_edit.text().strip(),
            self.steam_id_edit.text().strip(),
            self.pc_combo.currentData(),
            self.replace_box.isChecked(),
        )

    def steam_id64(self):
        text = self.steam_id_edit.text().strip()
        if text:
            return steam.parse_steam_id(text = text)
        found = steam.steam_id64_from_dir(save_dir = Path(self.pc_edit.text().strip()))
        if found is None:
            raise steam.SteamError("could not tell your SteamID from the folder: type it in the SteamID box")
        return found

    # ---- browsing ----

    def browse_switch(self):
        path = QFileDialog.getExistingDirectory(self, "Folder with your Switch save files")
        if path:
            self.switch_edit.setText(path)
            self.read_switch()

    def browse_pc(self):
        path = QFileDialog.getExistingDirectory(self, "Your Steam save folder (win64_save)")
        if path:
            self.pc_edit.setText(path)
            self.read_pc()

    def browse_output(self):
        path = QFileDialog.getExistingDirectory(self, "Folder to write the new files into")
        if path:
            self.output_edit.setText(path)

    # ---- reading the two saves ----

    def read_switch(self):
        folder = Path(self.switch_edit.text().strip())

        def work():
            kind, found = operations.list_slots(
                directory = folder,
                steam_id64 = None,
            )
            if kind != "switch":
                raise operations.OperationError("that folder holds a PC save, not a Switch save")
            return found

        def done(found):
            self.switch_combo.clear()
            for number, info, has_file in found:
                if info.used and has_file:
                    self.switch_combo.addItem(f"Slot {number}: {info.name}  (HR {info.hunter_rank}, MR {info.master_rank})", number)
            if self.switch_combo.count() == 0:
                self.report.setPlainText("No character found in that Switch save.")
            else:
                self.report.setPlainText("Switch save read. Pick the character, then the Steam save.")

        self.run_job(self.guarded(work), done, "reading the Switch save...")

    def read_pc(self):
        folder = Path(self.pc_edit.text().strip())
        if not self.steam_id_edit.text().strip():
            found = steam.steam_id64_from_dir(save_dir = folder)
            if found is not None:
                self.steam_id_edit.setText(str(found))
        try:
            steam_id64 = self.steam_id64()
        except KNOWN_ERRORS as error:
            self.report.setPlainText(str(error))
            return

        def work():
            _, found = operations.list_slots(
                directory = folder,
                steam_id64 = steam_id64,
            )
            return found

        def done(found):
            self.pc_combo.clear()
            free_first = sorted(found, key = lambda row: (row[1].used or row[2], row[0]))
            for number, info, has_file in free_first:
                if info.used:
                    label = f"Slot {number}: {info.name}  (HR {info.hunter_rank}, MR {info.master_rank})  - USED"
                else:
                    label = f"Slot {number}: has a slot file" if has_file else f"Slot {number}: empty"
                self.pc_combo.addItem(label, number)
            self.report.setPlainText("Steam save read. Pick the slot to fill (free slots first), then Preview.")

        self.run_job(self.guarded(work), done, "reading the Steam save...")

    # ---- preview and install ----

    def preview(self):
        switch_dir = Path(self.switch_edit.text().strip())
        pc_dir = Path(self.pc_edit.text().strip())
        switch_slot = self.switch_combo.currentData()
        target_slot = self.pc_combo.currentData()
        if switch_slot is None or target_slot is None:
            QMessageBox.information(self, "Missing choice", "Read the Switch save and the Steam save first, then pick a character and a slot.")
            return
        try:
            steam_id64 = self.steam_id64()
        except KNOWN_ERRORS as error:
            QMessageBox.warning(self, "SteamID", str(error))
            return
        force = self.replace_box.isChecked()
        key = self.current_key()

        def work():
            return operations.plan_convert(
                switch_dir = switch_dir,
                pc_dir = pc_dir,
                steam_id64 = steam_id64,
                target_slot = target_slot,
                switch_slot = switch_slot,
                force = force,
            )

        def done(plan):
            self.plan = plan
            self.plan_key = key
            lines = list(plan.notes) + [""]
            lines += [f"  {name}: {len(data):,} bytes" for name, data in plan.files.items()]
            lines += ["", "Nothing has been written yet. Tick the box below and press Install, or fill in a test folder to write there instead."]
            self.report.setPlainText("\n".join(lines))
            self.refresh_install()

        self.run_job(self.guarded(work), done, "building the new character (this takes a while)...")

    def install(self):
        if self.plan is None or self.plan_key != self.current_key():
            QMessageBox.information(self, "Preview again", "The choices changed since the preview: press Preview again.")
            self.plan = None
            self.refresh_install()
            return
        plan = self.plan
        pc_dir = Path(self.pc_edit.text().strip())
        test_folder = self.output_edit.text().strip()
        if test_folder:
            def work():
                target = Path(test_folder)
                target.mkdir(parents = True, exist_ok = True)
                for name, data in plan.files.items():
                    safety.write_atomic(path = target / name, data = data)
                return f"Written to {target}. Your Steam folder was not touched."
        else:
            if QMessageBox.question(
                self,
                "Install",
                f"Back up {pc_dir} and write the new character into it?",
            ) != QMessageBox.Yes:
                return

            def work():
                backup = operations.install_plan(
                    plan = plan,
                    save_dir = pc_dir,
                )
                return (
                    f"Done. Backup of the old save folder: {backup}\n"
                    "Start the game and check the slot before turning Steam Cloud back on."
                )

        written_to = Path(test_folder) if test_folder else pc_dir

        def done(message):
            self.installed.append(written_to)
            self.report.setPlainText(message)
            self.plan = None
            self.refresh_install()

        self.run_job(self.guarded(work), done, "installing...")
