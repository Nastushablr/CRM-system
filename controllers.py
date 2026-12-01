import hashlib, hmac, os, re, sqlite3
from pathlib import Path
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from uuid import uuid4
from model import (Administrator, SalesManager, DepartmentHead, MANAGER, HEAD, ADMIN, STAGES, OPEN_STAGES,
                   WON, LOST, KINDS, CATEGORIES, Client, Deal, Communication, SummaryReport)


def new_id():
    return uuid4().hex


def parse_day(value):
    try:
        return date.fromisoformat(value).isoformat()
    except (ValueError, TypeError):
        raise ValueError("Введите дату в формате ГГГГ-ММ-ДД.") from None


def parse_money(value):
    try:
        n = Decimal(str(value).strip().replace(",", "."))
        if not n.is_finite() or not 0 <= n <= 10**12 or n != n.quantize(Decimal(".01")):
            raise ValueError
        return int(n * 100)
    except (ValueError, InvalidOperation):
        raise ValueError("Введите неотрицательную сумму до 1 трлн с точностью до копеек.") from None


def hash_password(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 400000)


class AuthController:
    def __init__(self, db):
        self.db, self.current = db, None

    def require(self, *roles):
        if not self.current or (roles and self.current.role not in roles):
            raise PermissionError("Для этой операции недостаточно прав.")
        return self.current

    def audit(self, action, obj):
        self.db.execute("INSERT INTO audit(actor,action,object_id) VALUES(?,?,?)",
                        (self.require().id, action, obj))

    def add_user(self, login, name, role, password):
        login, name = login.strip().lower(), name.strip()
        first = not self.db.execute("SELECT 1 FROM users LIMIT 1").fetchone()
        if not first or role != ADMIN:
            self.require(ADMIN)
        if not login or not name or role not in (ADMIN, MANAGER, HEAD) or len(password) < 8:
            raise ValueError("Нужны логин, имя, роль и пароль не короче 8 символов.")
        if self.db.execute("SELECT 1 FROM users WHERE id=?", (login,)).fetchone():
            raise ValueError("Такой логин уже занят.")
        salt = os.urandom(16)
        digest = hash_password(password, salt)
        with self.db:
            self.db.execute("INSERT INTO users VALUES(?,?,?,?,?)", (login, name, role, salt, digest))
            self.db.execute("INSERT INTO audit(actor,action,object_id) VALUES(?,?,?)",
                            (login if first else self.current.id, "user_created", login))

    def register(self, login, name, role, password, confirm):
        login, name = login.strip().lower(), name.strip()
        if role != MANAGER:
            raise ValueError("Самостоятельно можно зарегистрироваться только как менеджер. "
                             "Остальные учётные записи создаёт системный администратор.")
        if not name:
            raise ValueError("Укажите имя и фамилию.")
        if not re.fullmatch(r"[a-z0-9_.-]{3,32}", login):
            raise ValueError("Логин: 3–32 символа, латиница, цифры, _ . -")
        if len(password) < 8:
            raise ValueError("Пароль не короче 8 символов.")
        if password != confirm:
            raise ValueError("Пароли не совпадают.")
        if self.db.execute("SELECT 1 FROM users WHERE id=?", (login,)).fetchone():
            raise ValueError("Такой логин уже занят.")
        salt = os.urandom(16)
        digest = hash_password(password, salt)
        with self.db:
            self.db.execute("INSERT INTO users VALUES(?,?,?,?,?)", (login, name, role, salt, digest))
            self.db.execute("INSERT INTO audit(actor,action,object_id) VALUES(?,?,?)",
                            (login, "user_registered", login))

    def login(self, login, password):
        self.current = None
        row = self.db.execute("SELECT * FROM users WHERE id=?", (login.strip().lower(),)).fetchone()
        if not row or not hmac.compare_digest(row[4], hash_password(password, row[3])):
            raise ValueError("Неверный логин или пароль.")
        cls = {MANAGER: SalesManager, HEAD: DepartmentHead}.get(row[2], Administrator)
        self.current = cls(*row[:3])
        with self.db:
            self.audit("login", self.current.id)
        return self.current

    def logout(self):
        self.current = None

    def managers(self):
        """List of (login, display name) for all sales managers."""
        return self.db.execute("SELECT id,name FROM users WHERE role=? ORDER BY name", (MANAGER,)).fetchall()

    def names(self):
        """Mapping login -> display name, for showing authors and owners."""
        return dict(self.db.execute("SELECT id,name FROM users").fetchall())


