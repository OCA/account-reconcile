# © 2014-2016 Camptocamp SA (Damien Crier)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

import odoo.tests
from odoo import exceptions, fields
from odoo.fields import Command

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@odoo.tests.tagged("post_install", "-at_install")
class TestReconcile(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.rec_history_obj = cls.env["mass.reconcile.history"]
        cls.mass_rec_obj = cls.env["account.mass.reconcile"]
        cls.mass_rec_method_obj = cls.env["account.mass.reconcile.method"]

        cls.sale_journal = cls.company_data["default_journal_sale"]
        cls.mass_rec = cls.mass_rec_obj.create(
            {
                "name": "Sale Account",
                "account_id": cls.sale_journal.default_account_id.id,
                "company_id": cls.sale_journal.company_id.id,
            }
        )
        cls.mass_rec_method = cls.mass_rec_method_obj.create(
            {
                "name": "mass.reconcile.simple.name",
                "sequence": "10",
                "task_id": cls.mass_rec.id,
            }
        )
        cls.mass_rec_no_history = cls.mass_rec_obj.create(
            {"name": "AER3", "account_id": cls.sale_journal.default_account_id.id}
        )
        cls.rec_history = cls.rec_history_obj.create(
            {"mass_reconcile_id": cls.mass_rec.id, "date": fields.Datetime.now()}
        )

    def test_last_history(self):
        mass_rec_last_hist = self.mass_rec.last_history
        self.assertEqual(self.rec_history, mass_rec_last_hist)

    def test_last_history_empty(self):
        mass_rec_last_hist = self.mass_rec_no_history.last_history.id
        self.assertEqual(False, mass_rec_last_hist)

    def test_last_history_full_no_history(self):
        with self.assertRaises(exceptions.UserError):
            self.mass_rec_no_history.last_history_reconcile()

    def test_open_unreconcile(self):
        res = self.mass_rec.open_unreconcile()
        self.assertEqual([("id", "in", [])], res.get("domain", []))

    def test_prepare_run_transient(self):
        res = self.mass_rec._prepare_run_transient(self.mass_rec_method)
        self.assertEqual(
            self.sale_journal.default_account_id.id, res.get("account_id", 0)
        )

    def test_open_full_empty(self):
        res = self.rec_history._open_move_lines()
        self.assertEqual([("id", "in", [])], res.get("domain", []))

    def test_open_full_empty_from_method(self):
        res = self.rec_history.open_reconcile()
        self.assertEqual([("id", "in", [])], res.get("domain", []))

    def test_mass_reconcile_company_access(self):
        other_company = self.env["res.company"].create({"name": "Other company"})
        other_account = self.env["account.account"].create(
            {
                "name": "Other company income",
                "code": "990001",
                "account_type": "income",
                "company_ids": [Command.set(other_company.ids)],
            }
        )
        other_rec = self.mass_rec_obj.create(
            {
                "name": "Other company rec",
                "account_id": other_account.id,
                "company_id": other_company.id,
            }
        )
        user = self.env["res.users"].create(
            {
                "name": "Mass reconcile user",
                "login": "mass_reconcile_user",
                "company_id": self.company_data["company"].id,
                "company_ids": [Command.set(self.company_data["company"].ids)],
                "group_ids": [
                    Command.set(
                        [
                            self.env.ref("base.group_user").id,
                            self.env.ref("account.group_account_user").id,
                        ]
                    )
                ],
            }
        )
        user_rec_obj = self.mass_rec_obj.with_user(user)
        self.assertFalse(user_rec_obj.search([("id", "=", other_rec.id)]))
        self.assertIn(self.mass_rec.id, user_rec_obj.search([]).ids)
