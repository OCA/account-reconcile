from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import Form, new_test_user, tagged
from odoo.tools import mute_logger

from .common import (
    TestAccountReconciliationCommon,
)


@tagged("post_install", "-at_install")
class TestReconciliationWidget(TestAccountReconciliationCommon):
    @classmethod
    def _setup_context(cls):
        return {**cls.env.context, "_test_account_reconcile_oca": True}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.acc_bank_stmt_model = cls.env["account.bank.statement"]
        cls.acc_bank_stmt_line_model = cls.env["account.bank.statement.line"]
        cls.bank_journal_usd.suspense_account_id = (
            cls.env.company.account_journal_suspense_account_id
        )
        cls.bank_journal_euro.suspense_account_id = (
            cls.env.company.account_journal_suspense_account_id
        )
        cls.current_assets_account = (
            cls.env["account.account"]
            .search(
                [
                    ("account_type", "=", "asset_current"),
                    ("company_ids", "in", cls.env.company.id),
                ],
                limit=1,
            )
            .copy()
        )
        cls.current_assets_account.reconcile = True
        cls.asset_receivable_account = (
            cls.env["account.account"]
            .search(
                [
                    ("account_type", "=", "asset_receivable"),
                    ("company_ids", "in", cls.env.company.id),
                ],
                limit=1,
            )
            .copy()
        )
        cls.asset_receivable_account.reconcile = True
        cls.equity_account = (
            cls.env["account.account"]
            .search(
                [
                    ("account_type", "=", "equity"),
                    ("company_ids", "in", cls.env.company.id),
                ],
                limit=1,
            )
            .copy()
        )
        cls.non_current_assets_account = (
            cls.env["account.account"]
            .search(
                [
                    ("account_type", "=", "asset_non_current"),
                    ("company_ids", "in", cls.env.company.id),
                ],
                limit=1,
            )
            .copy()
        )
        cls.non_current_assets_account.reconcile = True
        cls.move_1 = cls.env["account.move"].create(
            {
                "line_ids": [
                    Command.create(
                        {
                            "account_id": cls.current_assets_account.id,
                            "name": "DEMO",
                            "credit": 100,
                        }
                    ),
                    Command.create(
                        {
                            "account_id": cls.non_current_assets_account.id,
                            "name": "DEMO",
                            "debit": 100,
                        }
                    ),
                ]
            }
        )
        cls.move_1.action_post()
        cls.move_2 = cls.env["account.move"].create(
            {
                "line_ids": [
                    Command.create(
                        {
                            "account_id": cls.non_current_assets_account.id,
                            "name": "DEMO",
                            "credit": 50,
                        }
                    ),
                    Command.create(
                        {
                            "account_id": cls.equity_account.id,
                            "name": "DEMO",
                            "debit": 50,
                        }
                    ),
                ]
            }
        )
        cls.move_2.action_post()
        cls.move_3 = cls.env["account.move"].create(
            {
                "line_ids": [
                    Command.create(
                        {
                            "account_id": cls.non_current_assets_account.id,
                            "name": "DEMO",
                            "credit": 50,
                        }
                    ),
                    Command.create(
                        {
                            "account_id": cls.equity_account.id,
                            "name": "DEMO",
                            "debit": 50,
                        }
                    ),
                ]
            }
        )
        cls.move_3.action_post()
        cls.user_1 = new_test_user(
            cls.env,
            login="reconcile_user_1",
            groups="account.group_account_user",
            company_id=cls.env.company.id,
        )
        cls.user_2 = new_test_user(
            cls.env,
            login="reconcile_user_2",
            groups="account.group_account_user",
            company_id=cls.env.company.id,
        )

    @mute_logger("odoo.models.unlink")
    def test_reconcile(self):
        account = self.non_current_assets_account
        reconcile_account = self.env["account.account.reconcile"].search(
            [("account_id", "=", account.id)]
        )
        self.assertTrue(reconcile_account)
        with Form(reconcile_account) as f:
            f.add_account_move_line_id = self.move_1.line_ids.filtered(
                lambda r: r.account_id == account
            )
            f.add_account_move_line_id = self.move_2.line_ids.filtered(
                lambda r: r.account_id == account
            )
        reconcile_account.reconcile()
        reconcile_account = self.env["account.account.reconcile"].search(
            [("account_id", "=", account.id)]
        )
        self.assertTrue(reconcile_account)
        with Form(reconcile_account) as f:
            f.add_account_move_line_id = self.move_1.line_ids.filtered(
                lambda r: r.account_id == account
            )
            f.add_account_move_line_id = self.move_3.line_ids.filtered(
                lambda r: r.account_id == account
            )
        reconcile_account.reconcile()
        reconcile_account = self.env["account.account.reconcile"].search(
            [("account_id", "=", account.id)]
        )
        self.assertFalse(reconcile_account)

    def test_clean_reconcile(self):
        account = self.non_current_assets_account
        reconcile_account = self.env["account.account.reconcile"].search(
            [("account_id", "=", account.id)]
        )
        self.assertTrue(reconcile_account)
        with Form(reconcile_account) as f:
            f.add_account_move_line_id = self.move_1.line_ids.filtered(
                lambda r: r.account_id == account
            )
            f.add_account_move_line_id = self.move_2.line_ids.filtered(
                lambda r: r.account_id == account
            )
        self.assertTrue(reconcile_account.reconcile_data_info.get("counterparts"))
        reconcile_account.clean_reconcile()
        self.assertFalse(reconcile_account.reconcile_data_info.get("counterparts"))

    def test_cannot_reconcile(self):
        """
        There is not enough records to reconcile for this account
        """
        reconcile_account = self.env["account.account.reconcile"].search(
            [("account_id", "=", self.current_assets_account.id)]
        )
        self.assertFalse(reconcile_account)

    def test_cannot_reconcile_different_partners(self):
        """
        We can only reconcile lines with the same account and partner.
        """
        reconcile_account = self.env["account.account.reconcile"].search(
            [
                ("account_id", "=", self.asset_receivable_account.id),
            ]
        )
        self.assertFalse(reconcile_account)
        move_1 = self.env["account.move"].create(
            {
                "line_ids": [
                    Command.create(
                        {
                            "account_id": self.current_assets_account.id,
                            "name": "DEMO",
                            "credit": 100,
                        }
                    ),
                    Command.create(
                        {
                            "account_id": self.asset_receivable_account.id,
                            "partner_id": self.env.user.partner_id.id,
                            "name": "DEMO",
                            "debit": 100,
                        }
                    ),
                ]
            }
        )
        move_1.action_post()
        self.env.flush_all()
        move_2 = self.env["account.move"].create(
            {
                "line_ids": [
                    Command.create(
                        {
                            "account_id": self.current_assets_account.id,
                            "name": "DEMO",
                            "debit": 100,
                        }
                    ),
                    Command.create(
                        {
                            "account_id": self.asset_receivable_account.id,
                            "partner_id": self.env.company.partner_id.id,
                            "name": "DEMO",
                            "credit": 100,
                        }
                    ),
                ]
            }
        )
        move_2.action_post()
        self.env.flush_all()
        reconcile_account = self.env["account.account.reconcile"].search(
            [
                ("account_id", "=", self.asset_receivable_account.id),
            ]
        )
        self.assertFalse(reconcile_account)

        move_3 = self.env["account.move"].create(
            {
                "line_ids": [
                    Command.create(
                        {
                            "account_id": self.current_assets_account.id,
                            "name": "DEMO",
                            "debit": 100,
                        }
                    ),
                    Command.create(
                        {
                            "account_id": self.asset_receivable_account.id,
                            "partner_id": self.env.user.partner_id.id,
                            "name": "DEMO",
                            "credit": 100,
                        }
                    ),
                ]
            }
        )
        move_3.action_post()
        self.env.flush_all()
        reconcile_account = self.env["account.account.reconcile"].search(
            [
                ("account_id", "=", self.asset_receivable_account.id),
            ]
        )
        self.assertTrue(reconcile_account)
        self.assertEqual(reconcile_account.partner_id, self.env.user.partner_id)

    def test_reconcile_manually_button_01(self):
        """
        Check that there is result when the line have sense
        """
        lines = (self.move_1 | self.move_2).line_ids.filtered(
            lambda r: r.account_id == self.non_current_assets_account
        )
        self.assertEqual(2, len(lines))
        action = lines[0].action_reconcile_manually()
        result = (
            self.env[action["res_model"]]
            .with_context(**action.get("context", {}))
            .search(action["domain"])
        )
        self.assertTrue(result)

    def test_reconcile_manually_button_02(self):
        """
        Check that there is no result when the lines have sense
        """
        self.equity_account.reconcile = True
        lines = (self.move_2 | self.move_3).line_ids.filtered(
            lambda r: r.account_id == self.equity_account
        )
        self.assertEqual(2, len(lines))
        action = lines[0].action_reconcile_manually()
        result = (
            self.env[action["res_model"]]
            .with_context(**action.get("context", {}))
            .search(action["domain"])
        )
        self.assertFalse(result)

    def test_reconcile_data_per_user(self):
        """Each user keeps their own draft of the same reconciliation"""
        account = self.non_current_assets_account
        reconcile_account = (
            self.env["account.account.reconcile"]
            .with_user(self.user_1)
            .search([("account_id", "=", account.id)])
        )
        with Form(reconcile_account) as f:
            f.add_account_move_line_id = self.move_1.line_ids.filtered(
                lambda r: r.account_id == account
            )
        # The compute does not depend on the uid, so drop the cached value
        reconcile_account.invalidate_recordset(["reconcile_data_info"])
        reconcile_account_2 = reconcile_account.with_user(self.user_2)
        self.assertFalse(reconcile_account_2.reconcile_data_info.get("counterparts"))
        reconcile_account.invalidate_recordset(["reconcile_data_info"])
        self.assertTrue(reconcile_account.reconcile_data_info.get("counterparts"))

    def test_reconcile_data_other_user_access(self):
        """A user cannot access the reconcile data of another user"""
        data_model = self.env["account.account.reconcile.data"]
        data_1 = data_model.with_user(self.user_1).create(
            {
                "reconcile_id": 1,
                "user_id": self.user_1.id,
                "data": {"data": [], "counterparts": []},
            }
        )
        data_model_2 = data_model.with_user(self.user_2)
        self.assertFalse(data_model_2.search([("id", "=", data_1.id)]))
        data_1_2 = data_1.with_user(self.user_2)
        with self.assertRaises(AccessError):
            data_1_2.read(["data"])
        with self.assertRaises(AccessError):
            data_1_2.write({"data": {"data": [], "counterparts": [1]}})
        with self.assertRaises(AccessError):
            data_1_2.unlink()
        with self.assertRaises(AccessError):
            data_model_2.create({"reconcile_id": 1, "user_id": self.user_1.id})
