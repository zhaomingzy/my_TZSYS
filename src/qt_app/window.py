"""Modern PySide6 shell for the first contract-ledger prototype."""

import sqlite3

from PySide6.QtCore import QAbstractTableModel, QDate, QModelIndex, QObject, QSortFilterProxyModel, Qt, QThread, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout,
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton,
    QProgressDialog, QSplitter, QStackedWidget, QStyle, QTableView, QTextEdit, QVBoxLayout, QWidget,
)

from src.models.contract_recognizer import batch_recognize_contract_files
from src.qt_app.theme import APP_STYLE
from src.services import contract_service as contracts


HEADERS = [('contract_id', 'ID'), ('contract_no', '合同编号'), ('contract_name', '合同名称'),
           ('project_period', '项目分期'), ('sign_date', '签约日期'), ('contract_amount_origin', '签约金额'), ('contract_amount_cost_included', '纳入成本金额'),
           ('contract_amount_dynamic', '动态金额'), ('paid_amount', '已付款'), ('performance_status', '履约状态')]


def money(value):
    return f'{float(value or 0):,.2f}'


def card(title, value='--'):
    frame = QFrame(objectName='card')
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 16, 18, 16)
    label = QLabel(title, objectName='metricLabel')
    output = QLabel(value, objectName='metricValue')
    layout.addWidget(label)
    layout.addWidget(output)
    return frame, output


def page_header(title, hint):
    frame = QWidget()
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(0, 0, 0, 8)
    layout.setSpacing(2)
    layout.addWidget(QLabel(title, objectName='pageTitle'))
    layout.addWidget(QLabel(hint, objectName='muted'))
    return frame


