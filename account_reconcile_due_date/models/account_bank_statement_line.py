# Copyright 2021 Tecnativa - Víctor Martínez
# Copyright 2026 Tecnativa - Eduardo Ezerouali
# Copyright 2027 Tecnativa - Sergio Teruel
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo import fields, models


class AccountBankStatementLine(models.Model):
    _inherit = "account.bank.statement.line"

    date_due = fields.Date(string="Due date")

    def _update_date_maturity(self):
        if self.is_reconciled and self.date_due:
            self.move_id.line_ids.date_maturity = self.date_due

    def reconcile_bank_line(self):
        res = super().reconcile_bank_line()
        self._update_date_maturity()
        return res

    def _do_auto_reconcile(self, models):
        # It does not go through reconcile_bank_line
        res = super()._do_auto_reconcile(models)
        self._update_date_maturity()
        return res
