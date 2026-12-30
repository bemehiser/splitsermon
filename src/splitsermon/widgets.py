from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QToolButton


def make_revert_button() -> QToolButton:
    """The small "undo" button shown next to a setting to reset it to its default."""
    button = QToolButton()
    button.setIcon(QIcon.fromTheme("edit-undo"))
    if button.icon().isNull():
        button.setText("\u21b6")
    button.setToolTip("Reset to the default")
    return button
