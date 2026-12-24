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

    def _translated_selection(self, field_name, labels):
        methods = self.env["account.mass.reconcile.method"].with_user(self.accountant)
        with patch.dict(
            code_translations.python_translations,
            {
                ("account_mass_reconcile", "fr_FR"): {
                    label: f"FR {label}" for label in labels.values()
                }
            },
        ):
            selection = methods.with_context(lang="fr_FR").fields_get([field_name])[
                field_name
            ]["selection"]
        self.assertEqual(
            selection, [(key, f"FR {label}") for key, label in labels.items()]
        )

    def test_method_labels_translated(self):
        self._translated_selection(
            "name",
            {
                "mass.reconcile.simple.name": "Simple. Amount and Name",
                "mass.reconcile.simple.partner": "Simple. Amount and Partner",
                "mass.reconcile.simple.reference": "Simple. Amount and Reference",
                "mass.reconcile.advanced.ref": "Advanced. Partner and Ref.",
                "mass.reconcile.advanced.name": "Advanced. Partner and Name.",
            },
        )

    def test_date_base_on_labels_translated(self):
        self._translated_selection(
            "date_base_on",
            {
                "newest": "Most recent move line",
                "actual": "Today",
                "oldest": "Oldest move line",
            },
        )

    def test_method_read_refused_without_accounting_rights(self):
        methods = self.env["account.mass.reconcile.method"].with_user(self.employee)
        with self.assertRaises(AccessError):
            methods.check_access("read")
