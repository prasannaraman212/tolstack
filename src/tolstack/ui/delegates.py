"""Combo-box cell editors for the contributor table."""
from __future__ import annotations

from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtWidgets import QComboBox, QStyledItemDelegate, QWidget


class ComboDelegate(QStyledItemDelegate):
    def __init__(self, items: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.items = items

    def createEditor(self, parent: QWidget, option, index: QModelIndex) -> QWidget:
        box = QComboBox(parent)
        box.addItems(self.items)
        box.activated.connect(lambda _=0, b=box: self.commitData.emit(b))   # commit as soon as the user picks
        return box

    def setEditorData(self, editor: QComboBox, index: QModelIndex) -> None:
        i = editor.findText(str(index.data(Qt.EditRole)))
        editor.setCurrentIndex(max(i, 0))

    def setModelData(self, editor: QComboBox, model, index: QModelIndex) -> None:
        model.setData(index, editor.currentText(), Qt.EditRole)
