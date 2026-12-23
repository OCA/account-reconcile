# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user
from odoo.tools.translate import code_translations


class TestMethodSelection(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("fr_FR")
        cls.accountant = new_test_user(
            cls.env, login="mass_rec_accountant", groups="account.group_account_user"
        )
        cls.employee = new_test_user(
            cls.env, login="mass_rec_employee", groups="base.group_user"
        )

    def test_method_labels_translated(self):
        labels = {
            "mass.reconcile.simple.name": "Simple. Amount and Name",
            "mass.reconcile.simple.partner": "Simple. Amount and Partner",
            "mass.reconcile.simple.reference": "Simple. Amount and Reference",
            "mass.reconcile.advanced.ref": "Advanced. Partner and Ref.",
            "mass.reconcile.advanced.name": "Advanced. Partner and Name.",
        }
        methods = self.env["account.mass.reconcile.method"].with_user(self.accountant)
        with patch.dict(
            code_translations.python_translations,
            {
                ("account_mass_reconcile", "fr_FR"): {
                    label: f"FR {label}" for label in labels.values()
                }
            },
        ):
            selection = methods.with_context(lang="fr_FR").fields_get(["name"])["name"][
                "selection"
            ]
        self.assertEqual(
            selection, [(method, f"FR {label}") for method, label in labels.items()]
        )

    def test_method_read_refused_without_accounting_rights(self):
        methods = self.env["account.mass.reconcile.method"].with_user(self.employee)
        with self.assertRaises(AccessError):
            methods.check_access("read")
