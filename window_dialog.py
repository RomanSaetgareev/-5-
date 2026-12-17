"""Форма настройки оконных функций RANK, LAG и LEAD."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from query_builder import ORDER_DIRECTIONS, WindowSpec
from ui_utils import require_identifier


class WindowDialog(QDialog):
    """RANK / LAG / LEAD с PARTITION BY и ORDER BY."""

    def __init__(
        self,
        columns: list[str],
        default_kind: str = "RANK",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.columns = columns
        self.window: WindowSpec | None = None
        self.setWindowTitle("Оконная функция")
        self.setModal(True)
        self.resize(680, 580)
        self.setMinimumSize(560, 500)

        layout = QVBoxLayout(self)
        intro = QLabel(
            "RANK нумерует строки по ORDER BY; LAG/LEAD показывают значение "
            "предыдущей/следующей строки. PARTITION BY задаёт группы, внутри "
            "которых считается функция."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet("color: #555;")
        layout.addWidget(intro)

        main_group = QGroupBox("Параметры функции")
        form = QFormLayout(main_group)
        self.kind = QComboBox()
        self.kind.addItems(("RANK", "LAG", "LEAD"))
        self.kind.setCurrentText(default_kind)
        self.alias = QLineEdit()
        self.alias.setPlaceholderText("Например, rank_f1 или prev_accuracy")
        self.value_column = QComboBox()
        self.value_column.addItems(columns)
        self.offset = QSpinBox()
        self.offset.setRange(1, 1000)
        self.offset.setValue(1)
        self.offset.setToolTip("На сколько строк назад/вперёд смотреть")
        form.addRow("Функция", self.kind)
        form.addRow("Псевдоним", self.alias)
        form.addRow("Столбец значения (LAG/LEAD)", self.value_column)
        form.addRow("Смещение (LAG/LEAD)", self.offset)
        layout.addWidget(main_group)

        partition_group = QGroupBox("PARTITION BY — разбиение на группы")
        partition_layout = QVBoxLayout(partition_group)
        self.partition_list = QListWidget()
        self.partition_list.setMaximumHeight(100)
        for column in columns:
            item = QListWidgetItem(column)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.partition_list.addItem(item)
        partition_layout.addWidget(self.partition_list)
        layout.addWidget(partition_group)

        order_group = QGroupBox("ORDER BY — порядок строк (важен для RANK/LAG/LEAD)")
        order_layout = QVBoxLayout(order_group)
        self.order_table = QTableWidget(0, 3)
        self.order_table.setHorizontalHeaderLabels(
            ("Столбец", "Направление", "")
        )
        self.order_table.verticalHeader().setVisible(False)
        self.order_table.setMaximumHeight(150)
        order_layout.addWidget(self.order_table)
        add_order = QPushButton("+ столбец сортировки")
        add_order.clicked.connect(self._add_order_row)
        order_layout.addWidget(add_order)
        layout.addWidget(order_group)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton("Отмена")
        apply_button = QPushButton("Добавить оконную функцию")
        apply_button.setDefault(True)
        cancel.clicked.connect(self.reject)
        apply_button.clicked.connect(self._apply)
        buttons.addWidget(cancel)
        buttons.addWidget(apply_button)
        layout.addLayout(buttons)

        self.kind.currentTextChanged.connect(self._update_kind)
        self._update_kind(self.kind.currentText())
        self._add_order_row()

    def _add_order_row(self) -> None:
        row = self.order_table.rowCount()
        self.order_table.insertRow(row)
        column = QComboBox()
        column.addItems(self.columns)
        direction = QComboBox()
        direction.addItems(ORDER_DIRECTIONS)
        remove = QPushButton("×")
        remove.setFixedWidth(28)
        remove.clicked.connect(
            lambda _checked=False, button=remove: self._remove_order_button(button)
        )
        self.order_table.setCellWidget(row, 0, column)
        self.order_table.setCellWidget(row, 1, direction)
        self.order_table.setCellWidget(row, 2, remove)

    def _remove_order_button(self, button: QPushButton) -> None:
        for row in range(self.order_table.rowCount()):
            if self.order_table.cellWidget(row, 2) is button:
                self.order_table.removeRow(row)
                return

    def _update_kind(self, kind: str) -> None:
        needs_value = kind in ("LAG", "LEAD")
        self.value_column.setEnabled(needs_value)
        self.offset.setEnabled(needs_value)

    def _apply(self) -> None:
        try:
            alias = require_identifier(self.alias.text(), "псевдоним оконной функции")
            order_terms = []
            for row in range(self.order_table.rowCount()):
                column = self.order_table.cellWidget(row, 0)
                direction = self.order_table.cellWidget(row, 1)
                if isinstance(column, QComboBox) and isinstance(direction, QComboBox):
                    if column.currentText():
                        order_terms.append(
                            (column.currentText(), direction.currentText())
                        )
            if not order_terms:
                raise ValueError("Добавьте хотя бы один столбец ORDER BY.")
            partition_by = []
            for index in range(self.partition_list.count()):
                item = self.partition_list.item(index)
                if item.checkState() == Qt.CheckState.Checked:
                    partition_by.append(item.text())
            kind = self.kind.currentText()
            value_column = None
            offset = 1
            if kind in ("LAG", "LEAD"):
                value_column = self.value_column.currentText()
                if not value_column:
                    raise ValueError(f"Выберите столбец значения для {kind}.")
                offset = self.offset.value()
            self.window = WindowSpec(
                kind=kind,
                alias=alias,
                value_column=value_column,
                offset=offset,
                partition_by=tuple(partition_by),
                order_by=tuple(order_terms),
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Проверьте окно", str(exc))
            return
        self.accept()
