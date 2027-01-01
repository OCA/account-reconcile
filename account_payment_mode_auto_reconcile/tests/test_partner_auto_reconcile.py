# Copyright 2019 Camptocamp SA
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl)
from odoo import Command, fields
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install")
class TestPartnerAutoReconcile(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.payment_mode = cls.env["account.payment.mode"].create(
            {
                "name": "Automatic outstanding credits",
                "bank_account_link": "variable",
                "payment_method_id": cls.env.ref(
                    "account.account_payment_method_manual_in"
                ).id,
                "auto_reconcile_outstanding_credits": True,
            }
        )

    def _invoice(self, amount=100, payment_mode=False, journal=None, refund=False):
        return self.env["account.move"].create(
            {
                "move_type": "out_refund" if refund else "out_invoice",
                "partner_id": self.partner_a.id,
                "invoice_date": fields.Date.today(),
                "journal_id": (journal or self.company_data["default_journal_sale"]).id,
                "payment_mode_id": payment_mode.id if payment_mode else False,
                "invoice_line_ids": [
                    Command.create(
                        {
                            "name": "Service",
                            "account_id": self.company_data[
                                "default_account_revenue"
                            ].id,
                            "quantity": 1,
                            "price_unit": amount,
                            "tax_ids": [Command.clear()],
                        }
                    )
                ],
            }
        )

    def _payment(self, amount=40):
        payment = self.env["account.payment"].create(
            {
                "amount": amount,
                "partner_id": self.partner_a.id,
                "partner_type": "customer",
                "payment_type": "inbound",
                "journal_id": self.company_data["default_journal_bank"].id,
                "payment_method_line_id": self.inbound_payment_method_line.id,
            }
        )
        payment.action_post()
        return payment

    def _partials(self, invoice):
        return invoice.line_ids.matched_debit_ids | invoice.line_ids.matched_credit_ids

    def test_invoice_validate_auto_reconcile(self):
        self._payment()
        invoice = self._invoice(payment_mode=self.payment_mode)
        invoice.action_post()
        self.assertEqual(invoice.amount_residual, 60)
        self.assertTrue(self._partials(invoice).payment_mode_auto_reconcile)

    def test_invoice_change_auto_reconcile(self):
        self._payment()
        invoice = self._invoice()
        invoice.action_post()
        self.assertEqual(invoice.amount_residual, 100)
        invoice.payment_mode_id = self.payment_mode
        self.assertEqual(invoice.amount_residual, 60)
        invoice.payment_mode_id = False
        self.assertEqual(invoice.amount_residual, 100)

    def test_invoice_auto_unreconcile_only_auto_reconcile(self):
        credit = self._invoice(20, refund=True)
        credit.action_post()
        invoice = self._invoice()
        invoice.action_post()
        line = credit.line_ids.filtered(
            lambda line: line.account_type == "asset_receivable"
        )
        invoice.js_assign_outstanding_line(line.id)
        self._payment()
        invoice.payment_mode_id = self.payment_mode
        self.assertEqual(invoice.amount_residual, 40)
        invoice.payment_mode_id = False
        self.assertEqual(invoice.amount_residual, 80)
        self.assertFalse(self._partials(invoice).payment_mode_auto_reconcile)

    def test_invoice_auto_unreconcile_preserves_other_invoice(self):
        self._payment(150)
        first = self._invoice(payment_mode=self.payment_mode)
        first.action_post()
        second = self._invoice(payment_mode=self.payment_mode)
        second.action_post()
        self.assertEqual(first.amount_residual, 0)
        self.assertEqual(second.amount_residual, 50)
        second.payment_mode_id = False
        self.assertEqual(second.amount_residual, 100)
        self.assertEqual(first.amount_residual, 0)

    def test_invoice_auto_reconcile_refund_and_partial_policy(self):
        credit = self._invoice(150, refund=True)
        credit.action_post()
        self.payment_mode.auto_reconcile_allow_partial = False
        invoice = self._invoice(payment_mode=self.payment_mode)
        invoice.action_post()
        self.assertEqual(invoice.amount_residual, 100)
        self.payment_mode.auto_reconcile_allow_partial = True
        invoice.payment_mode_id = self.payment_mode
        self.assertEqual(invoice.amount_residual, 0)
        invoice.payment_mode_id = False
        self.assertEqual(invoice.amount_residual, 100)
        self.assertEqual(credit.amount_residual, 150)

    def test_invoice_auto_reconcile_same_journal(self):
        credit = self._invoice(40, refund=True)
        credit.action_post()
        self.payment_mode.auto_reconcile_same_journal = True
        invoice = self._invoice(payment_mode=self.payment_mode)
        invoice.action_post()
        self.assertEqual(invoice.amount_residual, 60)

    def test_invoice_auto_reconcile_different_journal(self):
        self._payment()
        self.payment_mode.auto_reconcile_same_journal = True
        invoice = self._invoice(payment_mode=self.payment_mode)
        invoice.action_post()
        self.assertEqual(invoice.amount_residual, 100)

    def test_warning_on_draft_invoice(self):
        invoice = self._invoice(payment_mode=self.payment_mode)
        self.assertTrue(invoice.display_payment_mode_warning)
        self.assertIn("outstanding credits", invoice.payment_mode_warning)
