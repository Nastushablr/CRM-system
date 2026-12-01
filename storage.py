import sqlite3
from abc import ABC, abstractmethod
from dataclasses import astuple, fields
from model import Client, Deal, Communication

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,name TEXT NOT NULL,role TEXT NOT NULL,
 salt BLOB NOT NULL,digest BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS clients(id TEXT PRIMARY KEY,name TEXT NOT NULL,unp TEXT UNIQUE,
 phone TEXT, email TEXT COLLATE NOCASE,contact TEXT,category TEXT,last_contact TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS tel ON clients(phone) WHERE phone<>'';
CREATE UNIQUE INDEX IF NOT EXISTS mail ON clients(email) WHERE email<>'';
CREATE TABLE IF NOT EXISTS deals(id TEXT PRIMARY KEY,client_id TEXT NOT NULL REFERENCES clients,
 title TEXT,budget INTEGER CHECK(budget>=0),due TEXT,owner TEXT REFERENCES users,stage TEXT,
 created TEXT,closed TEXT);
CREATE TABLE IF NOT EXISTS communications(id TEXT PRIMARY KEY,client_id TEXT NOT NULL REFERENCES clients,
 deal_id TEXT REFERENCES deals,author TEXT NOT NULL REFERENCES users,kind TEXT,result TEXT,happened TEXT,follow_up TEXT);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,at TEXT DEFAULT CURRENT_TIMESTAMP,
 actor TEXT,action TEXT,object_id TEXT);
CREATE INDEX IF NOT EXISTS history ON communications(client_id,happened);
"""


class IRepository(ABC):
    @abstractmethod
    def get(self, key): ...

    @abstractmethod
    def save(self, obj): ...

    @abstractmethod
    def delete(self, key): ...


class Repository(IRepository):
    entity = table = None

    def __init__(self, db):
        self.db = db

    def get(self, key):
        rows = self.select("id=?", (key,))
        if not rows:
            raise ValueError("Запись не найдена.")
        return rows[0]

    def select(self, condition="1", params=()):
        return [self.entity(*r) for r in self.db.execute(
            f"SELECT * FROM {self.table} WHERE {condition} ORDER BY rowid", params)]

    def save(self, obj):
        names = [f.name for f in fields(self.entity)]
        updates = ",".join(f"{n}=excluded.{n}" for n in names[1:])
        self.db.execute(f"INSERT INTO {self.table} ({','.join(names)}) VALUES "
                        f"({','.join('?' for _ in names)}) ON CONFLICT(id) DO UPDATE SET {updates}", astuple(obj))

    def delete(self, key):
        self.db.execute(f"DELETE FROM {self.table} WHERE id=?", (key,))


class ClientRepository(Repository):
    entity, table = Client, "clients"

    def find_by_unp(self, unp):
        return next(iter(self.select("unp=?", (unp,))), None)


class DealRepository(Repository):
    entity, table = Deal, "deals"

    def by_manager(self, owner):
        return self.select("owner=?", (owner,))


class CommunicationRepository(Repository):
    entity, table = Communication, "communications"

    def history(self, client_id):
        return sorted(self.select("client_id=?", (client_id,)), key=lambda c: c.happened, reverse=True)


def open_database(path):
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    return db
