"""Конструктор Common Table Expressions (WITH)."""

from __future__ import annotations

import psycopg2
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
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
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from db import Database, SchemaMissingError, format_db_error, logger
from query_builder import (
    FILTER_OPERATORS,
    JOIN_TYPES,
    Condition,
    CteDefinition,
    build_cte_query,
)
from ui_utils import fill_table, require_identifier, show_error

CTE_MODES = (
    ("Один CTE", "SINGLE"),
    ("UNION — объединение без дублей", "UNION"),
    ("UNION ALL — объединение с дублями", "UNION ALL"),
    ("JOIN — соединение двух CTE", "JOIN"),
)


class CteDialog(QDialog):
    """Формирует WITH-запрос из нескольких CTE и выводит результат."""

    def __init__(self, db: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.meta = db.schema_metadata()
        if not db.schema_exists():
            raise SchemaMissingError(
                "Схема cyberlab5 ещё не создана. "
                "Сначала нажмите «Создать схему и таблицы»."
            )
        self.ctes: list[CteDefinition] = []

        self.setWindowTitle("Конструктор CTE (WITH)")
        self.setModal(True)
        self.resize(1100, 800)
        self.setMinimumSize(900, 700)

        layout = QVBoxLayout(self)
        intro = QLabel(
            "Добавьте одну или несколько временных выборок CTE, затем выберите "
            "способ их использования: один CTE, UNION/UNION ALL или JOIN."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet("color: #555;")
        layout.addWidget(intro)

        splitter = QSplitter(Qt.Vertical)
        settings = QWidget()
        settings_layout = QVBoxLayout(settings)
        settings_layout.setContentsMargins(0, 0, 0, 0)

        add_group = QGroupBox("Добавить CTE")
        add_form = QFormLayout(add_group)
        self.cte_name = QLineEdit()
        self.cte_name.setPlaceholderText("Например, successful_runs")
        self.cte_table = QComboBox()
        self.cte_table.addItems(sorted(self.meta.keys()))
        if "runs" in self.meta:
            self.cte_table.setCurrentText("runs")
        self.cte_columns = QListWidget()
        self.cte_columns.setMaximumHeight(100)
        self.cte_filter_enabled = QCheckBox("Использовать WHERE")
        self.cte_filter_column = QComboBox()
        self.cte_filter_operator = QComboBox()
        self.cte_filter_operator.addItems(FILTER_OPERATORS)
        self.cte_filter_value = QLineEdit()
        self.cte_filter_value.setPlaceholderText("значение")
        add_button = QPushButton("Добавить CTE")
        add_button.clicked.connect(self._add_cte)

        add_form.addRow("Имя CTE", self.cte_name)
        add_form.addRow("Таблица", self.cte_table)
        add_form.addRow("Столбцы", self.cte_columns)
        add_form.addRow("", self.cte_filter_enabled)
        filter_row = QHBoxLayout()
        filter_row.addWidget(self.cte_filter_column, 2)
        filter_row.addWidget(self.cte_filter_operator, 1)
        filter_row.addWidget(self.cte_filter_value, 2)
        add_form.addRow("WHERE", filter_row)
        add_form.addRow(add_button)
        settings_layout.addWidget(add_group)

        list_group = QGroupBox("Добавленные CTE")
        list_layout = QVBoxLayout(list_group)
        self.cte_table_widget = QTableWidget(0, 2)
        self.cte_table_widget.setHorizontalHeaderLabels(("CTE", "Определение"))
        self.cte_table_widget.setEditTriggers(QTableWidget.NoEditTriggers)
        self.cte_table_widget.setSelectionBehavior(QTableWidget.SelectRows)
        self.cte_table_widget.verticalHeader().setVisible(False)
        self.cte_table_widget.horizontalHeader().setStretchLastSection(True)
        self.cte_table_widget.setMaximumHeight(130)
        list_layout.addWidget(self.cte_table_widget)
        remove_button = QPushButton("Удалить выбранный CTE")
        remove_button.clicked.connect(self._remove_cte)
        list_layout.addWidget(remove_button)
        settings_layout.addWidget(list_group)

        final_group = QGroupBox("Итоговая выборка")
        final_layout = QVBoxLayout(final_group)
        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Режим:"))
        self.mode_combo = QComboBox()
        for label, value in CTE_MODES:
            self.mode_combo.addItem(label, value)
        mode_row.addWidget(self.mode_combo, 2)
        mode_row.addWidget(QLabel("CTE 1:"))
        self.left_cte = QComboBox()
        mode_row.addWidget(self.left_cte, 1)
        mode_row.addWidget(QLabel("CTE 2:"))
        self.right_cte = QComboBox()
        mode_row.addWidget(self.right_cte, 1)
        mode_row.addWidget(QLabel("JOIN:"))
        self.join_type = QComboBox()
        for key in JOIN_TYPES:
            self.join_type.addItem(key, key)
        mode_row.addWidget(self.join_type)
        final_layout.addLayout(mode_row)

        join_row = QHBoxLayout()
        join_row.addWidget(QLabel("Столбец CTE 1:"))
        self.left_column = QComboBox()
        join_row.addWidget(self.left_column, 2)
        join_row.addWidget(QLabel("="))
        join_row.addWidget(QLabel("Столбец CTE 2:"))
        self.right_column = QComboBox()
        join_row.addWidget(self.right_column, 2)
        join_row.addSpacing(16)
        join_row.addWidget(QLabel("Лимит:"))
        self.limit_spin = QSpinBox()
        self.limit_spin.setRange(1, 100_000)
        self.limit_spin.setValue(200)
        self.limit_spin.setGroupSeparatorShown(True)
        join_row.addWidget(self.limit_spin)
        join_row.addStretch()
        self.run_button = QPushButton("Выполнить WITH")
        self.run_button.setDefault(True)
        self.run_button.clicked.connect(self._execute)
        join_row.addWidget(self.run_button)
        final_layout.addLayout(join_row)
        settings_layout.addWidget(final_group)

        splitter.addWidget(settings)
        results = QWidget()
        results_layout = QVBoxLayout(results)
        results_layout.setContentsMargins(0, 0, 0, 0)
        self.status_label = QLabel("Добавьте CTE и выполните запрос.")
        self.status_label.setStyleSheet("color: #555;")
        results_layout.addWidget(self.status_label)
        self.result_table = QTableWidget(0, 0)
        self.result_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.result_table.setAlternatingRowColors(True)
        self.result_table.verticalHeader().setVisible(False)
        results_layout.addWidget(self.result_table)
        splitter.addWidget(results)
        splitter.setSizes([500, 250])
        layout.addWidget(splitter)

        buttons = QHBoxLayout()
        buttons.addStretch()
        close_button = QPushButton("Закрыть")
        close_button.clicked.connect(self.accept)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)

        self.cte_table.currentTextChanged.connect(
            lambda _text: self._load_cte_columns()
        )
        self.cte_filter_enabled.toggled.connect(self._update_filter)
        self.cte_filter_operator.currentTextChanged.connect(
            lambda text: self.cte_filter_value.setEnabled(
                self.cte_filter_enabled.isChecked()
                and text not in ("IS NULL", "IS NOT NULL")
            )
        )
        self.mode_combo.currentIndexChanged.connect(self._update_mode)
        self.left_cte.currentTextChanged.connect(
            lambda _text: self._load_join_columns()
        )
        self.right_cte.currentTextChanged.connect(
            lambda _text: self._load_join_columns()
        )
        self._load_cte_columns()
        self._update_filter()
        self._update_mode()

    def _load_cte_columns(self) -> None:
        table = self.cte_table.currentText()
        columns = [column.name for column in self.meta.get(table, [])]
        self.cte_columns.clear()
        for column in columns:
            item = QListWidgetItem(column)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.cte_columns.addItem(item)
        current = self.cte_filter_column.currentText()
        self.cte_filter_column.clear()
        self.cte_filter_column.addItems(columns)
        if current in columns:
            self.cte_filter_column.setCurrentText(current)

    def _update_filter(self) -> None:
        enabled = self.cte_filter_enabled.isChecked()
        self.cte_filter_column.setEnabled(enabled)
        self.cte_filter_operator.setEnabled(enabled)
        self.cte_filter_value.setEnabled(
            enabled
            and self.cte_filter_operator.currentText() not in ("IS NULL", "IS NOT NULL")
        )

    def _update_mode(self) -> None:
        mode = self.mode_combo.currentData()
        is_join = mode == "JOIN"
        is_single = mode == "SINGLE"
        self.left_cte.setEnabled(is_join or is_single)
        self.right_cte.setEnabled(is_join)
        self.join_type.setEnabled(is_join)
        self.left_column.setEnabled(is_join)
        self.right_column.setEnabled(is_join)
        self.run_button.setEnabled(True)

    def _add_cte(self) -> None:
        try:
            name = require_identifier(self.cte_name.text(), "имя CTE")
            if any(cte.name == name for cte in self.ctes):
                raise ValueError("CTE с таким именем уже добавлен.")
            columns = []
            for index in range(self.cte_columns.count()):
                item = self.cte_columns.item(index)
                if item.checkState() == Qt.CheckState.Checked:
                    columns.append(item.text())
            if not columns:
                raise ValueError("Выберите хотя бы один столбец CTE.")
            condition = None
            if self.cte_filter_enabled.isChecked():
                operator = self.cte_filter_operator.currentText()
                if operator in ("IS NULL", "IS NOT NULL"):
                    value = None
                else:
                    value = self.cte_filter_value.text()
                    if value == "":
                        raise ValueError("Введите значение WHERE.")
                condition = Condition(
                    self.cte_filter_column.currentText(), operator, value
                )
            self.ctes.append(
                CteDefinition(
                    name=name,
                    table=self.cte_table.currentText(),
                    columns=tuple(columns),
                    condition=condition,
                )
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Проверьте данные", str(exc))
            return
        self.cte_name.clear()
        self._refresh_ctes()

    def _remove_cte(self) -> None:
        row = self.cte_table_widget.currentRow()
        if row < 0 or row >= len(self.ctes):
            QMessageBox.warning(self, "Нет выбора", "Выберите CTE в списке.")
            return
        self.ctes.pop(row)
        self._refresh_ctes()

    def _refresh_ctes(self) -> None:
        self.cte_table_widget.setRowCount(len(self.ctes))
        for row, cte in enumerate(self.ctes):
            self.cte_table_widget.setItem(row, 0, QTableWidgetItem(cte.name))
            text = f"{', '.join(cte.columns)} FROM {cte.table}"
            if cte.condition is not None:
                text += f" WHERE {cte.condition.column} {cte.condition.operator}"
            self.cte_table_widget.setItem(row, 1, QTableWidgetItem(text))
        self.cte_table_widget.resizeColumnsToContents()
        self.cte_table_widget.horizontalHeader().setStretchLastSection(True)

        names = [cte.name for cte in self.ctes]
        previous_left = self.left_cte.currentText()
        previous_right = self.right_cte.currentText()
        for combo in (self.left_cte, self.right_cte):
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(names)
            combo.blockSignals(False)
        if previous_left in names:
            self.left_cte.setCurrentText(previous_left)
        elif names:
            self.left_cte.setCurrentIndex(0)
        if previous_right in names:
            self.right_cte.setCurrentText(previous_right)
        elif len(names) >= 2:
            self.right_cte.setCurrentIndex(1)
        elif names:
            self.right_cte.setCurrentIndex(0)
        if len(names) >= 2 and self.left_cte.currentText() == self.right_cte.currentText():
            self.right_cte.setCurrentIndex(1)
        self._update_mode()
        self._load_join_columns()

    def _cte_by_name(self, name: str):
        return next((cte for cte in self.ctes if cte.name == name), None)

    def _load_join_columns(self) -> None:
        for combo, cte_combo in (
            (self.left_column, self.left_cte),
            (self.right_column, self.right_cte),
        ):
            cte = self._cte_by_name(cte_combo.currentText())
            columns = list(cte.columns) if cte else []
            current = combo.currentText()
            combo.clear()
            combo.addItems(columns)
            if current in columns:
                combo.setCurrentText(current)

    def _execute(self) -> None:
        if not self.ctes:
            QMessageBox.warning(
                self, "Нет CTE", "Добавьте хотя бы один CTE."
            )
            return
        mode = self.mode_combo.currentData()
        try:
            query, params = build_cte_query(
                ctes=self.ctes,
                mode=mode,
                left_name=self.left_cte.currentText() or None,
                right_name=self.right_cte.currentText() or None,
                left_column=self.left_column.currentText() or None,
                right_column=self.right_column.currentText() or None,
                join_type=self.join_type.currentData(),
                limit=self.limit_spin.value(),
            )
            columns, rows = self.db.fetch(query, params, description="конструктор CTE")
        except ValueError as exc:
            QMessageBox.warning(self, "Проверьте CTE", str(exc))
            return
        except psycopg2.Error as exc:
            QMessageBox.critical(self, "Ошибка БД", format_db_error(exc))
            return
        except Exception as exc:  # noqa: BLE001
            logger.exception("Неожиданная ошибка CTE")
            show_error(self, exc)
            return
        fill_table(self.result_table, columns, rows)
        self.status_label.setText(
            f"CTE: {len(self.ctes)}; режим: {mode}; строк: {len(rows)}"
        )