class AdminController:
    """System administrator: accounts and roles, action journal, backups, integrity check."""

    def __init__(self, auth, db):
        self.auth, self.db = auth, db

    @property
    def backup_dir(self):
        main = next((r[2] for r in self.db.execute("PRAGMA database_list") if r[1] == "main"), "")
        return (Path(main).parent if main else Path.cwd()) / "backups"

    def users(self):
        self.auth.require(ADMIN)
        return self.db.execute("SELECT id,name,role FROM users ORDER BY role,name").fetchall()

    def create_user(self, login, name, role, password):
        self.auth.require(ADMIN)
        self.auth.add_user(login, name, role, password)

    def change_role(self, login, role):
        me = self.auth.require(ADMIN)
        row = self.db.execute("SELECT role FROM users WHERE id=?", (login,)).fetchone()
        if not row:
            raise ValueError("Пользователь не найден.")
        if role not in (ADMIN, MANAGER, HEAD):
            raise ValueError("Выберите роль из списка.")
        if login == me.id:
            raise ValueError("Нельзя изменить роль собственной учётной записи.")
        if row[0] == MANAGER and role != MANAGER and self.db.execute(
                "SELECT 1 FROM deals WHERE owner=? LIMIT 1", (login,)).fetchone():
            raise ValueError("За менеджером закреплены сделки. Сначала переназначьте их.")
        with self.db:
            self.db.execute("UPDATE users SET role=? WHERE id=?", (role, login))
            self.auth.audit("role_changed:" + role, login)

    def reset_password(self, login, password):
        self.auth.require(ADMIN)
        if len(password) < 8:
            raise ValueError("Пароль не короче 8 символов.")
        if not self.db.execute("SELECT 1 FROM users WHERE id=?", (login,)).fetchone():
            raise ValueError("Пользователь не найден.")
        salt = os.urandom(16)
        with self.db:
            self.db.execute("UPDATE users SET salt=?,digest=? WHERE id=?", (salt, hash_password(password, salt), login))
            self.auth.audit("password_reset", login)

    def audit_log(self, query="", limit=500):
        self.auth.require(ADMIN)
        like = f"%{query.strip()}%"
        return self.db.execute(
            "SELECT at,actor,action,object_id FROM audit WHERE actor LIKE ? OR action LIKE ? OR object_id LIKE ? "
            "ORDER BY id DESC LIMIT ?", (like, like, like, limit)).fetchall()

    def backup(self):
        """Consistent copy of the whole database next to it (sqlite online backup)."""
        self.auth.require(ADMIN)
        folder = self.backup_dir
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest, n = folder / f"crm_{stamp}.sqlite3", 1
        while dest.exists():
            dest, n = folder / f"crm_{stamp}_{n}.sqlite3", n + 1
        self.db.commit()
        target = sqlite3.connect(dest)
        try:
            self.db.backup(target)
        finally:
            target.close()
        with self.db:
            self.auth.audit("backup_created", dest.name)
        return dest

    def backups(self):
        self.auth.require(ADMIN)
        if not self.backup_dir.exists():
            return []
        files = sorted(self.backup_dir.glob("crm_*.sqlite3"), key=lambda p: p.name, reverse=True)
        return [(p.name, p.stat().st_size, datetime.fromtimestamp(p.stat().st_mtime)) for p in files]

    def check_integrity(self):
        """Returns (ok, message) after integrity and foreign-key checks."""
        self.auth.require(ADMIN)
        problems = [r[0] for r in self.db.execute("PRAGMA integrity_check") if r[0] != "ok"]
        broken = self.db.execute("PRAGMA foreign_key_check").fetchall()
        with self.db:
            self.auth.audit("integrity_checked", "ok" if not problems and not broken else "failed")
        if problems or broken:
            return False, "; ".join(problems) or f"Нарушены связи между записями: {len(broken)}."
        return True, "Целостность базы данных подтверждена."


class Observable:
    def subscribe(self, listener):
        self.__dict__.setdefault("_listeners", []).append(listener)

    def notify(self):
        for fn in self.__dict__.get("_listeners", ()):
            fn()


