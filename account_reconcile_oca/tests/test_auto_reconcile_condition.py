# Copyright 2026 KMEE
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo.tests import tagged

from .test_bank_account_reconcile import TestAccountReconciliationCommon


@tagged("post_install", "-at_install")
class TestAutoReconcileCondition(TestAccountReconciliationCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.model = cls.env["account.reconcile.model"].create(
            {
                "name": "Invoice matching",
                "rule_type": "invoice_matching",
                "match_partner": True,
                "auto_reconcile": True,
                "allow_payment_tolerance": True,
                "payment_tolerance_param": 0,
            }
        )

    def setUp(self):
        super().setUp()
        self.invoice = self.create_invoice(
            currency_id=self.currency_euro_id, invoice_amount=100
        )

    def _create_st_line(self, amount, payment_ref="Transfer received"):
        return self.acc_bank_stmt_line_model.create(
            {
                "journal_id": self.bank_journal_euro.id,
                "payment_ref": payment_ref,
                "partner_id": self.invoice.partner_id.id,
                "amount": amount,
                "date": self.invoice.date,
            }
        )

    def _assert_reconciled(self, st_line):
        self.assertTrue(st_line.is_reconciled)
        self.assertEqual(self.invoice.payment_state, "paid")

    def _assert_only_suggested(self, st_line):
        self.assertFalse(st_line.is_reconciled)
        self.assertEqual(self.invoice.payment_state, "not_paid")
        receivable = self.invoice.line_ids.filtered(
            lambda line: line.account_id.account_type == "asset_receivable"
        )
        self.assertIn(
            receivable.id,
            [
                counterpart_id
                for line in st_line.reconcile_data_info["data"]
                for counterpart_id in line.get("counterpart_line_ids", [])
            ],
        )

    def test_any_match(self):
        self.assertEqual(self.model.auto_reconcile_condition, "any")
        self._assert_reconciled(self._create_st_line(150))

    def test_amount_same_amount(self):
        self.model.auto_reconcile_condition = "amount"
        self._assert_reconciled(self._create_st_line(100))

    def test_amount_higher_amount(self):
        self.model.auto_reconcile_condition = "amount"
        self._assert_only_suggested(self._create_st_line(150))

    def test_amount_higher_amount_with_number(self):
        self.model.auto_reconcile_condition = "amount"
        self._assert_reconciled(self._create_st_line(150, self.invoice.name))

    def test_text_without_number(self):
        self.model.auto_reconcile_condition = "text"
        self._assert_only_suggested(self._create_st_line(100))

    def test_text_with_number(self):
        self.model.auto_reconcile_condition = "text"
        self._assert_reconciled(self._create_st_line(100, self.invoice.name))

    def test_reset_condition_on_rule_type_change(self):
        self.model.auto_reconcile_condition = "text"
        self.model.rule_type = "writeoff_suggestion"
        self.model._onchange_rule_type()
        self.assertEqual(self.model.auto_reconcile_condition, "any")
