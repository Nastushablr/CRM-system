from abc import ABC, ABCMeta, abstractmethod
from datetime import date
from PyQt6.QtCore import Qt, QTimer, QDate, pyqtSignal, QMimeData
from PyQt6.QtGui import QDrag, QShortcut, QKeySequence
from PyQt6.QtWidgets import (QWidget, QMainWindow, QDialog, QFrame, QStackedWidget, QHBoxLayout,
    QVBoxLayout, QGridLayout, QFormLayout, QPushButton, QLabel, QLineEdit, QScrollArea, QTableWidget,
    QTableWidgetItem, QHeaderView, QAbstractItemView, QComboBox, QMessageBox, QProgressBar, QDateEdit,
    QInputDialog, QTextEdit, QCheckBox, QTabWidget)
from model import HEAD, ADMIN, STAGES, KINDS, CATEGORIES, MANAGER, WON, LOST, ROLES
from labels import STAGE_LABELS, ROLE_LABELS, KIND_LABELS, CATEGORY_LABELS, audit_caption
from extensions import CommandFactory, OperationController

STYLE = """
QWidget{font-family:'Segoe UI','DejaVu Sans',sans-serif;font-size:13px;color:#162b49;background:#f4f5f8}
QFrame#panel,QFrame#panel QLabel,QFrame#card,QFrame#card QLabel,QFrame#kpi,QFrame#kpi QLabel,
QTableWidget,QLineEdit,QComboBox,QDateEdit,QTextEdit,QDialog,QDialog QLabel,QDialog QCheckBox{background:white}
QFrame#panel,QFrame#kpi{border:1px solid #e1e5eb;border-radius:7px}
QFrame#card{border:1px solid #e1e5eb;border-radius:6px}
QFrame#column{background:#e9edf3;border-radius:7px} QFrame#column QLabel{background:transparent}
QFrame#rail,QFrame#rail QLabel,QWidget#night,QWidget#night QLabel{background:#0c2042;color:white}
QLabel#title{font-size:21px;font-weight:bold} QLabel#muted{color:#63748c} QLabel#warn{color:#b83b28} QLabel#value{font-size:22px;font-weight:bold}
QPushButton{background:#e5ebf3;border:0;border-radius:4px;padding:8px 12px;text-align:center}
QPushButton:hover{background:#d3dfef} QPushButton#danger{background:#fbe3df;color:#8f2a1b}
QPushButton#danger:hover{background:#f4c7bf} QPushButton#primary{background:#0753cc;color:white;font-weight:bold}
QFrame#rail QPushButton{background:#0c2042;color:white;text-align:left;padding:12px}
QFrame#rail QPushButton:checked,QFrame#rail QPushButton:hover{background:#213853}
QLineEdit,QComboBox,QDateEdit,QTextEdit{border:1px solid #cfd8e4;border-radius:4px;padding:6px}
QTableWidget{border:0;gridline-color:#edf0f4} QHeaderView::section{background:#e9edf3;border:0;padding:7px}
QProgressBar{border:0;background:#e5ebf3;min-height:8px;max-height:8px;border-radius:4px}
QProgressBar::chunk{background:#2864c8;border-radius:4px}
"""
DEAL_MIME = "application/x-omis-deal"


def button(text, action, primary=False, danger=False):
    b = QPushButton(text)
    if primary:
        b.setObjectName("primary")
    elif danger:
        b.setObjectName("danger")
    b.clicked.connect(lambda checked=False: action())
    return b


def label(text, kind=""):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setObjectName(kind)
    w.setWordWrap(True)
    return w


def cash(kopecks):
    return f"{kopecks / 100:,.2f}".replace(",", " ").replace(".", ",") + " руб."


def stamp(iso):
    return iso[:16].replace("T", " ")


def day(iso):
    return f"{iso[8:10]}.{iso[5:7]}.{iso[:4]}" if iso else "—"


def confirm(parent, title, text):
    box = QMessageBox(QMessageBox.Icon.Question, title, text, parent=parent)
    yes = box.addButton("Удалить", QMessageBox.ButtonRole.DestructiveRole)
    box.addButton("Отмена", QMessageBox.ButtonRole.RejectRole)
    box.exec()
    return box.clickedButton() is yes


def options(labels, keys):
    return [(labels[k], k) for k in keys]


class IView(ABC):
    @abstractmethod
    def render(self, data): ...


class _QtABC(type(QWidget), ABCMeta):
    pass


