# Copyright 2026 Humanilog (https://humanilog.org)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _compute_payments_widget_reconciled_info(self):
        res = super()._compute_payments_widget_reconciled_info()
        for move in self.filtered("invoice_payments_widget"):
            widget = move.invoice_payments_widget
            for vals in widget["content"]:
                # sudo: invoicing users can't read bank statement lines
                entry = self.env["account.move"].sudo().browse(vals["move_id"])
                statement_lines = (
                    entry.statement_line_id
                    | entry.origin_payment_id.reconciled_statement_line_ids
                )
                vals["bank_label"] = ", ".join(
                    statement_lines.filtered("payment_ref").mapped("payment_ref")
                )
            move.invoice_payments_widget = widget
        return res
