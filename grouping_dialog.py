"""Форма настройки GROUPING SETS."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)


class GroupingSetsDialog(QDialog):
    """Таблица наборов группировки: строки — наборы, столбцы — поля."""

    def __init__(
        self,
        columns: list[str],
        initial_sets: list[tuple[str, ...]] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.columns = columns
        self.sets: list[tuple[str, ...]] = []
        self.setWindowTitle("Наборы GROUPING SETS")
        self.setModal(True)
        self.resize(720, 420)
        self.setMinimumSize(560, 320)

        layout = QVBoxLayout(self)
        intro = QLabel(
            "Строка — один набор группировки. Отметьте столбцы, по которым "
            "нужно сгруппировать в этом наборе. Пустая строка — итоговая строка "
            "без группировки."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet("color: #555;")
        layout.addWidget(intro)

        self.table = QTableWidget(0, len(columns))
        self.table.setHorizontalHeaderLabels(columns)
        self.table.verticalHeader().setVisible(True)
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeToContents
        )
        layout.addWidget(self.table)

        buttons = QHBoxLayout()
        add_button = QPushButton("+ набор")
        remove_button = QPushButton("− набор")
        add_button.clicked.connect(lambda: self._add_set([], checked=False))
        remove_button.clicked.connect(self._remove_set)
        buttons.addWidget(add_button)
        buttons.addWidget(remove_button)
        buttons.addStretch()
        cancel = QPushButton("Отмена")
        apply_button = QPushButton("Применить наборы")
        apply_button.setDefault(True)
        cancel.clicked.connect(self.reject)
        apply_button.clicked.connect(self._apply)
        buttons.addWidget(cancel)
        buttons.addWidget(apply_button)
        layout.addLayout(buttons)

        if initial_sets:
            for grouping_set in initial_sets:
                self._add_set(
                    [column for column in grouping_set if column in columns],
                    checked=True,
                )
        else:
            self._add_set(columns, checked=True)

    def _add_set(self, selected: list[str], checked: bool) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        selected_set = set(selected)
        for index, column in enumerate(self.columns):
            item = QTableWidgetItem("")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked
                if checked and column in selected_set
                else Qt.CheckState.Unchecked
            )
            self.table.setItem(row, index, item)
        self.table.setVerticalHeaderItem(row, QTableWidgetItem(f"Набор {row + 1}"))
        self.table.resizeColumnsToContents()

    def _remove_set(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            row = self.table.rowCount() - 1
        if row < 0:
            return
        self.table.removeRow(row)
        for index in range(self.table.rowCount()):
            self.table.setVerticalHeaderItem(
                index, QTableWidgetItem(f"Набор {index + 1}")
            )

    def _apply(self) -> None:
        if self.table.rowCount() == 0:
            QMessageBox.warning(
                self, "Нет наборов", "Добавьте хотя бы один набор группировки."
            )
            return
        result = []
        for row in range(self.table.rowCount()):
            selected = []
            for column_index, column in enumerate(self.columns):
                item = self.table.item(row, column_index)
                if item is not None and item.checkState() == Qt.CheckState.Checked:
                    selected.append(column)
            result.append(tuple(selected))
        self.sets = result
        self.accept()
