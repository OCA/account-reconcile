# Copyright 2024 Dixmit
# Licence LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0).

{
    "name": "Account Reconcile Model Oca",
    "summary": "This includes the logic moved from Odoo Community to Odoo Enterprise",
    "version": "20.0.1.0.0",
    "license": "LGPL-3",
    "author": "Dixmit,Odoo,Odoo Community Association (OCA)",
    "website": "https://github.com/OCA/account-reconcile",
    "depends": ["account"],
    "excludes": ["account_accountant"],
    "data": [
        "security/ir.access.csv",
        "views/account_reconcile_model_views.xml",
    ],
    "demo": [],
}