class ClientController(Observable):
    def __init__(self, auth, repo, deals=None, events=None):
        self.auth, self.repo, self.deals, self.events = auth, repo, deals, events

    def is_phone_unique(self, phone):
        return not self.repo.select("phone=?", (re.sub(r"\D", "", phone),))

    def store(self, name, unp, phone, email, contact="", category="active", client_id=None):
        self.auth.require(MANAGER, HEAD)
        name, unp, email = name.strip(), unp.strip(), email.strip().lower()
        if phone.strip() and not re.fullmatch(r"\+?[\d ()-]+", phone.strip()):
            raise ValueError("Проверьте формат телефона.")
        phone = re.sub(r"\D", "", phone)
        if category not in CATEGORIES:
            raise ValueError("Выберите статус из списка.")
        if not name or not re.fullmatch(r"[0-9]{9}", unp) or not (phone or email):
            raise ValueError("Укажите название, УНП из 9 цифр и телефон или email.")
        if (phone and not 7 <= len(phone) <= 15) or (email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)):
            raise ValueError("Проверьте телефон и email.")
        old = self.repo.get(client_id) if client_id else None
        c = Client(client_id or new_id(), name, unp, phone, email, contact.strip(), category,
                   old.last_contact if old else "")
        try:
            with self.repo.db:
                self.repo.save(c)
                self.auth.audit("client_saved", c.id)
        except sqlite3.IntegrityError:
            raise ValueError("Клиент с таким УНП, телефоном или email уже есть.") from None
        self.notify()
        return c

    def dependents(self, client_id):
        """(number of deals, number of contacts) that belong to the client."""
        return (len(self.deals.select("client_id=?", (client_id,))),
                len(self.events.select("client_id=?", (client_id,))))

    def delete(self, client_id):
        """Head: removes the client together with its deals and contacts.
        Manager: only a client without any deals or contacts (a mistaken entry)."""
        u = self.auth.require(MANAGER, HEAD)
        self.repo.get(client_id)
        deals, contacts = self.dependents(client_id)
        if u.role == MANAGER and (deals or contacts):
            raise ValueError("У клиента есть сделки или контакты. Удалить такого клиента может только руководитель.")
        with self.repo.db:
            self.repo.db.execute("DELETE FROM communications WHERE client_id=?", (client_id,))
            self.repo.db.execute("DELETE FROM deals WHERE client_id=?", (client_id,))
            self.repo.delete(client_id)
            self.auth.audit(f"client_deleted:{deals}:{contacts}", client_id)
        self.notify()


class DealController(Observable):
    def __init__(self, auth, repo, clients):
        self.auth, self.repo, self.clients = auth, repo, clients

    def visible(self):
        u = self.auth.require(MANAGER, HEAD)
        return self.repo.by_manager(u.id) if u.role == MANAGER else self.repo.select()

    def access(self, deal_id):
        u = self.auth.require(MANAGER, HEAD)
        d = self.repo.get(deal_id)
        if u.role == MANAGER and d.owner != u.id:
            raise PermissionError("Сделка закреплена не за вами.")
        return d

    def _check_manager(self, login):
        if not self.repo.db.execute("SELECT 1 FROM users WHERE id=? AND role=?", (login, MANAGER)).fetchone():
            raise ValueError("Выберите менеджера из списка.")

    def create(self, client_id, title, amount, due, owner=None):
        u = self.auth.require(MANAGER, HEAD)
        self.clients.get(client_id)
        if not title.strip():
            raise ValueError("Укажите продукт или услугу.")
        owner = u.id if u.role == MANAGER else owner
        self._check_manager(owner)
        d = Deal(new_id(), client_id, title.strip(), parse_money(amount), parse_day(due), owner,
                 STAGES[0], date.today().isoformat())
        return self.save_deal(d, "deal_created")

    def update(self, deal_id, client_id, title, amount, due):
        d = self.access(deal_id)
        if d.closed:
            raise ValueError("Закрытую сделку нельзя изменить.")
        self.clients.get(client_id)
        if not title.strip():
            raise ValueError("Укажите продукт или услугу.")
        return self.save_deal(replace(d, client_id=client_id, title=title.strip(),
                                      budget=parse_money(amount), due=parse_day(due)), "deal_updated")

    def save_deal(self, d, action):
        with self.repo.db:
            self.repo.save(d)
            self.auth.audit(action, d.id)
        self.notify()
        return d

    def assign(self, deal_id, owner):
        self.auth.require(HEAD)
        d = self.access(deal_id)
        if d.closed:
            raise ValueError("Сделка уже закрыта.")
        self._check_manager(owner)
        return self.save_deal(replace(d, owner=owner), "deal_assigned:" + owner)

    def allowed_stages(self, deal):
        """Previous stages, the next stage and loss. Only the head may move a deal to a final status."""
        u = self.auth.require(MANAGER, HEAD)
        if deal.closed or deal.stage not in OPEN_STAGES:
            return []
        i = STAGES.index(deal.stage)
        stages = [*STAGES[:i], STAGES[i + 1], LOST]
        return [s for s in dict.fromkeys(stages) if u.role == HEAD or s not in (WON, LOST)]

    def move(self, deal_id, stage):
        d = self.access(deal_id)
        if stage in (WON, LOST) and self.auth.require(MANAGER, HEAD).role != HEAD:
            raise ValueError("Перевод сделки в финальный статус утверждает только руководитель.")
        if stage not in self.allowed_stages(d):
            raise ValueError("Такой переход недоступен: этап нельзя пропустить.")
        closed = date.today().isoformat() if stage in (WON, LOST) else ""
        return self.save_deal(replace(d, stage=stage, closed=closed), "stage:" + stage)

    def delete(self, deal_id):
        """Head deletes any deal; a manager only his own open deal. Contacts stay in the client history."""
        u = self.auth.require(MANAGER, HEAD)
        d = self.access(deal_id)
        if d.closed and u.role != HEAD:
            raise ValueError("Закрытую сделку может удалить только руководитель.")
        with self.repo.db:
            self.repo.db.execute("UPDATE communications SET deal_id=NULL WHERE deal_id=?", (deal_id,))
            self.repo.delete(deal_id)
            self.auth.audit("deal_deleted", deal_id)
        self.notify()


