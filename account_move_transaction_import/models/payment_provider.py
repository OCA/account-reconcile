# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html)
from odoo import fields, models


class PaymentProvider(models.Model):
    _inherit = "payment.provider"

    payment_creation_mode = fields.Selection(
        [
            ("statement_import", "Statement Import"),
            ("transaction_done", "Transaction Done"),
        ],
        default="transaction_done",
        required=True,
        help=(
            "Set how the payment related to this provider are created in Odoo :\n"
            "Transaction Done : it is the default mode, a payment will be generated "
            "when the state of the transaction is done \n"
            "Statement Import: no payment will be automatically generated during the "
            "transaction workflow. Odoo expects the payment to be imported with "
            "the credit card statement of the provider."
        ),
    )
