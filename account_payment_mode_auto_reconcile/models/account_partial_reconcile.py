# Copyright 2019 Camptocamp SA
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl)
from odoo import api, fields, models


class AccountPartialReconcile(models.Model):
    _inherit = "account.partial.reconcile"

    payment_mode_auto_reconcile = fields.Boolean()

    @api.model_create_multi
    def create(self, vals_list):
        if self.env.context.get("_payment_mode_auto_reconcile"):
            for val in vals_list:
                val["payment_mode_auto_reconcile"] = True
        return super().create(vals_list)
