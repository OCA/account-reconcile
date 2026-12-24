# Copyright 2026 Akretion (https://www.akretion.com).
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo.exceptions import AccessError
from odoo.tests import new_test_user

from odoo.addons.base.tests.common import BaseCommon


class TestReconcileAggregate(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.settings_user = new_test_user(
            cls.env, login="reconcile_settings", groups="base.group_system"
        )
        cls.basic_user = new_test_user(
            cls.env, login="reconcile_basic", groups="base.group_user"
        )

    def _get_selection(self, model_name, lang):
        return (
            self.env[model_name]
            .with_user(self.settings_user)
            .with_context(lang=lang)
            .fields_get(["reconcile_aggregate"], ["selection"])["reconcile_aggregate"][
                "selection"
            ]
        )

    def test_selection_translated(self):
        self.env["res.lang"]._activate_lang("fr_FR")
        day = self.env.ref(
            "account_reconcile_oca.selection__account_journal__reconcile_aggregate__day"
        )
        day.with_context(lang="fr_FR").name = "Translated day"
        for model_name in ("res.company", "res.config.settings"):
            with self.subTest(model_name=model_name):
                self.assertEqual(
                    dict(self._get_selection(model_name, "fr_FR"))["day"],
                    "Translated day",
                )
                self.assertEqual(
                    self._get_selection(model_name, None),
                    [
                        ("statement", "Statement"),
                        ("day", "Day"),
                        ("week", "Week"),
                        ("month", "Month"),
                    ],
                )

    def test_settings_value(self):
        company = self.env["res.company"].create({"name": "Reconcile company"})
        self.assertFalse(company.reconcile_aggregate)
        self.settings_user.company_ids += company
        vals = {"company_id": company.id, "reconcile_aggregate": "day"}
        res_config_settings = self.env["res.config.settings"]
        res_config_settings.with_user(self.settings_user).create(vals)
        self.assertEqual(company.reconcile_aggregate, "day")
        with self.assertRaises(AccessError):
            res_config_settings.with_user(self.basic_user).create(vals)
