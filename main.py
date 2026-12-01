import sys
from pathlib import Path
from PyQt6.QtWidgets import QApplication
from infrastructure import SystemConfigurator, DependencyContainer, seed_demo_data
from storage import open_database
from views import MainWindow


DATA_DIR = Path(__file__).resolve().parent / "data"


class CrmSystem:
    def __init__(self, app, path=None):
        self.app, self.path = app, path
        self.container = DependencyContainer()

    def initialize(self):
        if self.path is None:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            self.path = DATA_DIR / "crm.sqlite3"
        self.db = open_database(self.path)
        self.configurator = SystemConfigurator(self.db)
        self.configurator.configure_dependencies(self.container)
        self.controllers = self.configurator.wire_components()
        seed_demo_data(self.controllers)
        self.window = MainWindow(self.controllers)

    def run(self):
        self.window.show()
        try:
            return self.app.exec()
        finally:
            self.db.close()

    @staticmethod
    def main(args):
        app = QApplication(args)
        app.setApplicationName("OMIS-CRM")
        system = CrmSystem(app)
        system.initialize()
        return system.run()


if __name__ == "__main__":
    sys.exit(CrmSystem.main(sys.argv))
