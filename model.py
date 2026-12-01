from dataclasses import dataclass
from abc import ABC, abstractmethod

STAGES = ("new", "qualification", "proposal", "contract", "won", "lost")
OPEN_STAGES, WON, LOST = STAGES[:4], "won", "lost"
KINDS = ("call", "meeting", "email", "note")
CATEGORIES = ("active", "in_progress", "prospect", "inactive")
MANAGER, HEAD, ADMIN = "manager", "head", "admin"
ROLES = (MANAGER, HEAD, ADMIN)


@dataclass(frozen=True)
class User(ABC):
    id: str
    name: str
    role: str

    @property
    @abstractmethod
    def kind(self): ...


class SalesManager(User):
    kind = MANAGER


class DepartmentHead(User):
    kind = HEAD


class Administrator(User):
    kind = ADMIN


@dataclass(frozen=True)
class Client:
    id: str
    name: str
    unp: str
    phone: str
    email: str
    contact: str
    category: str
    last_contact: str = ""


@dataclass(frozen=True)
class Deal:
    id: str
    client_id: str
    title: str
    budget: int
    due: str
    owner: str | None
    stage: str
    created: str
    closed: str = ""


@dataclass(frozen=True)
class Communication:
    id: str
    client_id: str
    deal_id: str | None
    author: str
    kind: str
    result: str
    happened: str
    follow_up: str


@dataclass(frozen=True)
class SummaryReport:
    created: int
    won: int
    lost: int
    revenue: int
    activities: int
    conversion: float
    average: float
    funnel: dict
    report_id: str = ""
    report_type: str = "conversion"
