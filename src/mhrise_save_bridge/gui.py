"""Qt window for the editor: all save logic lives in session.py (same code as the CLI), this file only shows it.

Same toolkit and look as the Save Manager (PySide6, Fusion + own dark palette, dark by default). Qt calls are
positional by nature. Slow work (reading, packing, verifying a save) runs on a worker thread.
"""

import argparse
import sys

from pathlib import Path

from PySide6.QtCore import (
    QObject,
    QSize,
    QRunnable,
    QSettings,
    QThreadPool,
    QTimer,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QIcon,
    QImage,
    QPalette,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from mhrise_save_bridge.gamedata import cache
from mhrise_save_bridge import (
    augment,
    boxes,
    session,
    steam,
    talismans,
)
from mhrise_save_bridge.targets import TARGETS

THEMES = {
    "light": {
        "warn": "#92400e",
        "ok": "#15803d",
        "off": "#4b5563",
        "live": "#fecaca",
        "live-edit": "#fed7aa",
        "copy": "#bbf7d0",
        "banner_text": "#111111",
    },
    "dark": {
        "warn": "#fbbf24",
        "ok": "#4ade80",
        "off": "#9ca3af",
        "live": "#7f1d1d",
        "live-edit": "#9a3412",
        "copy": "#14532d",
        "banner_text": "#f5f5f5",
    },
}
DARK_PALETTE = {
    QPalette.Window: "#2b2d31",
    QPalette.WindowText: "#e6e6e6",
    QPalette.Base: "#1e1f22",
    QPalette.AlternateBase: "#2b2d31",
    QPalette.Text: "#e6e6e6",
    QPalette.Button: "#3a3d42",
    QPalette.ButtonText: "#e6e6e6",
    QPalette.ToolTipBase: "#3a3d42",
    QPalette.ToolTipText: "#e6e6e6",
    QPalette.Highlight: "#3b82f6",
    QPalette.HighlightedText: "#ffffff",
    QPalette.Link: "#60a5fa",
}
SETTINGS_ORG = "mhrise-save-bridge"
DEFAULT_DARK = True
colors = dict(THEMES["dark"])
WINDOW_SIZE = (1000, 700)
HUNTER_LABELS = {
    "name": "Hunter name",
    "zenny": "Zenny",
    "village-points": "Village points",
    "hr": "Hunter Rank",
    "hr-points": "HR points",
    "mr": "Master Rank",
    "mr-points": "MR points",
    "playtime": "Play time (seconds)",
    "ar": "Anomaly Research level",
    "charaedit-used": "Character Edit Vouchers used (account-wide)",
}
PREVIEW_RAW_LIMIT = 60


# Disabled and placeholder text must stay readable (the read-only live view disables most buttons):
# about 7:1 against the widget backgrounds in both themes.
DISABLED_TEXT = {"dark": "#c4c8d0", "light": "#3f4650"}
PLACEHOLDER_TEXT = {"dark": "#aeb3bd", "light": "#4b5563"}


def apply_theme(app, dark):
    app.setStyle("Fusion")
    if dark:
        palette = QPalette()
        for role, value in DARK_PALETTE.items():
            palette.setColor(role, QColor(value))
    else:
        palette = app.style().standardPalette()
    mode = "dark" if dark else "light"
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(QPalette.Disabled, role, QColor(DISABLED_TEXT[mode]))
    palette.setColor(QPalette.PlaceholderText, QColor(PLACEHOLDER_TEXT[mode]))
    app.setPalette(palette)
    colors.clear()
    colors.update(THEMES[mode])


def load_dark_setting():
    return QSettings(SETTINGS_ORG, "gui").value("dark_mode", DEFAULT_DARK, type = bool)


def save_dark_setting(dark):
    QSettings(SETTINGS_ORG, "gui").setValue("dark_mode", dark)


class Signals(QObject):
    done = Signal(int, object)
    failed = Signal(int, str)


class Job(QRunnable):
    """Runs slow save work off the GUI thread; errors come back as text, never a crash."""

    def __init__(self, job_id, function):
        super().__init__()
        self.job_id = job_id
        self.function = function
        self.signals = Signals()

    def run(self):
        try:
            self.signals.done.emit(self.job_id, self.function())
        except session.SessionError as error:
            self.signals.failed.emit(self.job_id, str(error))
        except Exception as error:  # noqa: BLE001 - last line of defence for a background thread
            self.signals.failed.emit(self.job_id, f"{type(error).__name__}: {error}")


def make_table(headers):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.verticalHeader().setVisible(False)
    table.setIconSize(QSize(28, 28))
    table.horizontalHeader().setStretchLastSection(True)
    return table


# Fallback tints for the item "icon colour" index, used only when the cache lacks the game's own colour table.
ICON_TINTS = {
    0: (255, 255, 255), 1: (230, 230, 230), 2: (255, 150, 150), 3: (255, 190, 120), 4: (140, 220, 140),
    5: (150, 200, 255), 6: (255, 235, 130), 7: (200, 170, 255), 8: (130, 190, 255), 9: (190, 150, 110),
    10: (255, 130, 110), 11: (190, 190, 200), 12: (150, 230, 220), 13: (255, 160, 220),
}
_icon_cache = {}


def tinted_icon(path, rgb):
    """QIcon of a grey glyph PNG multiplied with an RGB tint (cached); rgb None = the glyph as it is."""
    key = (str(path), rgb)
    if key not in _icon_cache:
        image = QImage(str(path)).convertToFormat(QImage.Format_ARGB32)
        if rgb is not None:
            red, green, blue = rgb
            for y in range(image.height()):
                for x in range(image.width()):
                    pixel = image.pixelColor(x, y)
                    if pixel.alpha():
                        image.setPixelColor(x, y, QColor(pixel.red() * red // 255, pixel.green() * green // 255, pixel.blue() * blue // 255, pixel.alpha()))
        _icon_cache[key] = QIcon(QPixmap.fromImage(image))
    return _icon_cache[key]


def item_icon(path, color):
    """QIcon of an item glyph: the game's own colour when the cache has the table, else the approximate palette."""
    rgb = cache.current().item_tint(color)
    return tinted_icon(path, rgb if rgb is not None else ICON_TINTS.get(color, (255, 255, 255)))


def icon_of(found):
    """QIcon for a (path or None, rgb or None) pair from the session; None when the cache has no glyph."""
    path, rgb = found
    return tinted_icon(path, rgb) if path else None


def fill_table(table, rows, icons = None, icon_column = 1):
    """icons: optional list (one QIcon or None per row) shown in icon_column."""
    table.setSortingEnabled(False)
    table.setRowCount(len(rows))
    for row, values in enumerate(rows):
        for column, value in enumerate(values):
            item = QTableWidgetItem()
            if isinstance(value, int):
                item.setData(Qt.DisplayRole, value)
            else:
                item.setText(str(value))
            if icons is not None and column == icon_column and icons[row] is not None:
                item.setIcon(icons[row])
            table.setItem(row, column, item)
    table.resizeColumnsToContents()
    table.horizontalHeader().setStretchLastSection(True)
    table.setSortingEnabled(True)


def selected_value(table, column):
    rows = table.selectionModel().selectedRows()
    if not rows:
        return None
    return table.item(rows[0].row(), column).data(Qt.DisplayRole)


class AugmentDialog(QDialog):
    """Edit the augmentation rows (and Rampage skill/decoration of a weapon) of one equipment entry: only rows the rules offer."""

    def __init__(self, parent, state, rules):
        super().__init__(parent)
        self.state = state
        self.rules = rules
        self.armor = state["armor"]
        self.setWindowTitle("Edit augmentation")
        info = rules.armor_info(state["id_val"]) if self.armor else rules.weapon_info(state["id_val"])
        self.table_no = info[0]
        self.capacity = info[1]
        options = rules.armor_options(state["id_val"]) if self.armor else rules.weapon_options(state["id_val"])
        self.open_ids = state["open_ids"] if state["enabled"] else None
        self.options = {option["id"]: option for option in options}
        names = cache.current()
        self.names = names
        layout = QVBoxLayout(self)
        if self.armor:
            head = (
                f"Armor augmentation: capacity {self.capacity}; the entries must cost at most that (real pieces are filled exactly). "
                "To remove one of the piece's own skills, pick the 'Skill LOWER' entry (it frees capacity) and name the skill; "
                "to remove an augmented skill, set its entry to (empty)."
            )
        else:
            head = "Weapon augmentation: only rows already unlocked on this weapon are offered (unlocking stays a smithy job)."
        note = QLabel(head)
        note.setWordWrap(True)
        layout.addWidget(note)
        self.row_boxes = []
        form = QFormLayout()
        for k in range(7):
            row_box = QComboBox()
            row_box.addItem("(empty)", None)
            for option in options:
                if not option["editable"]:
                    continue
                if self.open_ids is not None and not self.armor and option["id"] not in self.open_ids:
                    continue
                label = rules.category_name(option["category"], self.armor)
                if self.armor and option["category"] == 14:
                    label += f" ({augment.element_name(option['id'])})"
                if option["cost"] < 0:
                    label += " LOWER" if option["category"] == 20 else " (frees capacity)"
                row_box.addItem(f"{label} lv{option['level']}  cost {option['cost']}  values {option['values']}", option["id"])
            value_box = QComboBox()
            skill_box = QComboBox()
            skill_box.setEnabled(False)
            line = QHBoxLayout()
            line.addWidget(row_box, 3)
            line.addWidget(QLabel("value"))
            line.addWidget(value_box, 1)
            if self.armor:
                line.addWidget(QLabel("skill"))
                line.addWidget(skill_box, 2)
            form.addRow(f"Entry {k + 1}", line)
            self.row_boxes.append((row_box, value_box, skill_box))
            row_box.currentIndexChanged.connect(lambda _=None, kk = k: self.row_changed(kk))
            value_box.currentIndexChanged.connect(lambda _=None: self.validate())
            skill_box.currentIndexChanged.connect(lambda _=None: self.validate())
        layout.addLayout(form)
        self.rampage_skill = QComboBox()
        self.rampage_deco = QComboBox()
        if not self.armor:
            self.rampage_skill.addItem("(unchanged)", None)
            for skill_id in rules.rampage_skill_choices(state["id_val"]):
                self.rampage_skill.addItem(f"Rampage skill {skill_id}", skill_id)
            self.rampage_deco.addItem("(unchanged)", None)
            self.rampage_deco.addItem("none", 0)
            for deco_id, slot in sorted(rules.rampage_decos(state["id_val"]).items()):
                icon = icon_of(names.deco_icon(deco_id))
                text = f"{names.decoration(deco_id) or deco_id} (slot {slot})"
                if icon is not None:
                    self.rampage_deco.addItem(icon, text, deco_id)
                else:
                    self.rampage_deco.addItem(text, deco_id)
            rform = QFormLayout()
            rform.addRow("Rampage skill (slot 1)", self.rampage_skill)
            rform.addRow("Rampage decoration", self.rampage_deco)
            layout.addLayout(rform)
        self.problem = QLabel("")
        self.problem.setWordWrap(True)
        layout.addWidget(self.problem)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        for k in range(7):
            if k < len(state["rows"]):
                row_id, value_index, skill_id = state["rows"][k]
                row_box, value_box, skill_box = self.row_boxes[k]
                index = row_box.findData(row_id)
                if index < 0:
                    row_box.addItem(f"row {row_id} (not offered here)", row_id)
                    index = row_box.count() - 1
                row_box.setCurrentIndex(index)
                self.fill_values(k)
                value_box.setCurrentIndex(max(0, value_box.findData(value_index)))
                skill_box.setCurrentIndex(max(0, skill_box.findData(skill_id)))
        self.validate()

    def fill_values(self, k):
        row_box, value_box, skill_box = self.row_boxes[k]
        value_box.blockSignals(True)
        value_box.clear()
        row_id = row_box.currentData()
        option = self.options.get(row_id) if row_id else None
        if option:
            for index, (value, chance) in enumerate(zip(option["values"], option["lots"])):
                if chance:
                    value_box.addItem(f"{value} ({chance}%)", index)
        value_box.blockSignals(False)
        is_skill = bool(option) and self.armor and option["category"] == 20
        lowering = is_skill and option["cost"] < 0
        skill_box.blockSignals(True)
        skill_box.clear()
        skill_box.addItem("-", 0)
        if lowering:  # a skill-lowering row takes a level off one of the piece's own skills
            for skill_id in self.rules.armor_info(self.state["id_val"])[2]:
                skill_box.addItem(f"{self.names.skill(skill_id) or skill_id} (own skill, -1 level)", skill_id)
        elif is_skill:
            for skill_id, tier in sorted(self.rules.skills().items(), key = lambda pair: self.names.skill(pair[0]) or str(pair[0])):
                skill_box.addItem(f"{self.names.skill(skill_id) or skill_id} (tier {tier})", skill_id)
        skill_box.setEnabled(is_skill)
        skill_box.blockSignals(False)

    def row_changed(self, k):
        self.fill_values(k)
        self.validate()

    def rows(self):
        result = []
        for row_box, value_box, skill_box in self.row_boxes:
            row_id = row_box.currentData()
            if row_id:
                result.append((row_id, value_box.currentData() or 0, skill_box.currentData() or 0))
        return result

    def validate(self):
        rows = self.rows()
        if self.armor:
            verdict = self.rules.check_armor(armor_id = self.state["id_val"], rows = rows)
        else:
            verdict = self.rules.check_weapon(weapon_id = self.state["id_val"], rows = rows, open_ids = self.open_ids)
        total = sum((self.rules.row(self.table_no, row_id) or {"cost": 0})["cost"] for row_id, _, _ in rows)
        capacity = self.capacity if self.armor else (self.rules.weapon_capacity(self.state["id_val"], self.open_ids) if self.open_ids is not None else None)
        text = f"Cost {total}" + (f" of {capacity}" if capacity is not None else "")
        text += "  -  " + ("legal" if verdict.ok else "NOT LEGAL: " + "; ".join(verdict.errors))
        if verdict.warnings:
            text += "\n" + "\n".join(verdict.warnings)
        self.problem.setText(text)
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(verdict.ok)


class CharmDialog(QDialog):
    """Add or edit a charm: only legal skills / levels / slot layouts are offered (same rules as the CLI)."""

    def __init__(self, parent, charm = None):
        super().__init__(parent)
        self.setWindowTitle("Edit charm" if charm else "New charm")
        form = QFormLayout()
        self.rarity = QComboBox()
        rarities = list(talismans.creatable_codes())
        if charm and charm["rarity"] not in rarities:
            rarities.append(charm["rarity"])
        for code in rarities:
            icon = icon_of(cache.current().gear_icon(0x10100000 + code))
            if icon is not None:
                self.rarity.addItem(icon, talismans.rarity_label(code = code), code)
            else:
                self.rarity.addItem(talismans.rarity_label(code = code), code)
        self.skill1 = QComboBox()
        self.level1 = QComboBox()
        self.skill2 = QComboBox()
        self.level2 = QComboBox()
        self.slots = QComboBox()
        self.problem = QLabel("")
        self.problem.setWordWrap(True)
        form.addRow("Rarity", self.rarity)
        form.addRow("Skill 1", self.skill1)
        form.addRow("Level 1", self.level1)
        form.addRow("Skill 2", self.skill2)
        form.addRow("Level 2", self.level2)
        form.addRow("Slots", self.slots)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.problem)
        layout.addWidget(self.buttons)
        self.charm = charm
        if charm:
            self.rarity.setCurrentIndex(max(0, self.rarity.findData(charm["rarity"])))
        self.rebuild_skills(first = charm["skills"] if charm else None)
        self.rebuild_levels(first = charm["levels"] if charm else None)
        if charm:
            sizes = talismans.format_slots(sizes = talismans.slots_to_sizes(counts = charm["slot_counts"]))
            index = self.slots.findData(sizes)
            if index >= 0:
                self.slots.setCurrentIndex(index)
        self.rarity.currentIndexChanged.connect(lambda _=None: self.rebuild_skills(first = None))
        self.skill1.currentIndexChanged.connect(lambda _=None: self.rebuild_skills(first = None))
        self.skill2.currentIndexChanged.connect(lambda _=None: self.rebuild_levels(first = None))
        for box in (self.level1, self.level2):
            box.currentIndexChanged.connect(lambda _=None: self.rebuild_slots_and_validate())
        self.slots.currentIndexChanged.connect(lambda _=None: self.validate())
        self.validate()

    def rebuild_skills(self, first):
        """Skills offered for the chosen rarity; keep the old pick when it is still on offer."""
        code = self.rarity.currentData()
        keep = first or [self.skill1.currentData(), self.skill2.currentData() or 0]
        for box, position, old in ((self.skill1, 0, keep[0]), (self.skill2, 1, keep[1])):
            box.blockSignals(True)
            box.clear()
            if position == 1 and not self.second_required(code = code):
                box.addItem("(none)", 0)
            choices = talismans.skill_choices(code = code, position = position)
            if position == 1:
                choices = [pair for pair in choices if pair[0] != self.skill1.currentData()]
            for skill_id, grade in sorted(choices, key = lambda pair: talismans.skill_name(skill_id = pair[0])):
                box.addItem(f"{talismans.skill_name(skill_id = skill_id)} (grade {grade})", skill_id)
            index = box.findData(old)
            box.setCurrentIndex(index if index >= 0 else 0)
            box.blockSignals(False)
        self.rebuild_levels(first = None)

    @staticmethod
    def second_required(code):
        game = talismans.game_rules()
        return bool(game and game.knows(code = code) and game.second_required(code = code))

    def rebuild_levels(self, first):
        """Levels offered = the levels the rules allow for the chosen skill in that position; keep the old pick."""
        code = self.rarity.currentData()
        keep = first or [self.level1.currentData() or 1, self.level2.currentData() or 1]
        for box, skill_box, position, old in (
            (self.level1, self.skill1, 0, keep[0]),
            (self.level2, self.skill2, 1, keep[1]),
        ):
            box.blockSignals(True)
            box.clear()
            skill_id = skill_box.currentData()
            levels = talismans.level_choices(code = code, skill_id = skill_id, position = position) if skill_id else []
            for level in levels:
                box.addItem(f"Lv{level}", level)
            if levels:
                index = box.findData(old)
                box.setCurrentIndex(index if index >= 0 else 0)
            box.setEnabled(bool(levels))
            box.blockSignals(False)
        self.rebuild_slots()
        self.validate()

    def rebuild_slots_and_validate(self):
        self.rebuild_slots()
        self.validate()

    def charm_for(self, sizes):
        skills = [self.skill1.currentData(), self.skill2.currentData() or 0]
        levels = [self.level1.currentData() or 1, self.level2.currentData() or 0]
        return talismans.make(
            rarity = self.rarity.currentData(),
            skills = skills,
            levels = levels,
            sizes = sizes,
        )

    def rebuild_slots(self):
        """Slot layouts the rules allow for the chosen skills and levels."""
        wanted = self.slots.currentData()
        self.slots.blockSignals(True)
        self.slots.clear()
        skills = [self.skill1.currentData() or 0, self.skill2.currentData() or 0]
        levels = [self.level1.currentData() or 0, self.level2.currentData() or 0]
        if skills[0]:
            layouts = talismans.slot_choices(code = self.rarity.currentData(), skills = skills, levels = levels)
            for sizes in sorted(layouts, key = lambda value: (-len(value), [-size for size in value])):
                text = talismans.format_slots(sizes = sizes)
                self.slots.addItem(text, text)
        index = self.slots.findData(wanted)
        self.slots.setCurrentIndex(index if index >= 0 else 0)
        self.slots.blockSignals(False)

    def result_charm(self):
        sizes = talismans.parse_slots(text = self.slots.currentData() or "")
        return self.charm_for(sizes = sizes)

    def validate(self):
        if self.slots.count() == 0:
            reasons = [message for _, message in talismans.problems(charm = self.charm_for(sizes = []))]
            if any("slot layout" in reason or "gives code" in reason for reason in reasons):
                reasons = ["no slot layout fits these skills and levels on this rarity: change the levels, the skills or the rarity"]
            self.problem.setText("Not allowed: " + "; ".join(reasons or ["no valid slot layout"]))
            self.problem.setStyleSheet(f"color: {colors['warn']}")
            self.buttons.button(QDialogButtonBox.Ok).setEnabled(False)
            return
        found = talismans.problems(charm = self.result_charm())
        if found:
            self.problem.setText("Not allowed: " + "; ".join(message for _, message in found))
            self.problem.setStyleSheet(f"color: {colors['warn']}")
        else:
            self.problem.setText("Valid combination. " + talismans.rules_note())
            self.problem.setStyleSheet(f"color: {colors['ok']}")
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(not found)


class PickDialog(QDialog):
    """Pick an entry from a searchable list plus a count."""

    def __init__(self, parent, title, entries, maximum, warning = ""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.warning = QLabel(warning)
        self.warning.setWordWrap(True)
        self.warning.setStyleSheet(f"color: {colors['warn']}")
        self.combo = QComboBox()
        self.combo.setEditable(True)
        self.combo.setInsertPolicy(QComboBox.NoInsert)
        for entry in entries:
            value, text = entry[0], entry[1]
            icon = entry[2] if len(entry) > 2 else None
            if icon is not None:
                self.combo.addItem(icon, text, value)
            else:
                self.combo.addItem(text, value)
        self.count = QSpinBox()
        self.count.setRange(1, maximum)
        self.count.setValue(1)
        form = QFormLayout()
        form.addRow("Entry (type to search)", self.combo)
        form.addRow("Count", self.count)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        if warning:
            layout.addWidget(self.warning)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def value(self):
        return self.combo.currentData(), self.count.value()


class PreviewDialog(QDialog):
    """What Save will do: readable edits, files, grouped raw changes. Nothing is written until Write is clicked."""

    def __init__(self, parent, readable, raw, files, target):
        super().__init__(parent)
        self.setWindowTitle("Review before saving")
        self.resize(820, 520)
        lines = [f"Target: {target}", "", "Your edits:"]
        lines += [f"  - {text}" for text in readable]
        lines += ["", "Files that will be written (the old versions are backed up first):"]
        lines += [f"  - {name}" for name in files]
        lines += ["", f"Raw field changes ({len(raw)} field patterns; [] = array index, xN = number of copies):"]
        for file, pattern, old, new, copies in raw[:PREVIEW_RAW_LIMIT]:
            extra = f"  (x{copies})" if copies > 1 else ""
            lines.append(f"  {file}  {pattern}: {old!r} -> {new!r}{extra}")
        if len(raw) > PREVIEW_RAW_LIMIT:
            lines.append(f"  ... and {len(raw) - PREVIEW_RAW_LIMIT} more")
        text = QTextEdit()
        text.setReadOnly(True)
        text.setPlainText("\n".join(lines))
        text.setStyleSheet("font-family: monospace")
        buttons = QDialogButtonBox()
        write = buttons.addButton("Write (backup first)", QDialogButtonBox.AcceptRole)
        buttons.addButton(QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        write.setDefault(False)
        layout = QVBoxLayout(self)
        layout.addWidget(text)
        layout.addWidget(buttons)


class MainWindow(QMainWindow):
    def __init__(self, folder = None, slot = None, steam_id = None):
        super().__init__()
        self.session = None
        self.pool = QThreadPool.globalInstance()
        self.jobs = {}
        self.next_job = 0
        self.busy = False
        self.setWindowTitle("MH Rise Save Bridge")
        self.resize(*WINDOW_SIZE)

        root = QWidget()
        outer = QVBoxLayout(root)

        self.top_widgets = []
        top = QHBoxLayout()
        self.folder_edit = QLineEdit()
        self.folder_edit.setPlaceholderText("Save folder (the win64_save folder, or any copy of it)")
        browse = QPushButton("Browse...")
        browse.clicked.connect(self.browse)
        steam_button = QPushButton("My Steam save (read-only)")
        steam_button.clicked.connect(self.use_steam_folder)
        copy_button = QPushButton("Make a copy...")
        copy_button.clicked.connect(self.make_copy)
        self.steam_id_edit = QLineEdit()
        self.steam_id_edit.setPlaceholderText("SteamID (auto)")
        self.steam_id_edit.setMaximumWidth(150)
        self.slot_combo = QComboBox()
        open_button = QPushButton("Open")
        open_button.clicked.connect(self.open_selected)
        self.dark_box = QCheckBox("Dark mode")
        self.dark_box.setChecked(load_dark_setting())
        self.dark_box.toggled.connect(self.set_dark)
        top.addWidget(self.folder_edit, 1)
        top.addWidget(browse)
        top.addWidget(steam_button)
        top.addWidget(copy_button)
        transfer_button = QPushButton("Switch -> PC transfer...")
        transfer_button.clicked.connect(self.open_transfer)
        top.addWidget(transfer_button)
        outer.addLayout(top)
        second = QHBoxLayout()
        second.addWidget(QLabel("SteamID"))
        second.addWidget(self.steam_id_edit)
        second.addWidget(QLabel("Character slot"))
        second.addWidget(self.slot_combo, 1)
        second.addWidget(open_button)
        second.addWidget(self.dark_box)
        outer.addLayout(second)
        self.top_widgets = [
            self.folder_edit,
            browse,
            steam_button,
            copy_button,
            self.steam_id_edit,
            self.slot_combo,
            open_button,
        ]

        self.banner = QLabel("No save open")
        self.banner.setWordWrap(True)
        self.banner.setMargin(8)
        outer.addWidget(self.banner)
        live_row = QHBoxLayout()
        self.live_box = QCheckBox("Edit live save (dangerous: only with Steam and the game closed)")
        self.live_box.toggled.connect(self.toggle_live)
        self.process_label = QLabel("")
        live_row.addWidget(self.live_box)
        live_row.addStretch(1)
        live_row.addWidget(self.process_label)
        outer.addLayout(live_row)

        self.tabs = QTabWidget()
        self.build_hunter_tab()
        self.build_items_tab()
        self.build_decos_tab()
        self.build_equip_tab()
        self.build_charms_tab()
        outer.addWidget(self.tabs, 1)

        bottom = QHBoxLayout()
        self.staged_label = QLabel("")
        self.save_button = QPushButton("Review and save...")
        self.save_button.clicked.connect(self.review_and_save)
        self.drop_last_button = QPushButton("Drop last edit")
        self.drop_last_button.clicked.connect(self.drop_last)
        self.discard_button = QPushButton("Discard all edits")
        self.discard_button.clicked.connect(self.discard)
        self.undo_button = QPushButton("Undo last save")
        self.undo_button.clicked.connect(self.undo_save)
        bottom.addWidget(self.staged_label, 1)
        bottom.addWidget(self.drop_last_button)
        bottom.addWidget(self.discard_button)
        bottom.addWidget(self.undo_button)
        bottom.addWidget(self.save_button)
        outer.addLayout(bottom)
        self.status_line = QLabel("")
        outer.addWidget(self.status_line)
        self.setCentralWidget(root)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_processes)
        self.timer.start(5000)
        self.refresh_all()
        self.initial = (folder, slot, steam_id)

    # ---- tabs ----

    def build_hunter_tab(self):
        page = QWidget()
        form = QFormLayout(page)
        self.hunter_edits = {}
        for name, label in HUNTER_LABELS.items():
            edit_box = QLineEdit()
            edit_box.setToolTip(TARGETS[name].help + " - every duplicate copy in the files is updated together")
            edit_box.editingFinished.connect(lambda key = name: self.hunter_edited(key))
            self.hunter_edits[name] = edit_box
            form.addRow(label, edit_box)
        note = QLabel("Edits are staged in memory; nothing touches the files until you save.")
        note.setWordWrap(True)
        form.addRow(note)
        self.tabs.addTab(page, "Hunter")

    def build_items_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.item_filter = QLineEdit()
        self.item_filter.setPlaceholderText("Filter by name...")
        self.item_filter.textChanged.connect(self.refresh_items)
        self.item_table = make_table(["#", "Item", "Id", "Count"])
        self.item_table.itemDoubleClicked.connect(lambda _: self.item_set_count())
        buttons = QHBoxLayout()
        for text, handler in (
            ("Set count...", self.item_set_count),
            ("Add item...", self.item_add),
            ("Remove", self.item_remove),
        ):
            button = QPushButton(text)
            button.clicked.connect(handler)
            buttons.addWidget(button)
        buttons.addStretch(1)
        self.item_buttons = buttons
        self.item_note = QLabel("")
        self.item_note.setWordWrap(True)
        layout.addWidget(self.item_filter)
        layout.addWidget(self.item_note)
        layout.addWidget(self.item_table, 1)
        layout.addLayout(buttons)
        self.tabs.addTab(page, "Item box")

    def build_decos_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.deco_table = make_table(["#", "Decoration", "Id", "Count"])
        self.deco_table.itemDoubleClicked.connect(lambda _: self.deco_set_count())
        buttons = QHBoxLayout()
        for text, handler in (
            ("Set count...", self.deco_set_count),
            ("Add decoration...", self.deco_add),
            ("Remove", self.deco_remove),
        ):
            button = QPushButton(text)
            button.clicked.connect(handler)
            buttons.addWidget(button)
        buttons.addStretch(1)
        self.deco_buttons = buttons
        self.deco_note = QLabel("")
        self.deco_note.setWordWrap(True)
        layout.addWidget(self.deco_note)
        layout.addWidget(self.deco_table, 1)
        layout.addLayout(buttons)
        self.tabs.addTab(page, "Decorations")

    def build_equip_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        note = QLabel("Weapons and armor cannot be added or removed here (they are linked by index into packs and sets), but their augmentation (Qurious Crafting) and a weapon's Rampage skill/decoration can be edited with only legal choices. Charms are edited in the Charms tab.")
        note.setWordWrap(True)
        self.equip_table = make_table(["#", "Entry", "Augmentation"])
        self.equip_table.itemDoubleClicked.connect(lambda _: self.augment_edit())
        self.equip_buttons = QHBoxLayout()
        button = QPushButton("Edit augmentation...")
        button.clicked.connect(self.augment_edit)
        self.equip_buttons.addWidget(button)
        self.equip_buttons.addStretch(1)
        self.equip_note = QLabel("")
        self.equip_note.setWordWrap(True)
        layout.addWidget(note)
        layout.addWidget(self.equip_note)
        layout.addWidget(self.equip_table, 1)
        layout.addLayout(self.equip_buttons)
        self.tabs.addTab(page, "Equipment")

    def build_charms_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.charm_table = make_table(["#", "Charm", "Check"])
        self.charm_note = QLabel("")
        self.charm_note.setWordWrap(True)
        self.charm_table.itemDoubleClicked.connect(lambda _: self.charm_edit())
        buttons = QHBoxLayout()
        for text, handler in (
            ("Add charm...", self.charm_add),
            ("Edit...", self.charm_edit),
            ("Remove", self.charm_remove),
        ):
            button = QPushButton(text)
            button.clicked.connect(handler)
            buttons.addWidget(button)
        buttons.addStretch(1)
        self.charm_buttons = buttons
        note = QLabel(talismans.rules_note() + " Other codes can be listed and removed, not created or changed.")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addWidget(self.charm_note)
        layout.addWidget(self.charm_table, 1)
        layout.addLayout(buttons)
        self.tabs.addTab(page, "Charms")

    def open_transfer(self):
        from mhrise_save_bridge.transfer_gui import TransferDialog

        if self.session is not None and self.session.dirty:
            QMessageBox.information(
                self,
                "Unsaved edits",
                "Save or discard your staged edits first: a transfer changes the save files this window has open.",
            )
            return
        dialog = TransferDialog(parent = self)
        dialog.exec()
        if self.session is not None and any(
            Path(folder).resolve() == self.session.directory.resolve() for folder in dialog.installed
        ):
            self.load_slots(preferred = self.session.slot)

    # ---- jobs ----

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
        self.status_line.setText("")
        QMessageBox.warning(self, "Refused / failed", message)
        self.refresh_all()

    def set_busy(self, busy, text):
        self.busy = busy
        self.status_line.setText(text)
        self.tabs.setEnabled(not busy)
        for widget in self.top_widgets + [self.live_box]:
            widget.setEnabled(not busy)
        for button in (self.save_button, self.discard_button, self.undo_button, self.drop_last_button):
            button.setEnabled(False if busy else button.isEnabled())
        if not busy:
            self.refresh_all()

    # ---- opening ----

    def start(self):
        """Called once after show(): open the folder from the command line, else the live Steam folder (read-only)."""
        folder, slot, steam_id = self.initial
        if folder is None:
            found = session.default_save_dir()
            folder = str(found) if found else None
        if folder:
            self.folder_edit.setText(str(folder))
            if steam_id:
                self.steam_id_edit.setText(str(steam_id))
            self.load_slots(preferred = slot)

    def browse(self):
        path = QFileDialog.getExistingDirectory(self, "Choose a save folder", self.folder_edit.text() or str(Path.home()))
        if path:
            self.folder_edit.setText(path)
            self.load_slots()

    def use_steam_folder(self):
        found = session.steam_save_dirs()
        if not found:
            QMessageBox.information(self, "Steam folder", "No Steam Rise save folder found: use Browse.")
            return
        choice = found[0]
        if len(found) > 1:
            labels = [f"Steam account {steam.steam_id64_from_dir(save_dir = path) - steam.STEAM_ID64_BASE}" for path in found]
            label, ok = QInputDialog.getItem(self, "Steam account", "Which Steam account's save?", labels, 0, False)
            if not ok:
                return
            choice = found[labels.index(label)]
        self.folder_edit.setText(str(choice))
        self.steam_id_edit.clear()
        self.load_slots()

    def make_copy(self):
        source = self.folder_edit.text().strip()
        if not source:
            return
        destination = QFileDialog.getExistingDirectory(self, "Choose an EMPTY folder for the copy", str(Path.home()))
        if not destination:
            return
        try:
            steam_id = self.steam_id_value(directory = source)
            session.make_copy(
                directory = source,
                destination = destination,
            )
        except (session.SessionError, OSError) as error:
            QMessageBox.warning(self, "Copy", str(error))
            return
        self.steam_id_edit.setText(str(steam_id))  # a copy's path has no userdata/<id>/ to read it from
        self.folder_edit.setText(destination)
        self.load_slots()

    def steam_id_value(self, directory):
        text = self.steam_id_edit.text().strip()
        return session.guess_steam_id(
            directory = directory,
            explicit = text or None,
        )

    def load_slots(self, preferred = None):
        directory = self.folder_edit.text().strip()
        try:
            directory = str(steam.normalize_save_dir(path = directory))
        except steam.SteamError as error:
            QMessageBox.warning(self, "Save folder", str(error))
            return
        self.folder_edit.setText(directory)
        try:
            steam_id = self.steam_id_value(directory = directory)
        except session.SessionError as error:
            QMessageBox.warning(self, "SteamID", str(error))
            return

        def done(slots):
            self.slot_combo.clear()
            for info in slots:
                self.slot_combo.addItem(f"Slot {info.slot}: {info.name} (HR {info.hr} / MR {info.mr})", info.slot)
            if slots:
                index = self.slot_combo.findData(preferred) if preferred else 0
                self.slot_combo.setCurrentIndex(max(index, 0))
                self.open_selected()

        self.run_job(
            lambda: session.list_slots(
                directory = directory,
                steam_id64 = steam_id,
            ),
            done,
            "Reading the slot list...",
        )

    def confirm_discard(self):
        if self.session is not None and self.session.dirty:
            answer = QMessageBox.question(self, "Unsaved edits", "You have staged edits that were not saved. Throw them away?")
            return answer == QMessageBox.Yes
        return True

    def open_selected(self):
        slot = self.slot_combo.currentData()
        directory = self.folder_edit.text().strip()
        if slot is None or not directory or not self.confirm_discard():
            return
        try:
            steam_id = self.steam_id_value(directory = directory)
        except session.SessionError as error:
            QMessageBox.warning(self, "SteamID", str(error))
            return

        def done(opened):
            self.session = opened
            self.live_box.blockSignals(True)
            self.live_box.setChecked(False)
            self.live_box.blockSignals(False)
            self.refresh_all()

        self.run_job(
            lambda: session.EditSession.open(
                directory = directory,
                slot = slot,
                steam_id64 = steam_id,
            ),
            done,
            "Reading the save (decrypting)...",
        )

    # ---- guards ----

    def toggle_live(self, checked):
        if self.session is None:
            return
        if checked:
            blockers = self.session.blockers()
            if blockers:
                QMessageBox.warning(self, "Edit live", f"Close Steam and the game first (running: {', '.join(blockers)}).")
                self.live_box.blockSignals(True)
                self.live_box.setChecked(False)
                self.live_box.blockSignals(False)
                return
            answer = QMessageBox.question(
                self,
                "Edit the live save?",
                "This changes your real Steam save. A backup is made before every write, but a copy is safer. Enable editing?",
            )
            if answer != QMessageBox.Yes:
                self.live_box.blockSignals(True)
                self.live_box.setChecked(False)
                self.live_box.blockSignals(False)
                return
        self.session.edit_live = checked
        self.refresh_all()

    def can_edit(self):
        return self.session is not None and not self.session.read_only and not self.busy

    def refresh_processes(self):
        if self.session is None or self.busy:
            return
        blockers = self.session.blockers()
        if blockers:
            self.process_label.setText(f"Running now: {', '.join(blockers)}")
            self.process_label.setStyleSheet(f"color: {colors['warn']}")
        else:
            self.process_label.setText("Steam and the game are closed")
            self.process_label.setStyleSheet(f"color: {colors['ok']}")

    # ---- refresh ----

    def refresh_all(self):
        opened = self.session
        if opened is None:
            self.banner.setText("No save open")
            self.banner.setStyleSheet("")
            self.tabs.setEnabled(False)
            self.live_box.setEnabled(False)
            for button in (self.save_button, self.discard_button, self.undo_button, self.drop_last_button):
                button.setEnabled(False)
            return
        text, level = opened.banner()
        self.banner.setText(text)
        self.banner.setStyleSheet(f"background: {colors[level]}; color: {colors['banner_text']}; font-weight: bold")
        self.live_box.setEnabled(opened.is_live and not self.busy)
        self.tabs.setEnabled(not self.busy)
        editable = self.can_edit()
        values = opened.hunter_values()
        for name, box in self.hunter_edits.items():
            box.setText(str(values[name]))
            box.setReadOnly(not editable)
        self.refresh_items()
        deco_rows = opened.decorations()
        fill_table(
            self.deco_table,
            [(index, opened.decoration_name(deco_id = deco_id), deco_id, count) for index, deco_id, count in deco_rows],
            icons = [icon_of(opened.deco_icon(deco_id = deco_id)) for _, deco_id, _ in deco_rows],
        )
        self.deco_note.setText(self.names_note("decorations"))
        equip_icons = opened.equipment_icons()
        equipment = opened.equipment()
        fill_table(self.equip_table, equipment, icons = [icon_of(equip_icons.get(row[0], (None, None))) for row in equipment])
        self.equip_note.setText(self.names_note("weapons", "armors"))
        self.charm_note.setText(self.names_note("skills", "talismans"))
        charm_rows = opened.charms()
        fill_table(
            self.charm_table,
            [
                (
                    index,
                    talismans.describe(charm = charm),
                    "ok" if not found else "; ".join(message for _, message in found),
                )
                for index, charm, found in charm_rows
            ],
            icons = [icon_of(opened.gear_icon(gear_id = 0x10100000 + charm["rarity"])) for _, charm, _ in charm_rows],
        )
        for layout in (self.item_buttons, self.deco_buttons, self.charm_buttons):
            for position in range(layout.count()):
                widget = layout.itemAt(position).widget()
                if widget is not None:
                    widget.setEnabled(editable)
        staged = len(opened.staged)
        self.staged_label.setText(f"{staged} staged edit(s), not saved yet" if staged else "No staged edits")
        self.staged_label.setToolTip("\n".join(item.label for item in opened.staged))
        self.save_button.setEnabled(editable and staged > 0)
        self.discard_button.setEnabled(staged > 0 and not self.busy)
        self.drop_last_button.setEnabled(staged > 0 and not self.busy)
        self.undo_button.setEnabled(opened.can_undo() and not self.busy)
        self.refresh_processes()

    def names_note(self, *areas):
        """One line under a tab: where the names come from and how many of the game's entries have one."""
        names = cache.current()
        if not names.available:
            return "Game names are not loaded (no cache): ids are shown. Build it with 'build-cache' (see the README)."
        parts = []
        for area in areas:
            named, total = names.coverage().get(area, [0, 0])
            parts.append(f"{named} of {total} {area}")
        return "Names from your own game files: " + ", ".join(parts) + " in the game have a name."

    def refresh_items(self):
        if self.session is None:
            return
        needle = self.item_filter.text().strip().lower()
        rows = []
        icons = []
        for index, item_id, name, count in self.session.items():
            if needle not in name.lower():
                continue
            rows.append((index, name, item_id, count))
            path, color = self.session.item_icon(item_id = item_id)
            icons.append(item_icon(path, color) if path else None)
        fill_table(self.item_table, rows, icons = icons)
        self.item_note.setText(self.names_note("items"))

    def set_dark(self, dark):
        save_dark_setting(dark)
        apply_theme(QApplication.instance(), dark)
        self.refresh_all()

    # ---- staging helpers ----

    def stage(self, function):
        """Run one staged edit; a refusal is shown with its reason and changes nothing."""
        if not self.can_edit():
            return False
        try:
            function()
        except session.SessionError as error:
            QMessageBox.warning(self, "Not allowed", str(error))
            self.refresh_all()
            return False
        self.refresh_all()
        return True

    def hunter_edited(self, name):
        box = self.hunter_edits[name]
        if box.isReadOnly() or self.session is None:
            return
        self.stage(lambda: self.session.set_hunter(
            name = name,
            text = box.text().strip(),
        ))

    def selected_item(self):
        item_id = selected_value(self.item_table, 2)
        if item_id is None:
            QMessageBox.information(self, "Item box", "Select an item first.")
        return item_id

    def item_set_count(self):
        item_id = self.selected_item()
        if item_id is None:
            return
        current = selected_value(self.item_table, 3)
        count, ok = QInputDialog.getInt(self, "Item count", "New count:", current, 1, boxes.ITEM_MAX)
        if ok:
            self.stage(lambda: self.session.set_item_count(
                item_id = item_id,
                count = count,
            ))

    def item_add(self):
        entries = []
        for item_id, name in self.session.addable_items():
            path, color = self.session.item_icon(item_id = item_id)
            entries.append((item_id, f"{name}  (#{item_id})", item_icon(path, color) if path else None))
        dialog = PickDialog(
            self,
            "Add an item",
            entries,
            boxes.ITEM_MAX,
            warning = "Warning: a normal box already holds every real item. Ids the game does not know are dropped when it saves (put in the pouch they crashed the load). To change a quantity, use 'Set count' on the existing item instead.",
        )
        if dialog.exec() == QDialog.Accepted:
            item_id, count = dialog.value()
            self.stage(lambda: self.session.add_item(
                item_id = item_id,
                count = count,
            ))

    def item_remove(self):
        item_id = self.selected_item()
        if item_id is not None:
            self.stage(lambda: self.session.remove_item(item_id = item_id))

    def selected_deco(self):
        deco_id = selected_value(self.deco_table, 2)
        if deco_id is None:
            QMessageBox.information(self, "Decorations", "Select a decoration first.")
        return deco_id

    def deco_set_count(self):
        deco_id = self.selected_deco()
        if deco_id is None:
            return
        current = selected_value(self.deco_table, 3)
        count, ok = QInputDialog.getInt(self, "Decoration count", "New count:", current, 1, boxes.DECO_MAX)
        if ok:
            self.stage(lambda: self.session.set_deco_count(
                deco_id = deco_id,
                count = count,
            ))

    def deco_add(self):
        entries = self.session.addable_decorations()
        if entries:
            dialog = PickDialog(self, "Add a decoration", [(deco_id, f"{name}  (#{deco_id})", icon_of(self.session.deco_icon(deco_id = deco_id))) for deco_id, name in entries], boxes.DECO_MAX)
            if dialog.exec() == QDialog.Accepted:
                deco_id, count = dialog.value()
                self.stage(lambda: self.session.add_deco(
                    deco_id = deco_id,
                    count = count,
                ))
            return
        low, high = boxes.DECO_ID_RANGE
        deco_id, ok = QInputDialog.getInt(self, "Add a decoration", f"Decoration id ({low}..{high}):", low, low, high)
        if not ok:
            return
        count, ok = QInputDialog.getInt(self, "Add a decoration", "Count:", 1, 1, boxes.DECO_MAX)
        if ok:
            self.stage(lambda: self.session.add_deco(
                deco_id = deco_id,
                count = count,
            ))

    def deco_remove(self):
        deco_id = self.selected_deco()
        if deco_id is not None:
            self.stage(lambda: self.session.remove_deco(deco_id = deco_id))

    def selected_charm(self):
        index = selected_value(self.charm_table, 0)
        if index is None:
            QMessageBox.information(self, "Charms", "Select a charm first.")
        return index

    def charm_add(self):
        dialog = CharmDialog(self)
        if dialog.exec() == QDialog.Accepted:
            charm = dialog.result_charm()
            self.stage(lambda: self.session.add_charm(charm = charm))

    def charm_edit(self):
        index = self.selected_charm()
        if index is None or not self.can_edit():
            return
        current = {entry[0]: entry[1] for entry in self.session.charms()}[index]
        if current["rarity"] not in talismans.creatable_codes():
            QMessageBox.information(self, "Charm", f"{talismans.rarity_label(code = current['rarity'])} charms have no rule table here: they can be removed, not edited.")
            return
        known = {skill for position in range(2) for skill, _ in talismans.skill_choices(code = current["rarity"], position = position)}
        unknown = [skill for skill in current["skills"] if skill and skill not in known]
        if unknown:
            QMessageBox.information(self, "Charm", f"This charm uses a skill that is not on offer for its rarity (skill id {unknown[0]}): it cannot be edited here, only removed.")
            return
        dialog = CharmDialog(self, charm = current)
        if dialog.exec() == QDialog.Accepted:
            new = dialog.result_charm()
            changes = {
                "rarity": new["rarity"],
                "skills": new["skills"],
                "levels": new["levels"],
                "sizes": talismans.slots_to_sizes(counts = new["slot_counts"]),
            }
            self.stage(lambda: self.session.set_charm(
                index = index,
                changes = changes,
            ))

    def augment_edit(self):
        index = selected_value(self.equip_table, 0)
        if index is None:
            QMessageBox.information(self, "Equipment", "Select a weapon or armor piece first.")
            return
        if not self.can_edit():
            return
        rules = cache.current().augment
        if rules is None:
            QMessageBox.information(self, "Augmentation", "No augmentation rules in the cache: run build-cache first (it reads them from your own game).")
            return
        try:
            state = self.session.augment_state(index = index)
        except Exception as error:
            QMessageBox.information(self, "Augmentation", str(error))
            return
        info = rules.armor_info(state["id_val"]) if state["armor"] else rules.weapon_info(state["id_val"])
        if info is None or not info[0]:
            QMessageBox.information(self, "Augmentation", "This piece has no augmentation table: it cannot be augmented.")
            return
        dialog = AugmentDialog(self, state = state, rules = rules)
        if dialog.exec() == QDialog.Accepted:
            rows = dialog.rows()
            skill = dialog.rampage_skill.currentData()
            deco = dialog.rampage_deco.currentData()
            self.stage(lambda: self.session.set_augment(
                index = index,
                rows = rows,
                rampage_skill = skill,
                rampage_deco = deco,
            ))

    def charm_remove(self):
        index = self.selected_charm()
        if index is not None:
            self.stage(lambda: self.session.remove_charm(index = index))

    # ---- save / undo ----

    def drop_last(self):
        self.session.undo_last_edit()
        self.refresh_all()

    def discard(self):
        self.session.discard()
        self.refresh_all()

    def review_and_save(self):
        opened = self.session
        reason = opened.write_block_reason()
        if reason:
            QMessageBox.warning(self, "Cannot save", reason)
            return
        readable, raw, files = opened.preview()
        target = f"{opened.directory}  slot {opened.slot}" + ("  (LIVE Steam save)" if opened.is_live else "")
        dialog = PreviewDialog(self, readable, raw, files, target)
        if dialog.exec() != QDialog.Accepted:
            return

        def done(result):
            self.status_line.setText(f"Saved. Backup of the old files: {result.backup}")
            QMessageBox.information(
                self,
                "Saved",
                f"Written and verified (re-read, checksums, validator).\n\nFiles: {', '.join(result.changed)}\nBackup of the old files:\n{result.backup}\n\n'Undo last save' puts them back.",
            )
            self.refresh_all()

        self.run_job(opened.save, done, "Writing: backup, write, verify...")

    def undo_save(self):
        opened = self.session
        answer = QMessageBox.question(self, "Undo last save", "Put the files back from the backup of your last save?")
        if answer != QMessageBox.Yes:
            return

        def done(result):
            undone, pre = result
            self.status_line.setText(f"Restored from {undone}")
            self.refresh_all()

        self.run_job(opened.undo_last_save, done, "Restoring the backup...")

    def closeEvent(self, event):
        if self.busy:
            QMessageBox.information(self, "Working", "A read or write is still running: wait until it finishes.")
            event.ignore()
        elif self.confirm_discard():
            event.accept()
        else:
            event.ignore()


def main(argv = None):
    parser = argparse.ArgumentParser(description = "MH Rise save editor window")
    parser.add_argument("folder", nargs = "?", help = "save folder (default: your Steam save, read-only)")
    parser.add_argument("--slot", type = int)
    parser.add_argument("--steam-id")
    parser.add_argument("--transfer", action = "store_true", help = "open the Switch -> PC transfer window only")
    args = parser.parse_args(argv)
    app = QApplication(sys.argv[:1])
    apply_theme(app, load_dark_setting())
    if args.transfer:
        from mhrise_save_bridge.transfer_gui import TransferDialog

        TransferDialog().exec()
        sys.exit(0)
    window = MainWindow(
        folder = args.folder,
        slot = args.slot,
        steam_id = args.steam_id,
    )
    window.show()
    QTimer.singleShot(0, window.start)
    sys.exit(app.exec())
