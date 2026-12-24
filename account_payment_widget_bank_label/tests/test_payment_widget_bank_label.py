# Copyright 2026 Humanilog (https://humanilog.org)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install")
class TestPaymentWidgetBankLabel(AccountTestInvoicingCommon):
    def _reconcile_with_bank(self, line, payment_ref):
        statement_line = self.env["account.bank.statement.line"].create(
            {
                "journal_id": self.company_data["default_journal_bank"].id,
                "partner_id": self.partner_a.id,
                "payment_ref": payment_ref,
                "amount": line.balance,
            }
        )
        suspense_line = statement_line._seek_for_lines()[1]
        suspense_line.account_id = line.account_id
        (suspense_line + line).reconcile()

    def test_bank_label(self):
        invoice = self.init_invoice("out_invoice", amounts=[100], post=True)
        receivable_line = invoice.line_ids.filtered(
            lambda line: line.account_type == "asset_receivable"
        )
        self._reconcile_with_bank(receivable_line, "Invoice 4711")
        self.assertEqual(
            invoice.invoice_payments_widget["content"][0]["bank_label"],
            "Invoice 4711",
        )
        # Same through a payment, whose own memo is the invoice number
        invoice = self.init_invoice("out_invoice", amounts=[100], post=True)
        payment = (
            self.env["account.payment.register"]
            .with_context(active_model="account.move", active_ids=invoice.ids)
            .create({})
            ._create_payments()
        )
        self.assertFalse(invoice.invoice_payments_widget["content"][0]["bank_label"])
        self._reconcile_with_bank(payment._seek_for_lines()[0], "Invoice 4712")
        invoice.invalidate_recordset(["invoice_payments_widget"])
        self.assertEqual(
            invoice.invoice_payments_widget["content"][0]["bank_label"],
            "Invoice 4712",
        )