class CommunicationController(Observable):
    def __init__(self, auth, repo, clients, deals):
        self.auth, self.repo, self.clients, self.deals = auth, repo, clients, deals

    def record(self, client_id, deal_id, kind, result, follow_up=""):
        u = self.auth.require(MANAGER, HEAD)
        c = self.clients.get(client_id)
        if deal_id and self.deals.access(deal_id).client_id != client_id:
            raise ValueError("Эта сделка относится к другому клиенту.")
        if kind not in KINDS or not result.strip():
            raise ValueError("Укажите тип и результат контакта.")
        follow_up = parse_day(follow_up) if follow_up else ""
        if follow_up and follow_up < date.today().isoformat():
            raise ValueError("Дата следующего взаимодействия не может быть в прошлом.")
        when = datetime.now().isoformat(timespec="microseconds")
        event = Communication(new_id(), c.id, deal_id, u.id, kind, result.strip(), when, follow_up)
        with self.repo.db:
            self.repo.save(event)
            self.clients.save(replace(c, last_contact=when))
            self.auth.audit("contact:" + kind, event.id)
        self.notify()
        return event

    def for_client(self, client_id):
        """Whole contact history of the client, newest first."""
        self.auth.require(MANAGER, HEAD)
        return self.repo.history(client_id)

    def for_deal(self, deal_id):
        """Contact history of one deal, newest first."""
        self.deals.access(deal_id)
        return sorted(self.repo.select("deal_id=?", (deal_id,)), key=lambda e: e.happened, reverse=True)

    def next_contact(self, deal_id):
        """Planned date of the next interaction, taken from the latest contact ('' if none)."""
        items = self.for_deal(deal_id)
        return items[0].follow_up if items else ""


class AnalyticsController:
    def __init__(self, auth, deals, events):
        self.auth, self.deals, self.events = auth, deals, events

    def report(self, start, end, owner=None):
        u = self.auth.require(HEAD, MANAGER)
        if u.role == MANAGER:
            owner = u.id
        start, end = parse_day(start), parse_day(end)
        if start > end:
            raise ValueError("Начало периода позже окончания.")
        rows = self.deals.by_manager(owner) if owner else self.deals.select()
        created = [d for d in rows if start <= d.created <= end]
        closed = [d for d in rows if start <= d.closed <= end]
        won = [d for d in closed if d.stage == WON]
        revenue = sum(d.budget for d in won)
        acts = sum(start <= e.happened[:10] <= end and (not owner or e.author == owner)
                   for e in self.events.select())
        return SummaryReport(len(created), len(won), len(closed) - len(won), revenue, acts,
                             100 * len(won) / len(closed) if closed else 0,
                             revenue / len(won) if won else 0,
                             {s: sum(d.stage == s for d in created) for s in STAGES}, new_id())

    def violations(self):
        """Head only: regulation breaches of open deals as a list of (deal, [messages])."""
        self.auth.require(HEAD)
        today = date.today().isoformat()
        result = []
        for d in self.deals.select():
            if d.closed:
                continue
            found = []
            if not d.owner:
                found.append("Сделка не распределена между менеджерами.")
            if d.due < today:
                found.append("Просрочена плановая дата закрытия.")
            contacts = sorted(self.events.select("deal_id=?", (d.id,)), key=lambda e: e.happened)
            if not contacts:
                if d.created < today:
                    found.append("Нет зафиксированных контактов с клиентом.")
            elif not contacts[-1].follow_up:
                found.append("Не назначена дата следующего взаимодействия.")
            elif contacts[-1].follow_up < today:
                found.append("Просрочено следующее взаимодействие.")
            if found:
                result.append((d, found))
        return result
