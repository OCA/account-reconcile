# Licence LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0).

from odoo import Command
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install")
class TestReconcileModelTaxTags(AccountTestInvoicingCommon):
    """A write-off has to be reported like the equivalent invoice or refund"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tags = cls.env["account.account.tag"].create(
            [
                {
                    "name": name,
                    "applicability": "taxes",
                    "country_id": cls.company_data[
                        "company"
                    ].account_fiscal_country_id.id,
                    "tax_negate": name.startswith("-"),
                }
                for name in ("+BASE", "-BASE", "+TAX", "-TAX")
            ]
        )
        cls.base_plus, cls.base_minus, cls.tax_plus, cls.tax_minus = cls.tags
        # Separate accounts make a wrong repartition visible in the journal items too
        cls.invoice_tax_account, cls.refund_tax_account = cls.env[
            "account.account"
        ].create(
            [
                {
                    "name": f"Tax {name}",
                    "code": code,
                    "account_type": "liability_current",
                }
                for name, code in (("invoices", "TAXINV"), ("refunds", "TAXREF"))
            ]
        )

    def _create_tax(self, type_tax_use):
        def repartition(base_tag, tax_tag, account):
            return [
                Command.create(
                    {
                        "repartition_type": "base",
                        "tag_ids": [Command.set(base_tag.ids)],
                    }
                ),
                Command.create(
                    {
                        "repartition_type": "tax",
                        "tag_ids": [Command.set(tax_tag.ids)],
                        "account_id": account.id,
                    }
                ),
            ]

        return self.env["account.tax"].create(
            {
                "name": f"20% {type_tax_use}",
                "amount": 20,
                "type_tax_use": type_tax_use,
                "invoice_repartition_line_ids": repartition(
                    self.base_plus, self.tax_plus, self.invoice_tax_account
                ),
                "refund_repartition_line_ids": repartition(
                    self.base_minus, self.tax_minus, self.refund_tax_account
                ),
            }
        )

    def _get_account(self, type_tax_use):
        key = "expense" if type_tax_use == "purchase" else "revenue"
        return self.company_data[f"default_account_{key}"]

    def _create_document(self, move_type, tax):
        move = self.env["account.move"].create(
            {
                "move_type": move_type,
                "partner_id": self.partner_a.id,
                "invoice_date": "2025-01-01",
                "invoice_line_ids": [
                    Command.create(
                        {
                            "name": "Service",
                            "account_id": self._get_account(tax.type_tax_use).id,
                            "price_unit": 100,
                            "tax_ids": [Command.set(tax.ids)],
                        }
                    )
                ],
            }
        )
        move.action_post()
        return move

    def _create_write_off(self, tax, balance):
        """Post the lines the model proposes for a tax included amount of 120"""
        model = self.env["account.reconcile.model"].create(
            {
                "name": f"Write-off {tax.name}",
                "rule_type": "writeoff_button",
                "line_ids": [
                    Command.create(
                        {
                            "account_id": self._get_account(tax.type_tax_use).id,
                            "amount_type": "percentage",
                            "amount_string": "100",
                            "force_tax_included": True,
                            "tax_ids": [Command.set(tax.ids)],
                        }
                    )
                ],
            }
        )
        lines = model._get_write_off_move_lines_dict(balance, self.partner_a.id)
        keys = (
            "name",
            "account_id",
            "balance",
            "tax_ids",
            "tax_tag_ids",
            "tax_repartition_line_id",
        )
        move = self.env["account.move"].create(
            {
                "move_type": "entry",
                "date": "2025-01-01",
                "journal_id": self.company_data["default_journal_misc"].id,
                "line_ids": [
                    Command.create({key: line[key] for key in keys if key in line})
                    for line in lines
                ]
                + [
                    Command.create(
                        {
                            "name": "Counterpart",
                            "account_id": self.company_data[
                                "default_account_assets"
                            ].id,
                            "balance": -balance,
                        }
                    )
                ],
            }
        )
        move.action_post()
        return move

    def _get_report_values(self, move):
        """Amounts by tag, signed the same way as in the tax report"""
        values = {}
        for line in move.line_ids:
            for tag in line.tax_tag_ids:
                sign = (-1 if line.tax_tag_invert else 1) * (
                    -1 if tag.tax_negate else 1
                )
                key = tag.name.lstrip("+-")
                values[key] = values.get(key, 0) + sign * line.balance
        return values

    def _check_same_as_document(self, type_tax_use, move_type, balance):
        tax = self._create_tax(type_tax_use)
        document = self._create_document(move_type, tax)
        write_off = self._create_write_off(tax, balance)

        def get_lines(move):
            return sorted(
                (line.account_id.code, line.balance, line.tax_tag_ids.mapped("name"))
                for line in move.line_ids
                if line.tax_tag_ids
            )

        self.assertEqual(get_lines(write_off), get_lines(document))
        self.assertEqual(
            self._get_report_values(write_off), self._get_report_values(document)
        )

    def test_customer_receipt_same_as_customer_invoice(self):
        self._check_same_as_document("sale", "out_invoice", -120)

    def test_customer_discount_same_as_customer_refund(self):
        self._check_same_as_document("sale", "out_refund", 120)

    def test_supplier_payment_same_as_vendor_bill(self):
        self._check_same_as_document("purchase", "in_invoice", 120)

    def test_supplier_discount_same_as_vendor_refund(self):
        self._check_same_as_document("purchase", "in_refund", -120)
