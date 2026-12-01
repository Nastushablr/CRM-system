from datetime import date, timedelta
from model import HEAD, ADMIN, MANAGER, STAGES
from controllers import (AuthController, DealController, ClientController,
                         CommunicationController, AnalyticsController, AdminController)
from storage import DealRepository, ClientRepository, CommunicationRepository


class ControllerFactory:
    def __init__(self, auth):
        self.auth = auth

    def create_client_controller(self, repos):
        return ClientController(self.auth, repos["clients"], repos["deals"], repos["events"])

    def create_deal_controller(self, repos):
        return DealController(self.auth, repos["deals"], repos["clients"])

    def create_communication_controller(self, repos, deals):
        return CommunicationController(self.auth, repos["events"], repos["clients"], deals)

    def create_analytics_controller(self, repos):
        return AnalyticsController(self.auth, repos["deals"], repos["events"])

    def create_admin_controller(self, db):
        return AdminController(self.auth, db)


class DependencyContainer:
    def __init__(self): self._registry = {}
    def register(self, interface, implementation): self._registry[interface] = implementation
    def resolve(self, interface): return self._registry[interface]


class SystemConfigurator:
    def __init__(self, db):
        self.db, self.container = db, None

    def configure_dependencies(self, container):
        self.container = container

    def create_repositories(self):
        return {"clients": ClientRepository(self.db), "deals": DealRepository(self.db),
                "events": CommunicationRepository(self.db)}

    def create_controllers(self, repos):
        auth = AuthController(self.db)
        f = ControllerFactory(auth)
        deals = f.create_deal_controller(repos)
        return {"auth": auth, "clients": f.create_client_controller(repos), "deals": deals,
                "events": f.create_communication_controller(repos, deals),
                "analytics": f.create_analytics_controller(repos), "admin": f.create_admin_controller(self.db)}

    def wire_components(self):
        repos = self.create_repositories()
        controllers = self.create_controllers(repos)
        for obj in (*repos.values(), *controllers.values()):
            self.container.register(type(obj), obj)
        return controllers


def seed_demo_data(c):
    auth, clients, deals, events = c["auth"], c["clients"], c["deals"], c["events"]
    if auth.db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        return
    auth.add_user("admin_01", "Системный администратор", ADMIN, "Demo2026!")  # first account may be created without login
    auth.login("admin_01", "Demo2026!")
    auth.add_user("manager_01", "Менеджер Иван Петров", MANAGER, "Demo2026!")
    auth.add_user("manager_02", "Менеджер Анна Сидорова", MANAGER, "Demo2026!")
    auth.add_user("head_01", "Руководитель отдела", HEAD, "Demo2026!")
    auth.login("manager_01", "Demo2026!")
    clients.store("ООО «Вектор»", "192384575", "+375291112233", "", "", "active")
    c2 = clients.store("ЗАО «Альфа»", "485739222", "+375335554411", "", "", "in_progress")
    d = deals.create(c2.id, "Консультация ЗАО «Альфа»", "12500", date.today().isoformat())
    deals.move(d.id, STAGES[1])
    events.record(c2.id, d.id, "call", "Первичный разговор, обсудили объём консультации.",
                  (date.today() + timedelta(days=3)).isoformat())
    auth.logout()
