"""Модуль представлений VIEW и MATERIALIZED VIEW."""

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
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from db import Database, SchemaMissingError, format_db_error, logger
from query_builder import FILTER_OPERATORS, Condition, build_view_select
from ui_utils import fill_table, require_identifier

VIEW_TYPES = (("VIEW — обычное представление", False), ("MATERIALIZED VIEW", True))


class ViewsDialog(QDialog):
    """Создание, просмотр, обновление и удаление представлений."""

    def __init__(self, db: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.views = []
        self.meta = db.schema_metadata()
        if not db.schema_exists():
            raise SchemaMissingError(
                "Схема cyberlab5 ещё не создана. "
                "Сначала нажмите «Создать схему и таблицы»."
            )
        self.setWindowTitle("Представления (VIEW / MATERIALIZED VIEW)")
        self.setModal(True)
        self.resize(1000, 720)
        self.setMinimumSize(820, 620)

        layout = QVBoxLayout(self)
        intro = QLabel(
            "Обычные VIEW всегда показывают актуальные данные. "
            "MATERIALIZED VIEW хранит снимок и обновляется кнопкой REFRESH."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet("color: #555;")
        layout.addWidget(intro)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_existing_tab(), "Существующие")
        self.tabs.addTab(self._build_create_tab(), "Создать")
        layout.addWidget(self.tabs)

        buttons = QHBoxLayout()
        buttons.addStretch()
        close_button = QPushButton("Закрыть")
        close_button.clicked.connect(self.accept)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)

        self._refresh_views()
        self._load_source_columns()

    # ------------------------------------------------------------- вкладки
    def _build_existing_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.views_table = QTableWidget(0, 3)
        self.views_table.setHorizontalHeaderLabels(("Имя", "Тип", "Определение"))
        self.views_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.views_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.views_table.setAlternatingRowColors(True)
        self.views_table.verticalHeader().setVisible(False)
        self.views_table.horizontalHeader().setStretchLastSection(True)
        self.views_table.itemSelectionChanged.connect(self._update_buttons)
        layout.addWidget(self.views_table)

        buttons = QHBoxLayout()
        self.structure_button = QPushButton("Структура")
        self.data_button = QPushButton("Данные")
        self.refresh_button = QPushButton("REFRESH")
        self.drop_button = QPushButton("Удалить представление")
        self.structure_button.clicked.connect(self._show_structure)
        self.data_button.clicked.connect(self._show_data)
        self.refresh_button.clicked.connect(self._refresh_selected)
        self.drop_button.clicked.connect(self._drop_selected)
        buttons.addWidget(self.structure_button)
        buttons.addWidget(self.data_button)
        buttons.addWidget(self.refresh_button)
        buttons.addWidget(self.drop_button)
        buttons.addStretch()
        layout.addLayout(buttons)

        self.details_tabs = QTabWidget()
        self.structure_table = QTableWidget(0, 3)
        self.structure_table.setHorizontalHeaderLabels(
            ("Столбец", "Тип", "NOT NULL")
        )
        self.structure_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.structure_table.verticalHeader().setVisible(False)
        self.details_tabs.addTab(self.structure_table, "Структура")

        self.data_table = QTableWidget(0, 0)
        self.data_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.data_table.setAlternatingRowColors(True)
        self.data_table.verticalHeader().setVisible(False)
        self.details_tabs.addTab(self.data_table, "Данные")
        layout.addWidget(self.details_tabs, 1)

        self.status_label = QLabel("Выберите представление.")
        self.status_label.setStyleSheet("color: #555;")
        layout.addWidget(self.status_label)
        return tab

    def _build_create_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        form_group = QGroupBox("Новое представление")
        form = QFormLayout(form_group)

        self.type_combo = QComboBox()
        for label, value in VIEW_TYPES:
            self.type_combo.addItem(label, value)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Например, experiments_view")
        self.source_table = QComboBox()
        self.source_table.addItems(sorted(self.meta.keys()))
        if "experiments" in self.meta:
            self.source_table.setCurrentText("experiments")
        self.columns_list = QListWidget()
        self.columns_list.setMaximumHeight(150)
        self.filter_enabled = QCheckBox("Использовать WHERE")
        self.filter_column = QComboBox()
        self.filter_operator = QComboBox()
        self.filter_operator.addItems(FILTER_OPERATORS)
        self.filter_value = QLineEdit()
        self.filter_value.setPlaceholderText("значение")

        form.addRow("Тип", self.type_combo)
        form.addRow("Имя представления", self.name_edit)
        form.addRow("Исходная таблица", self.source_table)
        form.addRow("Столбцы", self.columns_list)
        form.addRow("", self.filter_enabled)
        form.addRow("Столбец WHERE", self.filter_column)
        form.addRow("Оператор", self.filter_operator)
        form.addRow("Значение", self.filter_value)
        layout.addWidget(form_group)

        create_button = QPushButton("Создать / обновить представление")
        create_button.clicked.connect(self._create_view)
        layout.addWidget(create_button)
        hint = QLabel(
            "Для обычного VIEW одно и то же имя означает CREATE OR REPLACE VIEW, "
            "то есть обновление определения. MATERIALIZED VIEW нужно обновлять "
            "кнопкой REFRESH на вкладке «Существующие»."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #777;")
        layout.addWidget(hint)
        layout.addStretch()

        self.type_combo.currentIndexChanged.connect(self._update_filter_enabled)
        self.source_table.currentTextChanged.connect(
            lambda _text: self._load_source_columns()
        )
        self.filter_enabled.toggled.connect(self._update_filter_enabled)
        self.filter_operator.currentTextChanged.connect(
            lambda text: self.filter_value.setEnabled(
                self.filter_enabled.isChecked()
                and text not in ("IS NULL", "IS NOT NULL")
            )
        )
        self._update_filter_enabled()
        return tab

    def _update_filter_enabled(self) -> None:
        enabled = self.filter_enabled.isChecked()
        self.filter_column.setEnabled(enabled)
        self.filter_operator.setEnabled(enabled)
        self.filter_value.setEnabled(
            enabled
            and self.filter_operator.currentText() not in ("IS NULL", "IS NOT NULL")
        )

    def _load_source_columns(self) -> None:
        table = self.source_table.currentText()
        columns = [column.name for column in self.meta.get(table, [])]
        self.columns_list.clear()
        for column in columns:
            item = QListWidgetItem(column)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.columns_list.addItem(item)
        current = self.filter_column.currentText()
        self.filter_column.clear()
        self.filter_column.addItems(columns)
        if current in columns:
            self.filter_column.setCurrentText(current)

    def _refresh_views(self) -> None:
        try:
            self.views = self.db.list_views()
        except psycopg2.Error as exc:
            QMessageBox.critical(self, "Ошибка БД", format_db_error(exc))
            return
        selected = self._selected_view()
        selected_name = selected.name if selected else None
        self.views_table.setRowCount(len(self.views))
        for row, item in enumerate(self.views):
            self.views_table.setItem(row, 0, QTableWidgetItem(item.name))
            self.views_table.setItem(row, 1, QTableWidgetItem(item.kind))
            definition = QTableWidgetItem(" ".join(item.definition.split()))
            definition.setToolTip(item.definition)
            self.views_table.setItem(row, 2, definition)
        self.views_table.resizeColumnsToContents()
        self.views_table.horizontalHeader().setStretchLastSection(True)
        if selected_name:
            for row in range(self.views_table.rowCount()):
                if self.views_table.item(row, 0).text() == selected_name:
                    self.views_table.selectRow(row)
                    break
        self._update_buttons()

    def _selected_view(self):
        row = self.views_table.currentRow()
        if row < 0 or row >= len(self.views):
            return None
        name_item = self.views_table.item(row, 0)
        if name_item is None:
            return None
        name = name_item.text()
        return next((view for view in self.views if view.name == name), None)

    def _update_buttons(self) -> None:
        view = self._selected_view()
        has_selection = view is not None
        self.structure_button.setEnabled(has_selection)
        self.data_button.setEnabled(has_selection)
        self.drop_button.setEnabled(has_selection)
        self.refresh_button.setEnabled(
            has_selection and view.kind == "MATERIALIZED VIEW"
        )
        if view is not None and view.kind == "MATERIALIZED VIEW":
            self.refresh_button.setToolTip("Обновить материализованное представление")
        else:
            self.refresh_button.setToolTip(
                "REFRESH доступен только для MATERIALIZED VIEW"
            )

    def _show_structure(self) -> None:
        view = self._selected_view()
        if view is None:
            QMessageBox.warning(self, "Нет выбора", "Выберите представление.")
            return
        try:
            columns = self.db.view_structure(view.name)
        except psycopg2.Error as exc:
            QMessageBox.critical(self, "Ошибка БД", format_db_error(exc))
            return
        self.structure_table.setRowCount(len(columns))
        for row, (name, type_name, not_null) in enumerate(columns):
            self.structure_table.setItem(row, 0, QTableWidgetItem(name))
            self.structure_table.setItem(row, 1, QTableWidgetItem(type_name))
            self.structure_table.setItem(
                row, 2, QTableWidgetItem("да" if not_null else "нет")
            )
        self.structure_table.resizeColumnsToContents()
        self.structure_table.horizontalHeader().setStretchLastSection(True)
        self.details_tabs.setCurrentWidget(self.structure_table)
        self.status_label.setText(
            f"Структура {view.name}: столбцов {len(columns)}"
        )

    def _show_data(self) -> None:
        view = self._selected_view()
        if view is None:
            QMessageBox.warning(self, "Нет выбора", "Выберите представление.")
            return
        try:
            columns, rows = self.db.fetch_view_data(view.name)
        except psycopg2.Error as exc:
            QMessageBox.critical(self, "Ошибка БД", format_db_error(exc))
            return
        fill_table(self.data_table, columns, rows)
        self.details_tabs.setCurrentWidget(self.data_table)
        self.status_label.setText(f"{view.name}: строк {len(rows)}")

    def _refresh_selected(self) -> None:
        view = self._selected_view()
        if view is None or view.kind != "MATERIALIZED VIEW":
            return
        try:
            self.db.refresh_materialized_view(view.name)
        except psycopg2.Error as exc:
            QMessageBox.critical(self, "Ошибка БД", format_db_error(exc))
            return
        logger.info("MATERIALIZED VIEW %s обновлено", view.name)
        QMessageBox.information(
            self, "Готово", f"Материализованное представление {view.name} обновлено."
        )
        if self.details_tabs.currentWidget() is self.data_table:
            self._show_data()

    def _drop_selected(self) -> None:
        view = self._selected_view()
        if view is None:
            return
        answer = QMessageBox.question(
            self,
            "Удалить представление",
            f"Удалить {view.kind} {view.name}?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            self.db.drop_view(view.name, view.kind == "MATERIALIZED VIEW")
        except psycopg2.Error as exc:
            QMessageBox.critical(self, "Ошибка БД", format_db_error(exc))
            return
        QMessageBox.information(self, "Готово", f"{view.name} удалено.")
        self._refresh_views()

    def _create_view(self) -> None:
        try:
            name = require_identifier(
                self.name_edit.text(), "имя представления"
            )
            columns = []
            for index in range(self.columns_list.count()):
                item = self.columns_list.item(index)
                if item.checkState() == Qt.CheckState.Checked:
                    columns.append(item.text())
            if not columns:
                raise ValueError("Выберите хотя бы один столбец.")
            condition = None
            if self.filter_enabled.isChecked():
                operator = self.filter_operator.currentText()
                if operator in ("IS NULL", "IS NOT NULL"):
                    value = None
                else:
                    value = self.filter_value.text()
                    if value == "":
                        raise ValueError("Введите значение для WHERE.")
                condition = Condition(
                    self.filter_column.currentText(), operator, value
                )
            query = build_view_select(
                self.source_table.currentText(), columns, condition
            )
            materialized = bool(self.type_combo.currentData())
            self.db.create_view(name, query, materialized=materialized)
        except ValueError as exc:
            QMessageBox.warning(self, "Проверьте данные", str(exc))
            return
        except psycopg2.Error as exc:
            QMessageBox.critical(self, "Ошибка БД", format_db_error(exc))
            return
        except Exception as exc:  # noqa: BLE001
            logger.exception("Ошибка создания представления")
            QMessageBox.critical(self, "Ошибка", str(exc))
            return

        kind = "MATERIALIZED VIEW" if materialized else "VIEW"
        QMessageBox.information(self, "Готово", f"{kind} {name} создано.")
        self._refresh_views()
        for row in range(self.views_table.rowCount()):
            if self.views_table.item(row, 0).text() == name:
                self.views_table.selectRow(row)
                break
        self.name_edit.clear()
