# Copyright 2026 Humanilog (https://humanilog.org)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

{
    "name": "Account Payment Widget Bank Label",
    "summary": "Show the bank transaction label in the payment info of invoices",
    "version": "18.0.1.0.0",
    "category": "Accounting/Accounting",
    "website": "https://github.com/OCA/account-reconcile",
    "author": "Humanilog, Odoo Community Association (OCA)",
    "maintainers": ["smaddlsoft"],
    "license": "AGPL-3",
    "depends": ["account"],
    "assets": {
        "web.assets_backend": [
            "account_payment_widget_bank_label/static/src/components/**/*",
        ],
    },
}
