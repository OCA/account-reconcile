from odoo import api, models


class AccountBankStatement(models.Model):
    _inherit = "account.bank.statement"

    @api.model_create_multi
    def create(self, vals_list):
        statements = super().create(vals_list)
        # Odoo takes the journal of a statement from its lines, so a statement
        # saved before its first line has no journal, and the lines added
        # afterwards fall back to the first bank journal of the company, taking
        # the statement with them. Give it the journal it is created with, or
        # else the one it is created from.
        default_journal_id = self.env.context.get("default_journal_id")
        for statement, vals in zip(statements, vals_list, strict=False):
            journal = self.env["account.journal"].browse(
                vals.get("journal_id", default_journal_id)
            )
            if not statement.line_ids and journal.type in ("bank", "cash", "credit"):
                statement.journal_id = journal
        return statements

    def action_open_statement_lines(self):
        self.ensure_one()
        if not self:
            return {}
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "account_statement_base.account_bank_statement_line_action"
        )
        action.update(
            {
                "domain": [("statement_id", "=", self.id)],
                "context": {
                    "default_statement_id": self.id,
                    "default_journal_id": self._context.get("active_id")
                    if self._context.get("active_model") == "account.journal"
                    else None,
                    "account_bank_statement_line_main_view": True,
                },
            }
        )

        return action

    def open_entries(self):
        self.ensure_one()
        return {
            "name": self.env._("Journal Items"),
            "view_mode": "list,form",
            "res_model": "account.move.line",
            "view_id": False,
            "type": "ir.actions.act_window",
            "context": {"search_default_group_by_move": 1, "expand": 1},
            "search_view_id": self.env.ref("account.view_account_move_line_filter").id,
            "domain": [
                "&",
                ("parent_state", "=", "posted"),
                ("statement_id", "=", self.id),
            ],
        }