class ClientRegistry(QWidget, IView, metaclass=_QtABC):
    selected = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.rows = []
        layout = QVBoxLayout(self)
        layout.addWidget(label("Реестр контрагентов", "title"))
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["УНП", "Название", "Контактное лицо", "Телефон", "Статус"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.cellClicked.connect(lambda r, c: self.selected.emit(self.rows[r].id))
        self.table.cellActivated.connect(lambda r, c: self.selected.emit(self.rows[r].id))
        layout.addWidget(self.table)

    def render(self, clients):
        self.rows = list(clients)
        self.table.setRowCount(len(self.rows))
        for r, c in enumerate(self.rows):
            for i, v in enumerate((c.unp, c.name, c.contact, c.phone, CATEGORY_LABELS.get(c.category, c.category))):
                self.table.setItem(r, i, QTableWidgetItem(v))


class DealTile(QFrame):
    def __init__(self, deal, client_name, on_click, next_contact="", warnings=()):
        super().__init__()
        self.deal_id, self.origin, self.on_click = deal.id, None, on_click
        self.setObjectName("card")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        v = QVBoxLayout(self)
        v.setSpacing(2)
        v.addWidget(label(client_name))
        v.addWidget(label(deal.title, "muted"))
        v.addWidget(label(cash(deal.budget)))
        v.addWidget(label("до " + day(deal.due), "muted"))
        if next_contact and not deal.closed:
            v.addWidget(label("След. контакт: " + day(next_contact),
                              "warn" if next_contact < date.today().isoformat() else "muted"))
        if warnings:
            v.addWidget(label("⚠ Нарушение регламента", "warn"))

    def mousePressEvent(self, e):
        self.origin = e.position().toPoint()

    def mouseReleaseEvent(self, e):
        if self.origin is not None:
            self.origin = None
            self.on_click(self.deal_id)

    def mouseMoveEvent(self, e):
        if self.origin is not None and e.buttons() & Qt.MouseButton.LeftButton and \
                (e.position().toPoint() - self.origin).manhattanLength() > 10:
            drag, mime = QDrag(self), QMimeData()
            mime.setData(DEAL_MIME, self.deal_id.encode())
            drag.setMimeData(mime)
            self.origin = None
            drag.exec(Qt.DropAction.MoveAction)


class StageColumn(QFrame):
    def __init__(self, stage, signal):
        super().__init__()
        self.stage, self.signal = stage, signal
        self.setObjectName("column")
        self.setAcceptDrops(True)

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(DEAL_MIME):
            e.acceptProposedAction()

    def dropEvent(self, e):
        key = bytes(e.mimeData().data(DEAL_MIME)).decode()
        e.acceptProposedAction()
        QTimer.singleShot(0, lambda: self.signal.emit(key, self.stage))


class KanbanBoard(QWidget, IView, metaclass=_QtABC):
    selected = pyqtSignal(str)
    moved = pyqtSignal(str, str)

    def __init__(self, client_name):
        super().__init__()
        self.client_name, self.rows = client_name, []
        layout = QVBoxLayout(self)
        layout.addWidget(label("Канбан-доска сделок", "title"))
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        layout.addWidget(self.scroll)

    def render(self, deals, next_contacts=None, warnings=None):
        self.rows = list(deals)
        next_contacts, warnings = next_contacts or {}, warnings or {}
        body = QWidget()
        cols = QHBoxLayout(body)
        cols.setAlignment(Qt.AlignmentFlag.AlignLeft)
        for stage in STAGES:
            items = [d for d in self.rows if d.stage == stage]
            col = StageColumn(stage, self.moved)
            col.setFixedWidth(235)
            v = QVBoxLayout(col)
            v.addWidget(label(f"{STAGE_LABELS[stage]}  ({len(items)})"))
            v.addWidget(label(cash(sum(d.budget for d in items)), "muted"))
            for d in items:
                v.addWidget(DealTile(d, self.client_name(d.client_id), self.selected.emit,
                                     next_contacts.get(d.id, ""), warnings.get(d.id, ())))
            v.addStretch()
            cols.addWidget(col)
        if not self.rows:
            cols.addWidget(label("Нет сделок. Измените поиск или создайте первую сделку.", "muted"))
        self.scroll.setWidget(body)


class AnalyticsView(QWidget):
    def __init__(self, ctrl, auth, client_name=lambda cid: cid):
        super().__init__()
        self.ctrl, self.auth, self.client_name, self.is_head = ctrl, auth, client_name, False
        v = QVBoxLayout(self)
        v.addWidget(label("Аналитика и отчёты", "title"))
        bar = QHBoxLayout()
        self.start, self.end = QDateEdit(), QDateEdit()
        for w, name, val in ((self.start, "С", QDate.currentDate().addYears(-1)), (self.end, "По", QDate.currentDate())):
            bar.addWidget(label(name))
            bar.addWidget(w)
            w.setCalendarPopup(True)
            w.setMinimumWidth(160)
            w.setDate(val)
            w.setDisplayFormat("dd.MM.yyyy")
        self.owner = QComboBox()
        self.owner.setMinimumWidth(280)
        bar.addWidget(self.owner)
        bar.addWidget(button("Сформировать", self.refresh, True))
        bar.addStretch()
        v.addLayout(bar)
        grid = QGridLayout()
        self.kpis = {}
        for i, (key, title) in enumerate((("created", "Новых сделок"), ("won", "Выиграно"),
                                          ("revenue", "Выручка"), ("conversion", "Конверсия"),
                                          ("activities", "Контактов"))):
            card = QFrame()
            card.setObjectName("kpi")
            cv = QVBoxLayout(card)
            cv.addWidget(label(title, "muted"))
            value = label("0", "value")
            cv.addWidget(value)
            grid.addWidget(card, 0, i)
            self.kpis[key] = value
        v.addLayout(grid)
        panel = QFrame()
        panel.setObjectName("panel")
        pv = QVBoxLayout(panel)
        pv.addWidget(label("Воронка по этапам (сделки, созданные за период)"))
        self.bars = []
        for s in STAGES:
            row = QHBoxLayout()
            title = label(STAGE_LABELS[s])
            title.setFixedWidth(205)
            row.addWidget(title)
            bar_ = QProgressBar()
            bar_.setTextVisible(False)
            row.addWidget(bar_)
            num = label("0")
            num.setFixedWidth(30)
            row.addWidget(num)
            pv.addLayout(row)
            self.bars.append((bar_, num))
        v.addWidget(panel)
        self.breaches = QFrame()
        self.breaches.setObjectName("panel")
        bv = QVBoxLayout(self.breaches)
        bv.addWidget(label("Контроль регламентов: сделки с нарушениями"))
        self.breach_table = QTableWidget(0, 4)
        self.breach_table.setHorizontalHeaderLabels(["Клиент", "Сделка", "Менеджер", "Нарушение"])
        self.breach_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.breach_table.verticalHeader().hide()
        self.breach_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.breach_table.setMinimumHeight(110)
        bv.addWidget(self.breach_table)
        v.addWidget(self.breaches, 1)

    def prepare(self):
        self.owner.clear()
        is_head = self.auth.current is not None and self.auth.current.role == HEAD
        self.is_head = is_head
        self.owner.setVisible(is_head)
        self.breaches.setVisible(is_head)
        if is_head:
            self.owner.addItem("Все менеджеры", None)
            for login, name in self.auth.managers():
                self.owner.addItem(name, login)

    def refresh(self):
        start, end = (x.date().toString("yyyy-MM-dd") for x in (self.start, self.end))
        try:
            r = self.ctrl.report(start, end, self.owner.currentData())
        except (ValueError, PermissionError) as e:
            QMessageBox.warning(self, "Отчёт", str(e))
            return
        for key, text in (("created", r.created), ("won", r.won), ("revenue", cash(r.revenue)),
                          ("conversion", f"{r.conversion:.0f}%"), ("activities", r.activities)):
            self.kpis[key].setText(str(text))
        for (bar, num), value in zip(self.bars, r.funnel.values()):
            bar.setRange(0, max(r.created, 1))
            bar.setValue(value)
            num.setText(str(value))
        if self.is_head:
            names = self.auth.names()
            rows = [(d, m) for d, msgs in self.ctrl.violations() for m in msgs]
            self.breach_table.setRowCount(len(rows))
            for r, (d, m) in enumerate(rows):
                for i, t in enumerate((self.client_name(d.client_id), d.title, names.get(d.owner, d.owner or "—"), m)):
                    self.breach_table.setItem(r, i, QTableWidgetItem(t))


class FormDialog(QDialog):
    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(430)
        self.setModal(True)
        self.box = QVBoxLayout(self)
        self.box.addWidget(label(title, "title"))
        self.form = QFormLayout()
        self.box.addLayout(self.form)
        self.fields = {}
        self.error = label("")
        self.error.setStyleSheet("color:#b83b28")
        self.box.addWidget(self.error)
        self.actions = QHBoxLayout()
        self.box.addLayout(self.actions)

    def field(self, key, title, value="", choices=None):
        if choices is None:
            w = QLineEdit(value)
        else:
            w = QComboBox()
            self.fill(w, choices, value)
        self.fields[key] = w
        self.form.addRow(title, w)
        return w

    @staticmethod
    def fill(combo, choices, current=None):
        combo.clear()
        for caption, data in choices:
            combo.addItem(caption, data)
        i = combo.findData(current)
        combo.setCurrentIndex(max(i, 0))

    def values(self):
        return {k: (w.currentData() if isinstance(w, QComboBox) else w.text()) for k, w in self.fields.items()}

    def run(self, fn):
        try:
            fn()
        except (ValueError, PermissionError) as e:
            self.error.setText(str(e))

    def action(self, title, fn, primary=False):
        b = button(title, lambda: self.run(fn), primary)
        self.actions.addWidget(b)
        return b


def contact_table(win, events, deal_titles=None):
    """Chronological list of contacts; deal_titles adds a 'Сделка' column (client card)."""
    heads = ["Дата", "Тип"] + (["Сделка"] if deal_titles is not None else []) + ["Результат", "Автор", "След. контакт"]
    t = QTableWidget(len(events), len(heads))
    t.setHorizontalHeaderLabels(heads)
    t.verticalHeader().hide()
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setWordWrap(True)
    t.setMinimumHeight(150)
    t.setMaximumHeight(240)
    names, today = win.auth.names(), date.today().isoformat()
    for r, e in enumerate(events):
        cells = [stamp(e.happened), KIND_LABELS.get(e.kind, e.kind)]
        if deal_titles is not None:
            cells.append(deal_titles.get(e.deal_id, "—"))
        cells += [e.result, names.get(e.author, e.author), day(e.follow_up)]
        for i, text in enumerate(cells):
            t.setItem(r, i, QTableWidgetItem(text))
    head = t.horizontalHeader()
    result_col = heads.index("Результат")
    for i in range(len(heads)):
        head.setSectionResizeMode(i, QHeaderView.ResizeMode.Stretch if i == result_col
                                  else QHeaderView.ResizeMode.ResizeToContents)
    t.resizeRowsToContents()
    return t


class ContactDialog(FormDialog):
    """Record a call, meeting, e-mail or note with its result and the date of the next interaction."""
    def __init__(self, win, client, deal=None, kind="call"):
        super().__init__(win, "Фиксация контакта")
        self.setMinimumWidth(500)
        self.form.addRow("Клиент", label(client.name))
        if deal:
            self.form.addRow("Сделка", label(deal.title))
            self.deal_box = None
        else:
            self.deal_box = QComboBox()
            self.fill(self.deal_box, [("Без привязки к сделке", None)] +
                      [(d.title, d.id) for d in win.deals.visible() if d.client_id == client.id])
            self.form.addRow("Сделка", self.deal_box)
        self.kind = QComboBox()
        self.fill(self.kind, options(KIND_LABELS, KINDS), kind)
        self.form.addRow("Тип контакта", self.kind)
        self.result = QTextEdit()
        self.result.setAcceptRichText(False)
        self.result.setPlaceholderText("Итоги разговора, встречи или переписки")
        self.result.setFixedHeight(100)
        self.form.addRow("Результат", self.result)
        row = QHBoxLayout()
        self.follow_on = QCheckBox("Назначить")
        self.follow_on.setChecked(True)
        self.follow = QDateEdit(QDate.currentDate().addDays(3))
        self.follow.setCalendarPopup(True)
        self.follow.setDisplayFormat("dd.MM.yyyy")
        self.follow.setMinimumDate(QDate.currentDate())
        self.follow.setMinimumWidth(150)
        self.follow_on.toggled.connect(self.follow.setEnabled)
        row.addWidget(self.follow_on)
        row.addWidget(self.follow)
        row.addStretch()
        self.form.addRow("Следующий контакт", row)

        def save():
            win.events.record(client.id, deal.id if deal else self.deal_box.currentData(), self.kind.currentData(),
                              self.result.toPlainText(),
                              self.follow.date().toString("yyyy-MM-dd") if self.follow_on.isChecked() else "")
            self.accept()
        self.action("Сохранить", save, True)
        self.action("Отмена", self.reject)


class ClientCard(FormDialog):
    def __init__(self, win, client=None):
        super().__init__(win, client.name if client else "Новый контрагент")
        for key, title in (("name", "Название"), ("unp", "УНП"), ("phone", "Телефон"),
                           ("email", "Email"), ("contact", "Контактное лицо")):
            self.field(key, title, getattr(client, key, "") if client else "")
        self.field("category", "Статус", client.category if client else "active", options(CATEGORY_LABELS, CATEGORIES))
        self.saved = None
        self.setMinimumWidth(720)
        if client:
            deals = [d for d in win.deals.repo.select("client_id=?", (client.id,))]
            events = win.events.for_client(client.id)
            self.form.addRow("История контактов", contact_table(win, events, {d.id: d.title for d in deals})
                             if events else label("Контактов пока нет"))
            self.form.addRow("Сделки", label("\n".join(f"{d.title} · {STAGE_LABELS[d.stage]}" for d in deals) or "Сделок нет"))

        def save():
            self.saved = win.clients.store(**self.values(), client_id=client.id if client else None)
            self.accept()
        def contact():
            if ContactDialog(win, client).exec():
                self.accept()

        def delete():
            n_deals, n_events = win.clients.dependents(client.id)
            text = f"Удалить клиента «{client.name}»?"
            if n_deals or n_events:
                text += f"\nВместе с ним будут удалены сделки ({n_deals}) и записи о контактах ({n_events})."
            if confirm(self, "Удаление клиента", text):
                win.clients.delete(client.id)
                self.accept()
        self.action("Сохранить профиль", save, True)
        if client:
            self.action("+ Контакт", contact)
            self.action("Удалить", delete).setObjectName("danger")
        self.action("Закрыть", self.reject)


class DealForm(FormDialog):
    """Create or edit a deal. The client can be changed, edited or created right here."""
    def __init__(self, win, deal=None):
        super().__init__(win, "Редактирование сделки" if deal else "Новая сделка")
        self.win = win
        self.client_box = self.field("client_id", "Контрагент", choices=[])
        row = QHBoxLayout()
        row.addWidget(button("Изменить клиента", self.edit_client))
        row.addWidget(button("+ Новый клиент", self.new_client))
        self.form.addRow("", row)
        self.reload_clients(deal.client_id if deal else None)
        self.field("title", "Продукт / услуга", deal.title if deal else "")
        self.field("amount", "Бюджет, руб.", f"{deal.budget / 100:.2f}" if deal else "")
        self.field("due", "План закрытия (ГГГГ-ММ-ДД)", deal.due if deal else date.today().isoformat())
        if win.auth.current.role == HEAD and not deal:
            self.field("owner", "Менеджер", choices=[(n, l) for l, n in win.auth.managers()])

        def save():
            vals = self.values()
            if deal:
                win.deals.update(deal.id, **vals)
            else:
                win.deals.create(**vals)
            self.accept()
        self.action("Сохранить" if deal else "Создать", save, True)
        self.action("Отмена", self.reject)

    def reload_clients(self, current=None):
        self.fill(self.client_box, [(c.name, c.id) for c in self.win.clients.repo.select()], current)

    def edit_client(self):
        if self.client_box.currentData():
            dlg = ClientCard(self.win, self.win.clients.repo.get(self.client_box.currentData()))
            dlg.exec()
            self.reload_clients(dlg.saved.id if dlg.saved else self.client_box.currentData())

    def new_client(self):
        dlg = ClientCard(self.win)
        dlg.exec()
        self.reload_clients(dlg.saved.id if dlg.saved else self.client_box.currentData())


def stage_caption(deal, stage):
    if stage == LOST:
        return "✖ " + STAGE_LABELS[stage]
    if stage == WON:
        return "✔ " + STAGE_LABELS[stage]
    back = STAGES.index(stage) < STAGES.index(deal.stage)
    return ("← Вернуть: " if back else "→ Далее: ") + STAGE_LABELS[stage]


class DealCard(FormDialog):
    def __init__(self, win, deal):
        super().__init__(win, "Сделка #" + deal.id[:6])
        self.setMinimumWidth(740)
        client = win.clients.repo.get(deal.client_id)
        names, is_head = win.auth.names(), win.auth.current.role == HEAD
        self.form.addRow("Клиент", label(client.name))
        self.form.addRow("Продукт", label(deal.title))
        self.form.addRow("Бюджет", label(cash(deal.budget)))
        self.form.addRow("Этап", label(STAGE_LABELS[deal.stage]))
        self.form.addRow("Ответственный", label(names.get(deal.owner, deal.owner) if deal.owner else "Не назначен"))
        self.form.addRow("План закрытия", label(day(deal.due)))
        next_contact = win.events.next_contact(deal.id)
        if not deal.closed:
            overdue = bool(next_contact) and next_contact < date.today().isoformat()
            self.form.addRow("Следующий контакт", label(day(next_contact) + (" (просрочен)" if overdue else ""),
                                                        "warn" if overdue else ""))
        if is_head and not deal.closed:
            notes = next((m for d, m in win.analytics.violations() if d.id == deal.id), [])
            if notes:
                self.form.addRow("Регламент", label("\n".join("⚠ " + m for m in notes), "warn"))
        elif not is_head and deal.stage == STAGES[3]:
            self.form.addRow("Примечание", label("Перевод в статус «Выиграна» или «Проиграна» утверждает руководитель.", "muted"))
        history = win.events.for_deal(deal.id)
        self.form.addRow("Контакты", contact_table(win, history) if history else label("Пока нет"))

        def change():
            stages = win.deals.allowed_stages(deal)
            if not stages:
                self.error.setText("Для этой сделки нет доступных переходов.")
                return
            captions = [stage_caption(deal, s) for s in stages]
            nxt = STAGES[STAGES.index(deal.stage) + 1]
            default = stages.index(nxt) if nxt in stages else 0
            caption, ok = QInputDialog.getItem(self, "Смена этапа", "Новый этап", captions, default, False)
            if ok:
                win.dispatch.run(win.commands.create_stage_command(deal, stages[captions.index(caption)]))
                self.accept()

        def contact():
            if ContactDialog(win, client, deal).exec():
                self.accept()

        def edit():
            if DealForm(win, deal).exec():
                self.accept()

        def assign():
            managers = win.auth.managers()
            name, ok = QInputDialog.getItem(self, "Переназначение", "Менеджер", [n for _, n in managers], 0, False)
            if ok:
                win.deals.assign(deal.id, [l for l, n in managers if n == name][0])
                self.accept()

        def delete():
            if confirm(self, "Удаление сделки", f"Удалить сделку «{deal.title}»?\nЗаписи о контактах останутся в истории клиента."):
                win.deals.delete(deal.id)
                self.accept()

        if not deal.closed:
            self.action("Сменить этап", change, True)
            self.action("Редактировать", edit)
            if is_head:
                self.action("Переназначить", assign)
        self.action("+ Контакт", contact)
        if is_head or not deal.closed:
            self.action("Удалить", delete).setObjectName("danger")
        self.action("Закрыть", self.reject)


class AdminView(QWidget):
    """System administrator: accounts and roles, action journal, backups and integrity check."""
    def __init__(self, ctrl, auth):
        super().__init__()
        self.ctrl, self.auth = ctrl, auth
        v = QVBoxLayout(self)
        v.addWidget(label("Администрирование", "title"))
        tabs = QTabWidget()
        v.addWidget(tabs)
        tabs.addTab(self._users_tab(), "Учётные записи")
        tabs.addTab(self._audit_tab(), "Журнал действий")
        tabs.addTab(self._backup_tab(), "Резервное копирование")

    @staticmethod
    def _table(heads):
        t = QTableWidget(0, len(heads))
        t.setHorizontalHeaderLabels(heads)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        t.verticalHeader().hide()
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        return t

    def _fill(self, table, rows):
        table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for i, text in enumerate(row):
                table.setItem(r, i, QTableWidgetItem(str(text)))

    def _guard(self, fn):
        try:
            fn()
        except (ValueError, PermissionError) as e:
            QMessageBox.warning(self, "Администрирование", str(e))
        self.refresh()

    def _users_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        bar = QHBoxLayout()
        bar.addWidget(button("+ Создать учётную запись", lambda: self._guard(self.create_user), True))
        bar.addWidget(button("Сменить роль", lambda: self._guard(self.change_role)))
        bar.addWidget(button("Сбросить пароль", lambda: self._guard(self.reset_password)))
        bar.addStretch()
        v.addLayout(bar)
        self.users = self._table(["Логин", "Имя", "Роль"])
        v.addWidget(self.users)
        return w

    def _audit_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        bar = QHBoxLayout()
        self.audit_search = QLineEdit()
        self.audit_search.setPlaceholderText("Фильтр по пользователю, действию или объекту…")
        self.audit_search.setMaximumWidth(380)
        self.audit_search.textChanged.connect(self.refresh)
        bar.addWidget(self.audit_search)
        bar.addWidget(button("Обновить", self.refresh))
        bar.addStretch()
        v.addLayout(bar)
        self.audit = self._table(["Время (UTC)", "Пользователь", "Действие", "Объект"])
        v.addWidget(self.audit)
        return w

    def _backup_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        self.backup_path = label("", "muted")
        v.addWidget(self.backup_path)
        bar = QHBoxLayout()
        bar.addWidget(button("Создать резервную копию", lambda: self._guard(self.make_backup), True))
        bar.addWidget(button("Проверить целостность базы", lambda: self._guard(self.check)))
        bar.addStretch()
        v.addLayout(bar)
        self.status = label("")
        v.addWidget(self.status)
        self.backups = self._table(["Файл", "Размер, КБ", "Создан"])
        v.addWidget(self.backups)
        return w

    def create_user(self):
        dlg = FormDialog(self, "Новая учётная запись")
        dlg.field("login", "Логин")
        dlg.field("name", "Имя и фамилия")
        dlg.field("role", "Роль", MANAGER, options(ROLE_LABELS, (MANAGER, "head", ADMIN)))
        dlg.field("password", "Пароль (от 8 символов)").setEchoMode(QLineEdit.EchoMode.Password)

        def save():
            self.ctrl.create_user(**dlg.values())
            dlg.accept()
        dlg.action("Создать", save, True)
        dlg.action("Отмена", dlg.reject)
        dlg.exec()

    def _selected_login(self):
        row = self.users.currentRow()
        if row < 0:
            raise ValueError("Выберите учётную запись в таблице.")
        return self.users.item(row, 0).text()

    def change_role(self):
        login = self._selected_login()
        keys = (MANAGER, "head", ADMIN)
        caption, ok = QInputDialog.getItem(self, "Смена роли", f"Новая роль для {login}",
                                           [ROLE_LABELS[k] for k in keys], 0, False)
        if ok:
            self.ctrl.change_role(login, keys[[ROLE_LABELS[k] for k in keys].index(caption)])

    def reset_password(self):
        login = self._selected_login()
        text, ok = QInputDialog.getText(self, "Сброс пароля", f"Новый пароль для {login}", QLineEdit.EchoMode.Password)
        if ok:
            self.ctrl.reset_password(login, text)

    def make_backup(self):
        path = self.ctrl.backup()
        self.status.setText(f"Копия создана: {path.name}")

    def check(self):
        ok, text = self.ctrl.check_integrity()
        self.status.setText(("✔ " if ok else "✖ ") + text)

    def refresh(self, *_):
        if not (self.auth.current and self.auth.current.role == ADMIN):
            return
        self._fill(self.users, [(l, n, ROLE_LABELS.get(r, r)) for l, n, r in self.ctrl.users()])
        self._fill(self.audit, [(at, actor, audit_caption(action), obj[:8] if len(obj) == 32 else obj)
                                for at, actor, action, obj in self.ctrl.audit_log(self.audit_search.text())])
        self.backup_path.setText("Папка копий: " + str(self.ctrl.backup_dir))
        self._fill(self.backups, [(n, f"{size / 1024:.0f}", f"{at:%Y-%m-%d %H:%M}") for n, size, at in self.ctrl.backups()])


class MainWindow(QMainWindow):
    def __init__(self, controllers):
        super().__init__()
        self.auth, self.clients, self.deals = controllers["auth"], controllers["clients"], controllers["deals"]
        self.events, self.analytics, self.admin = controllers["events"], controllers["analytics"], controllers["admin"]
        self.board = KanbanBoard(lambda cid: self.clients.repo.get(cid).name)
        self.registry = ClientRegistry()
        self.new_session_tools()
        self.dialog, self.finished_session, self.state, self.pages = None, False, "loading", {}
        self.setWindowTitle("CRM Система | ОМИС")
        self.resize(1100, 620)
        self.setMinimumSize(800, 480)
        self.setStyleSheet(STYLE)
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        self._splash("loading", "CRM: Инициализация компонентов…", "")
        self._splash("exit", "Сессия завершена", "Данные сохранены. До свидания.")
        self._login()
        self._register()
        self._workspace()
        self.board.selected.connect(self.open_deal)
        self.board.moved.connect(self.drop_stage)
        self.registry.selected.connect(self.open_client)
        for ctrl in (self.deals, self.clients, self.events):
            ctrl.subscribe(self.refresh)
        self._shortcuts()
        self.goto("loading")
        QTimer.singleShot(650, self.ready)

    def new_session_tools(self):
        self.commands = CommandFactory(self.deals)
        self.dispatch = self.commands.create_dispatcher()
        self.operations = OperationController(self.dispatch)

    def _shortcuts(self):
        for shortcut, name in (("Ctrl+Z", "request_undo"), ("Ctrl+Y", "request_redo")):
            def operate(name=name):
                if self.state != "board":
                    return
                try:
                    getattr(self.operations, name)()
                except (ValueError, PermissionError) as exc:
                    QMessageBox.warning(self, "Операция", str(exc))
                self.refresh()
            QShortcut(QKeySequence(shortcut), self, activated=operate)

    def ready(self):
        if self.state == "loading":
            self.goto("login")

    def drop_stage(self, deal_id, stage):
        try:
            deal = self.deals.access(deal_id)
            if deal.stage == stage:
                return
            self.dispatch.run(self.commands.create_stage_command(deal, stage))
        except (ValueError, PermissionError) as e:
            QMessageBox.warning(self, "Смена этапа", str(e))
        self.refresh()

    def add_page(self, name, widget):
        self.pages[name] = widget
        self.stack.addWidget(widget)

    def goto(self, name):
        self.state = name
        self.stack.setCurrentWidget(self.pages[name])
        if name == "login":
            self.password.setFocus()

    def _splash(self, name, text, sub):
        p = QWidget()
        p.setObjectName("night")
        v = QVBoxLayout(p)
        v.addStretch()
        for t, k in ((text, "title"), (sub, "muted")):
            l = label(t, k)
            l.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v.addWidget(l)
        v.addStretch()
        self.add_page(name, p)

    def _login(self):
        p = QWidget()
        v = QVBoxLayout(p)
        v.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box = QFrame()
        box.setObjectName("panel")
        box.setFixedWidth(330)
        f = QVBoxLayout(box)
        f.setContentsMargins(22, 22, 22, 22)
        f.addWidget(label("Вход в CRM", "title"))
        self.login = QLineEdit()
        self.login.setPlaceholderText("Логин")
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText("Пароль")
        f.addWidget(self.login)
        f.addWidget(self.password)
        f.addWidget(button("Войти", self.enter, True))
        f.addWidget(label("Нет аккаунта?", "muted"))
        f.addWidget(button("Зарегистрироваться", self.open_register))
        self.password.returnPressed.connect(self.enter)
        self.login.returnPressed.connect(self.password.setFocus)
        v.addWidget(box)
        self.add_page("login", p)

    def fill_demo(self, login):
        self.login.setText(login)
        self.password.setText("Demo2026!")
        self.password.setFocus()

    def _register(self):
        p = QWidget()
        v = QVBoxLayout(p)
        v.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box = QFrame()
        box.setObjectName("panel")
        box.setFixedWidth(380)
        f = QVBoxLayout(box)
        f.setContentsMargins(22, 22, 22, 22)
        f.addWidget(label("Регистрация", "title"))
        form = QFormLayout()
        f.addLayout(form)
        self.reg_name, self.reg_login = QLineEdit(), QLineEdit()
        self.reg_password, self.reg_confirm = QLineEdit(), QLineEdit()
        for w in (self.reg_password, self.reg_confirm):
            w.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Имя и фамилия", self.reg_name)
        form.addRow("Логин", self.reg_login)
        form.addRow("Пароль", self.reg_password)
        form.addRow("Повторите пароль", self.reg_confirm)
        f.addWidget(label("Регистрация создаёт учётную запись менеджера. Записи руководителя и "
                          "администратора создаёт системный администратор.", "muted"))
        self.reg_error = label("")
        self.reg_error.setStyleSheet("color:#b83b28")
        f.addWidget(self.reg_error)
        f.addWidget(button("Зарегистрироваться", self.register, True))
        f.addWidget(button("Уже есть аккаунт? Войти", lambda: self.goto("login")))
        self.reg_confirm.returnPressed.connect(self.register)
        v.addWidget(box)
        self.add_page("register", p)

    def open_register(self):
        self.reg_error.setText("")
        self.goto("register")
        self.reg_name.setFocus()

    def register(self):
        login, password = self.reg_login.text(), self.reg_password.text()
        try:
            self.auth.register(login, self.reg_name.text(), MANAGER,
                               password, self.reg_confirm.text())
        except ValueError as e:
            self.reg_error.setText(str(e))
            return
        for w in (self.reg_name, self.reg_login, self.reg_password, self.reg_confirm):
            w.clear()
        self.reg_error.setText("")
        self.login.setText(login)
        self.password.setText(password)
        self.enter()

    def enter(self):
        try:
            user = self.auth.login(self.login.text(), self.password.text())
        except ValueError as e:
            self.state = "error"
            dlg = FormDialog(self, "Ошибка входа")
            dlg.form.addRow(label(str(e) + " Повторите попытку."))
            dlg.action("Повторить", dlg.accept, True)
            dlg.action("Выйти", self.finish)
            self._dialog(dlg, lambda: self.goto("login") if not self.finished_session else None)
            return
        self.password.clear()
        self.new_session_tools()
        self.user_label.setText(f"{user.name}\n{ROLE_LABELS.get(user.role, user.role)}")
        allowed = ("admin",) if user.role == ADMIN else ("board", "registry", "analytics")
        for key, b in self.nav.items():
            b.setVisible(key in allowed)
        self.show_section(allowed[0])

    def switch_account(self):
        self.auth.logout()
        self.login.clear()
        self.password.clear()
        self.goto("login")
        self.login.setFocus()

    def _workspace(self):
        root = QWidget()
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        rail = QFrame()
        rail.setObjectName("rail")
        rail.setFixedWidth(205)
        v = QVBoxLayout(rail)
        v.addWidget(label("CRM Система", "title"))
        self.user_label = label("")
        v.addWidget(self.user_label)
        v.addSpacing(14)
        self.nav = {}
        for k, t in (("board", "Канбан-доска сделок"), ("registry", "Реестр контрагентов"),
                     ("analytics", "Аналитика и отчёты"), ("admin", "Администрирование")):
            b = button(t, lambda k=k: self.show_section(k))
            b.setCheckable(True)
            v.addWidget(b)
            self.nav[k] = b
        v.addStretch()
        v.addWidget(button("Сменить аккаунт", self.switch_account))
        v.addWidget(button("Выход", self.finish))
        h.addWidget(rail)
        w = QWidget()
        body = QVBoxLayout(w)
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск…")
        self.search.setMaximumWidth(300)
        self.search.textChanged.connect(self.refresh)
        bar.addWidget(self.search)
        bar.addStretch()
        self.add = button("+ Создать", self.create, True)
        bar.addWidget(self.add)
        body.addLayout(bar)
        self.inner = QStackedWidget()
        self.report = AnalyticsView(self.analytics, self.auth, lambda cid: self.clients.repo.get(cid).name)
        self.admin_view = AdminView(self.admin, self.auth)
        for p in (self.board, self.registry, self.report, self.admin_view):
            self.inner.addWidget(p)
        body.addWidget(self.inner)
        h.addWidget(w)
        self.add_page("main", root)

    def show_section(self, key):
        self.goto("main")
        self.state = key
        self.inner.setCurrentWidget({"board": self.board, "registry": self.registry, "analytics": self.report,
                                          "admin": self.admin_view}[key])
        for name, b in self.nav.items():
            b.setChecked(name == key)
        self.search.setVisible(key in ("board", "registry"))
        self.add.setVisible(key in ("board", "registry"))
        self.add.setText("+ Новый клиент" if key == "registry" else "+ Новая сделка")
        self.search.clear()
        if key == "analytics":
            self.report.prepare()
        self.refresh()

    def refresh(self, *_):
        if self.auth.current is None:
            return
        q = self.search.text().strip().casefold()
        if self.state == "board":
            deals = [d for d in self.deals.visible()
                     if q in (d.title + d.id + self.clients.repo.get(d.client_id).name).casefold()]
            flags = {d.id: m for d, m in self.analytics.violations()} if self.auth.current.role == HEAD else {}
            self.board.render(deals, {d.id: self.events.next_contact(d.id) for d in deals}, flags)
        elif self.state == "admin":
            self.admin_view.refresh()
        elif self.state == "registry":
            self.registry.render([c for c in self.clients.repo.select() if q in (c.name + c.unp + c.phone + c.email).casefold()])
        elif self.state == "analytics":
            self.report.refresh()

    def _dialog(self, dlg, after):
        self.dialog = dlg

        def done(*_):
            self.dialog = None
            after()
            dlg.deleteLater()
        dlg.finished.connect(done)
        dlg.open()

    def card(self, dlg, name):
        back = self.state
        self.state = name
        self._dialog(dlg, lambda: self.show_section(back) if not self.finished_session and self.auth.current else None)

    def open_deal(self, key):
        try:
            self.card(DealCard(self, self.deals.access(key)), "deal_card")
        except PermissionError as e:
            QMessageBox.warning(self, "Сделка", str(e))

    def open_client(self, key):
        self.card(ClientCard(self, self.clients.repo.get(key)), "client_card")

    def create(self):
        if self.state == "registry":
            self.card(ClientCard(self), "client_card")
        elif not self.clients.repo.select():
            self.show_section("registry")
            self.create()
        else:
            self.card(DealForm(self), "deal_card")

    def finish(self):
        self.finished_session = True
        if self.dialog:
            self.dialog.reject()
        self.auth.logout()
        self.goto("exit")
        QTimer.singleShot(1000, self.close)

    def closeEvent(self, event):
        if self.finished_session:
            event.accept()
        else:
            event.ignore()
            self.finish()