class ContractTableModel(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(HEADERS)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        value = self.rows[index.row()].get(HEADERS[index.column()][0])
        key = HEADERS[index.column()][0]
        if role == Qt.TextAlignmentRole and key in {'contract_amount_origin', 'contract_amount_cost_included', 'contract_amount_dynamic', 'paid_amount'}:
            return Qt.AlignRight | Qt.AlignVCenter
        if role == Qt.ForegroundRole and key == 'performance_status':
            return QColor('#34A853' if value == 0 else '#FF9500' if value == 1 else '#FF3B30')
        if role == Qt.ToolTipRole:
            return '' if value is None else str(value)
        if role != Qt.DisplayRole:
            return None
        if key in {'contract_amount_origin', 'contract_amount_cost_included', 'contract_amount_dynamic', 'paid_amount'}:
            value = money(value)
        elif key == 'performance_status':
            value = contracts.PERFORMANCE_STATUS_LABELS.get(value, '')
        return '' if value is None else str(value)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return HEADERS[section][1]
        return super().headerData(section, orientation, role)

    def contract_id(self, row):
        return self.rows[row]['contract_id']


class ContractFilterProxy(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.keyword = ''
        self.period_id = None
        self.performance_status = None

    def set_filters(self, keyword='', period_id=None, performance_status=None):
        self.keyword = keyword.casefold().strip()
        self.period_id = period_id
        self.performance_status = performance_status
        self.invalidateFilter()

    def filterAcceptsRow(self, row, parent):
        model = self.sourceModel()
        data = model.rows[row]
        if self.period_id and data.get('project_period_id') != self.period_id:
            return False
        if self.performance_status is not None and data.get('performance_status') != self.performance_status:
            return False
        if self.keyword:
            text = ' '.join(str(data.get(key) or '') for key in ('contract_no', 'contract_name', 'project_period', 'contract_party_a', 'contract_party_b')).casefold()
            return self.keyword in text
        return True


class ContractDialog(QDialog):
    def __init__(self, parent=None, contract_id=None):
        super().__init__(parent)
        self.contract_id = contract_id
        self.file_path = None
        self.setWindowTitle('编辑合同' if contract_id else '新建合同')
        self.setMinimumWidth(720)
        self._build()
        if contract_id:
            self._load()

    def showEvent(self, event):
        super().showEvent(event)
        if self.parentWidget() is not None:
            frame = self.frameGeometry()
            frame.moveCenter(self.parentWidget().frameGeometry().center())
            self.move(frame.topLeft())

    def _build(self):
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('合同录入信息', objectName='pageTitle'))
        form = QFormLayout()
        self.no = QLineEdit(); self.name = QLineEdit(); self.party_a = QLineEdit(); self.party_b = QLineEdit()
        self.sign = QLineEdit(); self.start = QLineEdit(); self.end = QLineEdit(); self.amount = QLineEdit('0'); self.non_cost = QLineEdit('0'); self.cost_included = QLineEdit('0.00'); self.cost_included.setReadOnly(True)
        self.amount.textChanged.connect(self._update_cost_included); self.non_cost.textChanged.connect(self._update_cost_included)
        self.period = QComboBox(); self.cross = QCheckBox('跨期合同')
        self.performance = QComboBox(); self.performance.addItems(contracts.PERFORMANCE_STATUS)
        self.settlement = QComboBox(); self.settlement.addItems(contracts.SETTLEMENT_STATUS)
        self.payment = QTextEdit(); self.payment.setFixedHeight(64)
        self.file_label = QLabel('未选择附件', objectName='muted')
        for option in contracts.project_period_options():
            self.period.addItem(option['label'], option['id'])
        for text, widget in [('合同编号', self.no), ('合同名称', self.name), ('甲方单位', self.party_a), ('乙方单位', self.party_b),
                             ('签约日期', self.sign), ('履约开始', self.start), ('履约结束', self.end), ('签约金额', self.amount), ('不纳入成本金额', self.non_cost), ('纳入成本金额', self.cost_included),
                             ('项目分期', self.period), ('合同属性', self.cross), ('履约状态', self.performance),
                             ('结算状态', self.settlement), ('付款方式', self.payment)]:
            form.addRow(text, widget)
        layout.addLayout(form)
        attachment = QHBoxLayout(); choose = QPushButton('选择附件'); choose.clicked.connect(self._pick_file)
        attachment.addWidget(self.file_label, 1); attachment.addWidget(choose); layout.addLayout(attachment)
        actions = QHBoxLayout(); actions.addStretch(); cancel = QPushButton('取消'); cancel.clicked.connect(self.reject)
        save = QPushButton('保存', objectName='primary'); save.clicked.connect(self._save)
        actions.addWidget(cancel); actions.addWidget(save); layout.addLayout(actions)

    def _load(self):
        row = contracts.get_contract(self.contract_id)
        if not row:
            QMessageBox.critical(self, '错误', '未找到合同记录'); self.reject(); return
        self.no.setText(row.get('contract_no') or ''); self.name.setText(row.get('contract_name') or '')
        self.party_a.setText(row.get('contract_party_a') or ''); self.party_b.setText(row.get('contract_party_b') or '')
        self.sign.setText(row.get('sign_date') or ''); self.start.setText(row.get('start_date') or ''); self.end.setText(row.get('end_date') or '')
        self.amount.setText(str(row.get('contract_amount_origin') or 0)); self.non_cost.setText(str(row.get('contract_amount_non_cost') or 0)); self._update_cost_included(); self.cross.setChecked(bool(row.get('is_cross_period')))
        self.performance.setCurrentText(contracts.PERFORMANCE_STATUS_LABELS.get(row.get('performance_status'), '履行中'))
        self.settlement.setCurrentText(contracts.SETTLEMENT_STATUS_LABELS.get(row.get('settlement_status'), '未结算'))
        self.payment.setPlainText(row.get('payment_method_desc') or '')
        index = self.period.findData(row.get('project_period_id')); self.period.setCurrentIndex(max(0, index))
        if row.get('file_id'): self.file_label.setText(f'当前附件：{row["file_id"]}')

    def _pick_file(self):
        path, _ = QFileDialog.getOpenFileName(self, '选择合同附件', '', '合同文件 (*.docx *.pdf);;所有文件 (*)')
        if path:
            self.file_path = path; self.file_label.setText(path)

    def _update_cost_included(self):
        try:
            value = float(self.amount.text() or 0) - float(self.non_cost.text() or 0)
            self.cost_included.setText(f'{value:.2f}' if value >= 0 else '')
        except ValueError:
            self.cost_included.setText('')

    def _save(self):
        try:
            contracts.save_contract({
                'contract_no': self.no.text(), 'contract_name': self.name.text(), 'contract_party_a': self.party_a.text(),
                'contract_party_b': self.party_b.text(), 'sign_date': self.sign.text(), 'start_date': self.start.text(),
                'end_date': self.end.text(), 'contract_amount_origin': self.amount.text(), 'contract_amount_non_cost': self.non_cost.text(), 'project_period_id': self.period.currentData(),
                'is_cross_period': self.cross.isChecked(), 'performance_status': self.performance.currentText(),
                'settlement_status': self.settlement.currentText(), 'payment_method_desc': self.payment.toPlainText(),
            }, self.contract_id, self.file_path)
        except Exception as exc:
            QMessageBox.warning(self, '无法保存', str(exc)); return
        self.accept()


class RecognitionWorker(QObject):
    progress = Signal(int, int)
    completed = Signal(list)

    def __init__(self, paths):
        super().__init__(); self.paths = paths

    def run(self):
        results = []
        for index, result in enumerate(batch_recognize_contract_files(self.paths), 1):
            results.append(result); self.progress.emit(index, len(self.paths))
        self.completed.emit(results)


class ContractPage(QWidget):
    changed = Signal()
    def __init__(self, parent=None):
        super().__init__(parent)
        self.model = ContractTableModel(self); self.proxy = ContractFilterProxy(self); self.proxy.setSourceModel(self.model)
        self.proxy.setDynamicSortFilter(True)
        self._build(); self.refresh()

    def _build(self):
        layout = QVBoxLayout(self); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(12)
        layout.addWidget(page_header('合同台账', '集中维护合同主档、状态、金额汇总和归档附件。'))
        controls = QHBoxLayout(); self.search = QLineEdit(); self.search.setPlaceholderText('搜索合同编号、名称、甲乙方…')
        self.period = QComboBox(); self.period.addItem('全部项目分期', None)
        for item in contracts.project_period_options(): self.period.addItem(item['label'], item['id'])
        self.status = QComboBox(); self.status.addItem('全部履约状态', None)
        for label, value in contracts.PERFORMANCE_STATUS.items(): self.status.addItem(label, value)
        for control in (self.search, self.period, self.status): control.currentIndexChanged.connect(self.apply_filters) if isinstance(control, QComboBox) else control.textChanged.connect(self.apply_filters)
        controls.addWidget(self.search, 1); controls.addWidget(self.period); controls.addWidget(self.status)
        new = QPushButton('新建合同', objectName='primary'); new.clicked.connect(self.new_contract)
        edit = QPushButton('编辑'); edit.clicked.connect(self.edit_contract); delete = QPushButton('删除', objectName='danger'); delete.clicked.connect(self.delete_contract)
        refresh = QPushButton('刷新'); refresh.clicked.connect(self.refresh)
        for button in (new, edit, delete, refresh): controls.addWidget(button)
        layout.addLayout(controls)
        splitter = QSplitter(Qt.Horizontal); self.table = QTableView(); self.table.setModel(self.proxy); self.table.setSelectionBehavior(QAbstractItemView.SelectRows); self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setSortingEnabled(True); self.table.horizontalHeader().setStretchLastSection(True); self.table.setAlternatingRowColors(False); self.table.selectionModel().selectionChanged.connect(self.show_detail)
        self.table.setColumnWidth(0, 62); self.table.setColumnWidth(1, 130); self.table.setColumnWidth(2, 220); self.table.setColumnWidth(3, 190)
        splitter.addWidget(self.table); self.detail = QFrame(objectName='detailCard'); detail_layout = QVBoxLayout(self.detail); detail_layout.addWidget(QLabel('合同详情', objectName='pageTitle'))
        self.detail_empty = QLabel('从列表中选择一条合同，查看金额与归档信息。', objectName='muted')
        self.detail_empty.setWordWrap(True)
        detail_layout.addWidget(self.detail_empty)
        self.detail_labels = {}
        for title, key in [('合同编号', 'contract_no'), ('合同名称', 'contract_name'), ('项目分期', 'project_period_code'), ('甲方单位', 'contract_party_a'), ('乙方单位', 'contract_party_b'), ('动态金额', 'contract_amount_dynamic'), ('结算金额', 'settlement_amount'), ('确认产值', 'output_amount_confirmed'), ('已付款', 'paid_amount')]:
            label = QLabel('—'); label.setWordWrap(True); detail_layout.addWidget(QLabel(title, objectName='metricLabel')); detail_layout.addWidget(label); self.detail_labels[key] = label
        detail_layout.addStretch(); splitter.addWidget(self.detail); splitter.setSizes([900, 320]); layout.addWidget(splitter, 1)

    def refresh(self):
        self.model.set_rows(contracts.list_contracts()); self.apply_filters(); self.changed.emit()

    def apply_filters(self, *_):
        self.proxy.set_filters(self.search.text(), self.period.currentData(), self.status.currentData())

    def selected_contract_id(self):
        index = self.table.currentIndex()
        return self.model.contract_id(self.proxy.mapToSource(index).row()) if index.isValid() else None

    def show_detail(self, *_):
        contract_id = self.selected_contract_id()
        if not contract_id:
            self.detail_empty.show()
            for label in self.detail_labels.values(): label.setText('—')
            return
        self.detail_empty.hide()
        row = contracts.get_contract(contract_id) or {}
        for key, label in self.detail_labels.items():
            value = row.get(key)
            label.setText(money(value) if key.endswith('amount') or key == 'paid_amount' else (str(value) if value not in (None, '') else '—'))

    def new_contract(self):
        if ContractDialog(self).exec(): self.refresh()

    def edit_contract(self):
        contract_id = self.selected_contract_id()
        if not contract_id: QMessageBox.information(self, '提示', '请先选择一条合同记录'); return
        if ContractDialog(self, contract_id).exec(): self.refresh()

    def delete_contract(self):
        contract_id = self.selected_contract_id()
        if not contract_id: QMessageBox.information(self, '提示', '请先选择一条合同记录'); return
        if QMessageBox.question(self, '确认删除', '确定删除所选合同主档？') != QMessageBox.Yes: return
        try: contracts.delete_contract(contract_id)
        except sqlite3.IntegrityError: QMessageBox.warning(self, '无法删除', '该合同已有下游台账记录，不能直接删除'); return
        except Exception as exc: QMessageBox.warning(self, '无法删除', str(exc)); return
        self.refresh()


class DashboardPage(QWidget):
    import_requested = Signal()
    def __init__(self, parent=None):
        super().__init__(parent); self._build(); self.refresh()
    def _build(self):
        layout = QVBoxLayout(self); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(14); layout.addWidget(page_header('数据概览', '合同数据集中管理 · 过程记录可追溯。'))
        metrics = QGridLayout(); self.metric_values = []
        for index, title in enumerate(('合同数量', '原始合同额', '动态合同额', '累计已付款')):
            frame, value = card(title); metrics.addWidget(frame, 0, index); self.metric_values.append(value)
        layout.addLayout(metrics)
        recent = QFrame(objectName='card'); recent_layout = QVBoxLayout(recent); head = QHBoxLayout(); head.addWidget(QLabel('最近更新的合同', objectName='pageTitle')); head.addStretch(); button = QPushButton('批量识别导入', objectName='primary'); button.clicked.connect(self.import_requested); head.addWidget(button); recent_layout.addLayout(head)
        self.table = QTableView(); self.table.setMinimumHeight(310); self.model = ContractTableModel(self); self.table.setModel(self.model); self.table.setEditTriggers(QAbstractItemView.NoEditTriggers); self.table.horizontalHeader().setStretchLastSection(True); recent_layout.addWidget(self.table); layout.addWidget(recent, 1)
    def refresh(self):
        values, rows = contracts.dashboard_metrics(); self.metric_values[0].setText(str(values['contract_count'])); self.metric_values[1].setText(money(values['origin_amount'])); self.metric_values[2].setText(money(values['dynamic_amount'])); self.metric_values[3].setText(money(values['paid_amount'])); self.model.set_rows(rows)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle('地产成本台账管理系统 · PySide6 原型'); self.resize(1400, 800); self.setMinimumSize(1100, 680); self._build()
    def _build(self):
        root = QWidget(objectName='canvas'); self.setCentralWidget(root); layout = QHBoxLayout(root); layout.setContentsMargins(16, 16, 16, 16); layout.setSpacing(14)
        sidebar = QFrame(objectName='sidebar'); sidebar.setFixedWidth(190); side = QVBoxLayout(sidebar); side.setContentsMargins(10, 14, 10, 14); side.addWidget(QLabel('地产成本台账', objectName='appTitle')); side.addWidget(QLabel('PySide6 原型', objectName='muted')); side.addSpacing(10); side.addWidget(QLabel('工作空间', objectName='sidebarCaption'))
        self.nav = []; names = [('数据概览', 'dashboard'), ('合同台账', 'contracts'), ('项目分期', 'period'), ('跨期台账', 'cross'), ('补充合同', 'supplement'), ('变更签证', 'change'), ('结算台账', 'settlement'), ('产值付款', 'payment'), ('导出中心', 'export')]
        side.addSpacing(12)
        icons = {
            'dashboard': QStyle.SP_ComputerIcon, 'contracts': QStyle.SP_FileIcon,
            'period': QStyle.SP_DirIcon,
            'cross': QStyle.SP_BrowserReload, 'supplement': QStyle.SP_FileDialogNewFolder,
            'change': QStyle.SP_BrowserStop, 'settlement': QStyle.SP_DialogSaveButton,
            'payment': QStyle.SP_DialogYesButton, 'export': QStyle.SP_DialogOpenButton,
        }
        for title, key in names:
            button = QPushButton(title, objectName='nav'); button.setCheckable(True); button.setIcon(self.style().standardIcon(icons[key])); button.clicked.connect(lambda checked, target=key: self.switch_page(target)); side.addWidget(button); self.nav.append((key, button))
        side.addStretch(); side.addWidget(QLabel('旧版 Tkinter 仍可使用', objectName='muted')); layout.addWidget(sidebar)
        right = QVBoxLayout(); topbar = QFrame(objectName='topbar'); top = QHBoxLayout(topbar); top.setContentsMargins(12, 8, 12, 8); self.global_search = QLineEdit(); self.global_search.setPlaceholderText('全局搜索合同…'); self.global_search.returnPressed.connect(self.global_search_contracts); top.addWidget(self.global_search, 1); import_button = QPushButton('批量识别导入', objectName='primary'); import_button.clicked.connect(self.start_batch_import); top.addWidget(import_button); right.addWidget(topbar)
        self.pages = QStackedWidget(); self.dashboard = DashboardPage(); self.contract_page = ContractPage(); self.dashboard.import_requested.connect(self.start_batch_import); self.contract_page.changed.connect(self.dashboard.refresh); self.pages.addWidget(self.dashboard); self.pages.addWidget(self.contract_page)
        self.page_map = {'dashboard': self.dashboard, 'contracts': self.contract_page}
        for key, _ in names:
            if key not in self.page_map:
                holder = QWidget(); holder_layout = QVBoxLayout(holder); holder_layout.addStretch(); holder_layout.addWidget(QLabel('该模块正在迁移到 PySide6', objectName='pageTitle'), alignment=Qt.AlignCenter); holder_layout.addWidget(QLabel('当前请继续使用旧版 Tkinter 界面处理此模块。', objectName='muted'), alignment=Qt.AlignCenter); holder_layout.addStretch(); self.page_map[key] = holder; self.pages.addWidget(holder)
        right.addWidget(self.pages, 1); layout.addLayout(right, 1); self.switch_page('dashboard')
    def switch_page(self, key):
        self.pages.setCurrentWidget(self.page_map[key])
        for nav_key, button in self.nav: button.setChecked(nav_key == key)
    def global_search_contracts(self):
        self.switch_page('contracts'); self.contract_page.search.setText(self.global_search.text()); self.contract_page.apply_filters()
    def start_batch_import(self):
        options = contracts.project_period_options()
        if not options: QMessageBox.warning(self, '无法导入', '请先在旧版中维护项目分期'); return
        dialog = QDialog(self); dialog.setWindowTitle('批量识别导入'); form = QFormLayout(dialog); combo = QComboBox();
        for option in options: combo.addItem(option['label'], option['id'])
        form.addRow('项目分期', combo); choose = QPushButton('选择文件并开始识别', objectName='primary'); form.addRow('', choose)
        def choose_files():
            paths, _ = QFileDialog.getOpenFileNames(dialog, '选择合同文件', '', '合同文件 (*.docx *.pdf)')
            if paths: dialog.accept(); self._recognize(paths, combo.currentData())
        choose.clicked.connect(choose_files)
        dialog.exec()
    def _recognize(self, paths, period_id):
        self.progress = QProgressDialog('正在识别……', '', 0, len(paths), self); self.progress.setWindowModality(Qt.WindowModal); self.progress.setCancelButton(None); self.progress.show()
        self.thread = QThread(self); self.worker = RecognitionWorker(paths); self.worker.moveToThread(self.thread); self.thread.started.connect(self.worker.run); self.worker.progress.connect(lambda current, total: self.progress.setValue(current)); self.worker.completed.connect(lambda results: self._finish_recognition(results, period_id)); self.worker.completed.connect(self.thread.quit); self.worker.completed.connect(self.worker.deleteLater); self.thread.finished.connect(self.thread.deleteLater); self.thread.start()
    def _finish_recognition(self, results, period_id):
        self.progress.close(); imported = 0; failed = []
        for result in results:
            if result.get('error'): failed.append(f'{result["file_path"]}：{result["error"]}'); continue
            try: contracts.save_recognized_contract(result['file_path'], result['recognized'], period_id); imported += 1
            except Exception as exc: failed.append(f'{result["file_path"]}：{exc}')
        self.contract_page.refresh(); message = f'成功导入 {imported} 个合同。'
        if failed: message += '\n\n失败/未导入：\n' + '\n'.join(failed[:10])
        QMessageBox.information(self, '批量识别导入完成', message)


def create_application(argv):
    app = QApplication(argv); app.setStyleSheet(APP_STYLE); return app
