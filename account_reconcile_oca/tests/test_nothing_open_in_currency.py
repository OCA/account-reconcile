# Copyright 2026 Synappsis
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import time

from lxml import etree

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import Form, tagged
from odoo.tools.safe_eval import safe_eval

from .test_bank_account_reconcile import TestAccountReconciliationCommon

BANK_VIEW = "account_reconcile_oca.bank_statement_line_form_reconcile_view"
ACCOUNT_VIEW = "account_reconcile_oca.account_account_reconcile_form_view"


@tagged("post_install", "-at_install")
class TestNothingOpenInCurrency(TestAccountReconciliationCommon):
    """Items in USD with 0 USD open and a difference open in EUR, left by a rounding
    or by a revaluation entry. 1 EUR = 2 USD."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.usd = cls.env.ref("base.USD")
        cls.env["res.currency.rate"].search([("currency_id", "=", cls.usd.id)]).unlink()
        cls.env["res.currency.rate"].create(
            {
                "currency_id": cls.usd.id,
                "company_id": cls.company.id,
                "name": time.strftime("%Y-01-01"),
                "rate": 2,
            }
        )

    def _item(self, account, usd, eur, ref=False):
        move = self.env["account.move"].create(
            {
                "journal_id": self.general_journal.id,
                "date": time.strftime("%Y-07-01"),
                "partner_id": self.partner_agrolait_id,
                "ref": ref,
                "line_ids": [
                    Command.create(
                        {
                            "account_id": account.id,
                            "partner_id": self.partner_agrolait_id,
                            "currency_id": self.usd.id,
                            "amount_currency": usd,
                            "balance": eur,
                        }
                    ),
                    Command.create(
                        {"account_id": self.expense_account.id, "balance": -eur}
                    ),
                ],
            }
        )
        move.action_post()
        return move.line_ids.filtered(lambda line: line.account_id == account)

    def _pay(self, item):
        """Close the USD of an item of 100 USD / 50 EUR, and leave 10 EUR open"""
        sign = 1 if item.balance > 0 else -1
        payment = self._item(item.account_id, -100 * sign, -40 * sign)
        (item + payment).with_context(
            no_exchange_difference=True, no_exchange_difference_no_recursive=True
        ).reconcile()
        self.assertRecordValues(
            item, [{"amount_residual_currency": 0, "amount_residual": 10 * sign}]
        )

    def _bank_line(self, amount, payment_ref="unrelated"):
        return self.acc_bank_stmt_line_model.create(
            {
                "journal_id": self.bank_journal_euro.id,
                "date": time.strftime("%Y-07-15"),
                "payment_ref": payment_ref,
                "amount": amount,
                "partner_id": self.partner_agrolait_id,
            }
        )

    def test_automatic_match(self):
        for account, sign in ((self.account_rcv, 1), (self.account_rsa, -1)):
            with self.subTest(account=account.account_type):
                self._item(account, 100 * sign, 50 * sign, ref=f"OPEN{sign}")
                bank_line = self._bank_line(50 * sign, payment_ref=f"OPEN{sign}")
                self.assertTrue(bank_line.is_reconciled)
                paid = self._item(account, 100 * sign, 50 * sign, ref=f"PAID{sign}")
                self._pay(paid)
                bank_line = self._bank_line(50 * sign, payment_ref=f"PAID{sign}")
                self.assertFalse(bank_line.is_reconciled)

    def test_automatic_match_does_not_take_another_one(self):
        """Two items match the text, so there is no automatic match. Leaving out the
        paid one would match the other, that isn't what is being paid."""
        self._pay(self._item(self.account_rcv, 100, 50, ref="INV-44"))
        self._item(self.account_rcv, 100, 50, ref="INV-445")
        self.assertFalse(self._bank_line(50, payment_ref="INV-44").is_reconciled)

    def test_bank_screen(self):
        item = self._item(self.account_rcv, 100, 50)
        bank_line = self._bank_line(50)
        with Form(bank_line, view=BANK_VIEW) as form:
            form.add_account_move_line_id = item
        self.assertIn(item.id, bank_line.reconcile_data_info["counterparts"])
        self._pay(item)
        # It was selected before the payment: it can be removed, and not added again
        with Form(bank_line, view=BANK_VIEW) as form:
            form.add_account_move_line_id = item
        self.assertNotIn(item.id, bank_line.reconcile_data_info["counterparts"])
        with Form(bank_line, view=BANK_VIEW) as form:
            with self.assertRaisesRegex(UserError, "nothing open in USD"):
                form.add_account_move_line_id = item

    def test_bank_screen_does_not_offer_it(self):
        paid = self._item(self.account_rcv, 100, 50)
        self._pay(paid)
        items = paid + self._item(self.account_rcv, 100, 50)
        bank_line = self._bank_line(50)
        arch = etree.fromstring(bank_line.get_view(self.env.ref(BANK_VIEW).id)["arch"])
        (field,) = arch.xpath("//field[@name='add_account_move_line_id']")
        domain = safe_eval(
            field.get("domain"), {"id": bank_line.id, "company_id": self.company.id}
        )
        self.assertEqual(items.filtered_domain(domain), items - paid)

    def test_account_screen(self):
        """The difference is closed here, with an entry of 0 USD"""
        item = self._item(self.account_rcv, 100, 50)
        self._pay(item)
        difference = self._item(self.account_rcv, 0, -10)
        self.env.flush_all()
        reconcile = self.env["account.account.reconcile"].search(
            [
                ("account_id", "=", self.account_rcv.id),
                ("partner_id", "=", self.partner_agrolait_id),
                ("currency_id", "=", self.usd.id),
            ]
        )
        with Form(reconcile, view=ACCOUNT_VIEW) as form:
            form.add_account_move_line_id = item
            form.add_account_move_line_id = difference
        for data in reconcile.reconcile_data_info["data"]:
            self.assertEqual(data["currency_amount"], 0)
        reconcile.reconcile()
        self.assertTrue(item.full_reconcile_id)
        self.assertEqual(item.full_reconcile_id, difference.full_reconcile_id)
