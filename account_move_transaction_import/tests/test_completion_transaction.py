# Copyright 2025 Akretion
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html)

import odoo
from odoo.fields import Command

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@odoo.tests.tagged("post_install", "-at_install")
class TestCompleteTransaction(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.payment_method = cls.env.ref("payment.payment_method_unknown")
        # statement_import fixtures
        cls.provider_statement_import = cls.env["payment.provider"].create(
            {
                "name": "Test Provider",
                "code": "none",
                "state": "test",
                "payment_creation_mode": "statement_import",
                "payment_method_ids": [Command.set([cls.payment_method.id])],
            }
        )
        cls.payment_method.write({"active": True})
        cls.transaction = cls.env["payment.transaction"].create(
            {
                "reference": "123456789",
                "partner_id": cls.partner_a.id,
                "provider_id": cls.provider_statement_import.id,
                "payment_method_id": cls.payment_method.id,
                "amount": 50.0,
                "currency_id": cls.env.company.currency_id.id,
            }
        )
        # transaction_done fixtures
        cls.provider_transaction_done = cls.env["payment.provider"].create(
            {
                "name": "Test Provider Transaction Done",
                "code": "none",
                "state": "test",
                "payment_creation_mode": "transaction_done",
                "payment_method_ids": [Command.set([cls.payment_method.id])],
            }
        )
        cls._create_dummy_payment_method_for_provider(
            provider=cls.provider_transaction_done,
            journal=cls.company_data["default_journal_bank"],
        )
        cls.provider_transaction_done.journal_id.inbound_payment_method_line_ids.filtered(
            lambda line: line.payment_provider_id == cls.provider_transaction_done
        ).payment_account_id = cls.company_data["default_account_receivable"]
        cls.transaction2 = cls.env["payment.transaction"].create(
            {
                "reference": "987654321",
                "partner_id": cls.partner_a.id,
                "provider_id": cls.provider_transaction_done.id,
                "payment_method_id": cls.payment_method.id,
                "amount": 50.0,
                "currency_id": cls.env.company.currency_id.id,
            }
        )
        # create journal with profile
        rule = cls.env.ref(
            "account_move_transaction_import.account_move_completion_rule_transaction"
        )
        cls.bank_journal = cls.company_data["default_journal_bank"]
        cls.bank_journal.write(
            {"used_for_completion": True, "rule_ids": [(4, rule.id, False)]}
        )
        cls.account_receivable = cls.company_data["default_account_receivable"]
        cls.account_bank = cls.company_data["default_journal_bank"].default_account_id
        cls.move = cls.env["account.move"].create(
            {"name": "Test move", "journal_id": cls.bank_journal.id}
        )
        cls.env["account.move.line"].create(
            [
                {
                    "name": "123456789",
                    "account_id": cls.account_receivable.id,
                    "move_id": cls.move.id,
                    "credit": 50,
                },
                {
                    "name": "counter part",
                    "account_id": cls.account_bank.id,
                    "move_id": cls.move.id,
                    "debit": 50,
                },
            ]
        )
        cls.receivable_aml = cls.move.line_ids.filtered(
            lambda line: line.account_id == cls.account_receivable
        )
        cls.invoice = cls._create_invoice(
            "out_invoice",
            invoice_line_ids=[
                cls._prepare_invoice_line(price_unit=50, quantity=1, name="test line"),
            ],
        )

    def test_completion_from_transaction(self):
        self.assertFalse(self.receivable_aml.partner_id)
        self.move.button_auto_completion()
        self.assertEqual(
            self.receivable_aml.partner_id.id,
            self.partner_a.id,
        )
        self.assertEqual(
            self.receivable_aml.transaction_id,
            self.transaction,
        )

    def test_reconcile_invoice_with_existing_payment_transaction(self):
        # create the payment linked to transaction
        self.move.button_auto_completion()
        self.move.action_post()

        # link the invoice to transaction and validate
        self.invoice.write({"transaction_ids": [(6, 0, self.transaction.ids)]})
        self.invoice.action_post()
        self.assertEqual(self.invoice.payment_state, "paid")

    def test_reconcile_payment_transaction_with_existing_invoice(self):
        self.invoice.write({"transaction_ids": [(6, 0, self.transaction.ids)]})
        self.invoice.action_post()
        # create the payment linked to transaction
        self.move.button_auto_completion()
        self.move.action_post()
        self.assertEqual(self.invoice.payment_state, "paid")

    def test_statement_import_skips_payment_creation(self):
        self.transaction._set_done()
        self.transaction._post_process()
        self.assertEqual(self.transaction.state, "done")
        self.assertFalse(self.transaction.payment_id)

    def test_transaction_done_creates_payment(self):
        self.transaction2._set_done()
        self.transaction2._post_process()
        self.assertTrue(self.transaction2.payment_id)

    def test_copy_move_does_not_copy_transaction(self):
        self.move.button_auto_completion()
        new_move = self.move.copy()
        self.assertFalse(new_move.line_ids.transaction_id)

    def test_completion_ignores_transaction_of_other_company(self):
        company_2 = self.setup_other_company()["company"]
        provider_2 = self.env["payment.provider"].create(
            {
                "name": "Provider Company 2",
                "code": "none",
                "state": "test",
                "company_id": company_2.id,
                "payment_method_ids": [Command.set([self.payment_method.id])],
            }
        )
        self.env["payment.transaction"].create(
            {
                "reference": "555",
                "partner_id": self.partner_a.id,
                "provider_id": provider_2.id,
                "payment_method_id": self.payment_method.id,
                "amount": 50.0,
                "currency_id": company_2.currency_id.id,
            }
        )
        self.receivable_aml.name = "555"
        self.move.with_context(
            allowed_company_ids=(self.env.company | company_2).ids
        ).button_auto_completion()
        self.assertFalse(self.receivable_aml.transaction_id)
