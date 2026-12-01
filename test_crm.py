import os, tempfile, unittest
from datetime import date, timedelta
from storage import open_database
from infrastructure import SystemConfigurator, DependencyContainer, seed_demo_data

PWD = "Demo2026!"
TODAY = date.today().isoformat()


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.db = open_database(os.path.join(self.dir, "t.sqlite3"))
        cfg = SystemConfigurator(self.db)
        cfg.configure_dependencies(DependencyContainer())
        self.c = cfg.wire_components()
        a = self.c["auth"]
        a.add_user("admin_01", "Admin", "admin", PWD)
        a.login("admin_01", PWD)
        for login, role in (("manager_01", "manager"), ("manager_02", "manager"), ("head_01", "head")):
            a.add_user(login, login, role, PWD)
        a.login("manager_01", PWD)
        self.c["clients"].store("Client A", "192384575", "+375291112233", "", "", "active")
        self.c["clients"].store("Client B", "485739222", "+375335554411", "", "", "in_progress")
        a.logout()

    def new_deal(self, login="manager_01"):
        self.c["auth"].login(login, PWD)
        return self.c["deals"].create(self.c["clients"].repo.select()[0].id, "X", "100", TODAY)

    def test_switch_account_and_bad_password(self):
        a = self.c["auth"]
        a.login("manager_01", PWD); a.logout(); a.login("head_01", PWD)
        self.assertEqual(a.current.role, "head")
        with self.assertRaises(ValueError): a.login("head_01", "wrong")

    def test_self_registration_only_manager(self):
        a = self.c["auth"]
        a.register("new_mgr", "New", "manager", "Password1", "Password1")
        for role in ("head", "admin"):
            with self.assertRaises(ValueError): a.register("x_" + role, "X", role, "Password1", "Password1")

    def test_manager_cannot_approve_final_status(self):
        deal = self.new_deal()
        d = self.c["deals"]
        for stage in ("qualification", "proposal", "contract"):
            deal = d.move(deal.id, stage)
        self.assertEqual(d.allowed_stages(deal), ["new", "qualification", "proposal"])
        for final in ("won", "lost"):
            with self.assertRaises(ValueError): d.move(deal.id, final)
        with self.assertRaises(ValueError): d.move(self.new_deal().id, "lost")

    def test_head_approves_final_status(self):
        deal = self.new_deal()
        for stage in ("qualification", "proposal", "contract"):
            deal = self.c["deals"].move(deal.id, stage)
        self.c["auth"].login("head_01", PWD)
        self.assertEqual(self.c["deals"].move(deal.id, "won").closed, TODAY)

    def test_previous_stages_available_and_no_skipping(self):
        d = self.c["deals"]
        deal = d.move(self.new_deal().id, "qualification")
        deal = d.move(deal.id, "proposal")
        self.assertEqual(d.allowed_stages(deal), ["new", "qualification", "contract"])
        self.assertEqual(d.move(deal.id, "new").stage, "new")
        with self.assertRaises(ValueError): d.move(deal.id, "contract")

    def test_status_must_be_from_list(self):
        self.c["auth"].login("manager_01", PWD)
        with self.assertRaises(ValueError):
            self.c["clients"].store("N", "123456789", "+375291234567", "", "", "anything")

    def test_deal_client_can_change(self):
        cl, d = self.c["clients"], self.c["deals"]
        deal = self.new_deal()
        c2 = cl.repo.select()[1]
        self.assertEqual(d.update(deal.id, c2.id, "X", "100", deal.due).client_id, c2.id)

    def test_head_creates_deal_for_manager(self):
        self.c["auth"].login("head_01", PWD)
        deal = self.c["deals"].create(self.c["clients"].repo.select()[0].id, "Y", "5", TODAY, "manager_02")
        self.assertEqual(deal.owner, "manager_02")

    def test_delete_deal_keeps_contacts(self):
        deal = self.new_deal()
        self.c["events"].record(deal.client_id, deal.id, "call", "talk")
        self.c["deals"].delete(deal.id)
        self.assertEqual(self.c["deals"].repo.select(), [])
        kept = self.c["events"].repo.select()
        self.assertEqual(len(kept), 1)
        self.assertIsNone(kept[0].deal_id)

    def test_manager_cannot_delete_foreign_or_closed_deal(self):
        deal = self.new_deal()
        self.c["auth"].login("manager_02", PWD)
        with self.assertRaises(PermissionError): self.c["deals"].delete(deal.id)
        self.c["auth"].login("head_01", PWD)
        for stage in ("qualification", "proposal", "contract", "lost"):
            deal = self.c["deals"].move(deal.id, stage) if stage != "lost" else self.c["deals"].move(deal.id, "lost")
        self.c["auth"].login("manager_01", PWD)
        with self.assertRaises(ValueError): self.c["deals"].delete(deal.id)
        self.c["auth"].login("head_01", PWD)
        self.c["deals"].delete(deal.id)

    def test_client_delete_rules(self):
        deal = self.new_deal()
        self.c["events"].record(deal.client_id, deal.id, "note", "n")
        cl = self.c["clients"]
        with self.assertRaises(ValueError): cl.delete(deal.client_id)
        self.assertEqual(cl.dependents(deal.client_id), (1, 1))
        empty = cl.repo.select()[1].id
        cl.delete(empty)
        self.c["auth"].login("head_01", PWD)
        cl.delete(deal.client_id)
        self.assertEqual(
            (cl.repo.select(), self.c["deals"].repo.select(), self.c["events"].repo.select()), ([], [], []))

    def test_contact_with_next_date(self):
        deal = self.new_deal()
        nxt = (date.today() + timedelta(days=2)).isoformat()
        self.c["events"].record(deal.client_id, deal.id, "meeting", "agreed terms", nxt)
        self.assertEqual(self.c["events"].next_contact(deal.id), nxt)
        self.assertEqual(len(self.c["events"].for_client(deal.client_id)), 1)
        with self.assertRaises(ValueError):
            self.c["events"].record(deal.client_id, deal.id, "call", "x", (date.today() - timedelta(days=1)).isoformat())
        with self.assertRaises(ValueError): self.c["events"].record(deal.client_id, deal.id, "fax", "x")

    def test_violations_only_for_head(self):
        deal = self.new_deal()
        with self.assertRaises(PermissionError): self.c["analytics"].violations()
        past = (date.today() - timedelta(days=1)).isoformat()
        self.c["deals"].repo.db.execute("UPDATE deals SET due=?,created=? WHERE id=?", (past, past, deal.id))
        self.c["auth"].login("head_01", PWD)
        found = dict((d.id, m) for d, m in self.c["analytics"].violations())
        self.assertEqual(len(found[deal.id]), 2)

    def test_admin_only(self):
        adm = self.c["admin"]
        self.c["auth"].login("head_01", PWD)
        for call in (adm.users, adm.backup, adm.audit_log, adm.check_integrity):
            with self.assertRaises(PermissionError): call()
        self.c["auth"].login("admin_01", PWD)
        with self.assertRaises(PermissionError): self.c["deals"].visible()
        with self.assertRaises(PermissionError): self.c["clients"].store("N", "123456789", "+375291234567", "", "", "active")

    def test_admin_accounts_and_roles(self):
        adm, a = self.c["admin"], self.c["auth"]
        a.login("admin_01", PWD)
        adm.create_user("head_02", "Head 2", "head", "Password1")
        with self.assertRaises(ValueError): adm.create_user("head_02", "Dup", "head", "Password1")
        adm.change_role("head_02", "manager")
        self.assertEqual(dict((u[0], u[2]) for u in adm.users())["head_02"], "manager")
        with self.assertRaises(ValueError): adm.change_role("admin_01", "head")
        a.login("manager_01", PWD)
        self.c["deals"].create(self.c["clients"].repo.select()[0].id, "Z", "1", TODAY)
        a.login("admin_01", PWD)
        with self.assertRaises(ValueError): adm.change_role("manager_01", "head")
        adm.reset_password("manager_02", "NewPassw0rd")
        a.login("manager_02", "NewPassw0rd")

    def test_backup_and_audit_and_integrity(self):
        adm = self.c["admin"]
        self.c["auth"].login("admin_01", PWD)
        path = adm.backup()
        self.assertTrue(path.exists())
        self.assertEqual(path.parent, adm.backup_dir)
        self.assertEqual(path.parent.parent, __import__("pathlib").Path(self.dir))
        import sqlite3
        copy = sqlite3.connect(path)
        self.assertEqual(copy.execute("SELECT COUNT(*) FROM users").fetchone()[0], 4)
        copy.close()
        self.assertEqual(len(adm.backups()), 1)
        self.assertTrue(adm.check_integrity()[0])
        self.assertTrue(any(r[2] == "backup_created" for r in adm.audit_log("backup")))

    def test_seed_creates_admin(self):
        db = open_database(os.path.join(self.dir, "seed.sqlite3"))
        cfg = SystemConfigurator(db)
        cfg.configure_dependencies(DependencyContainer())
        c = cfg.wire_components()
        seed_demo_data(c)
        self.assertEqual(c["auth"].login("admin_01", PWD).role, "admin")
        self.assertEqual(len(c["admin"].users()), 4)


if __name__ == "__main__":
    unittest.main()
