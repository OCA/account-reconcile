# Copyright 2023 Dixmit
# Copyright 2025 Jacques-Etienne Baudoux (BCIM) <je@bcim.be>
# Copyright 2026 Michael Tietz (MT Software) <mtietz@mt-software.de>
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import itertools
import json
import re
from collections import defaultdict

from dateutil import rrule
from dateutil.relativedelta import relativedelta

from odoo import Command, api, fields, models, tools
from odoo.exceptions import UserError
from odoo.tools import SQL, Query, float_compare, float_is_zero, html2plaintext


class AccountBankStatementLine(models.Model):
    _name = "account.bank.statement.line"
    _inherit = ["account.bank.statement.line", "account.reconcile.abstract"]

    reconcile_data_info = fields.Json(
        inverse="_inverse_reconcile_data_info", compute="_compute_reconcile_data_info"
    )
    reconcile_mode = fields.Selection(
        selection=lambda self: self.env["account.journal"]
        ._fields["reconcile_mode"]
        .selection
    )
    reconcile_data = fields.Json()
    manual_line_id = fields.Many2one(
        "account.move.line",
        store=False,
        default=False,
        prefetch=False,
    )
    manual_kind = fields.Char(
        store=False,
        default=False,
        prefetch=False,
    )
    manual_account_id = fields.Many2one(
        "account.account",
        check_company=True,
        store=False,
        default=False,
        prefetch=False,
        domain=[],
    )
    manual_partner_id = fields.Many2one(
        "res.partner",
        domain=[("parent_id", "=", False)],
        check_company=True,
        store=False,
        default=False,
        prefetch=False,
    )
    analytic_distribution = fields.Json(
        store=False,
        default=False,
        prefetch=False,
    )
    analytic_precision = fields.Integer(
        store=False,
        default=lambda self: self.env["decimal.precision"].precision_get(
            "Percentage Analytic"
        ),
    )
    manual_in_currency = fields.Boolean(
        readonly=True, store=False, prefetch=False, string="Manual In Currency?"
    )
    manual_in_currency_id = fields.Many2one(
        "res.currency",
        readonly=True,
        store=False,
        prefetch=False,
    )
    manual_amount_in_currency = fields.Monetary(
        store=False,
        default=False,
        prefetch=False,
        currency_field="manual_in_currency_id",
    )
    previous_manual_amount_in_currency = fields.Monetary(
        store=False,
        default=False,
        prefetch=False,
        currency_field="manual_in_currency_id",
    )
    manual_exchange_counterpart = fields.Boolean(
        store=False,
    )
    manual_model_id = fields.Many2one(
        "account.reconcile.model",
        check_company=True,
        store=False,
        default=False,
        prefetch=False,
        domain="""
        [('trigger', '=', 'manual'),
        '|',
        ('match_journal_ids', '=', False), ('match_journal_ids', '=', journal_id)]
        """,
    )
    manual_name = fields.Char(store=False, default=False, prefetch=False)
    manual_amount = fields.Monetary(
        store=False, default=False, prefetch=False, currency_field="manual_currency_id"
    )
    manual_currency_id = fields.Many2one(
        "res.currency", readonly=True, store=False, prefetch=False
    )
    manual_original_amount = fields.Monetary(
        default=False, store=False, prefetch=False, readonly=True
    )
    manual_move_type = fields.Selection(
        lambda r: r.env["account.move"]._fields["move_type"].selection,
        default=False,
        store=False,
        prefetch=False,
        readonly=True,
    )
    manual_move_id = fields.Many2one(
        "account.move", default=False, store=False, prefetch=False, readonly=True
    )
    can_reconcile = fields.Boolean(compute="_compute_reconcile_data_info")
    reconcile_aggregate = fields.Char(compute="_compute_reconcile_aggregate")
    aggregate_id = fields.Integer(compute="_compute_reconcile_aggregate")
    aggregate_name = fields.Char(compute="_compute_reconcile_aggregate")

    @api.model
    def _reconcile_aggregate_map(self):
        lang = self.env["res.lang"]._lang_get(self.env.user.lang)
        week_start = rrule.weekday(int(lang.week_start) - 1)
        return {
            False: lambda s: (False, False),
            "statement": lambda s: (s.statement_id.id, s.statement_id.name),
            "day": lambda s: (s.date.toordinal(), s.date.strftime(lang.date_format)),
            "week": lambda s: (
                (s.date + relativedelta(weekday=week_start(-1))).toordinal(),
                (s.date + relativedelta(weekday=week_start(-1))).strftime(
                    lang.date_format
                ),
            ),
            "month": lambda s: (
                s.date.replace(day=1).toordinal(),
                s.date.replace(day=1).strftime(lang.date_format),
            ),
        }

    @api.depends("company_id", "journal_id")
    def _compute_reconcile_aggregate(self):
        reconcile_aggregate_map = self._reconcile_aggregate_map()
        for record in self:
            reconcile_aggregate = (
                record.journal_id.reconcile_aggregate
                or record.company_id.reconcile_aggregate
            )
            record.reconcile_aggregate = reconcile_aggregate
            record.aggregate_id, record.aggregate_name = reconcile_aggregate_map[
                reconcile_aggregate
            ](record)

    def save(self):
        return {"type": "ir.actions.act_window_close"}

    @api.model
    def action_new_line(self):
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "account_reconcile_oca.action_bank_statement_line_create"
        )
        action["context"] = self.env.context
        return action

    @api.onchange("manual_model_id")
    def _onchange_manual_model_id(self):
        if self.manual_model_id:
            data = []
            for line in self.reconcile_data_info.get("data", []):
                if line.get("kind") != "suspense":
                    data.append(line)
            self.reconcile_data_info = self._recompute_suspense_line(
                *self._reconcile_data_by_model(
                    data,
                    self.manual_model_id,
                    self.reconcile_data_info["reconcile_auxiliary_id"],
                ),
                self.manual_reference,
            )
        else:
            self._do_auto_reconcile(False)
        self.can_reconcile = self.reconcile_data_info.get("can_reconcile", False)

    def _get_amount_currency(self, line, dest_curr):
        if line["line_currency_id"] == dest_curr.id:
            amount = line["currency_amount"]
        else:
            amount = self.company_id.currency_id._convert(
                line["amount"],
                dest_curr,
                self.company_id,
                self.date,
            )
        return amount

    @api.onchange("add_account_move_line_id")
    def _onchange_add_account_move_line_id(self):
        if self.add_account_move_line_id:
            self._add_account_move_line(self.add_account_move_line_id)
            self.add_account_move_line_id = False

    def _add_account_move_line(self, move_line, keep_current=False):
        data = self.reconcile_data_info["data"]
        new_data = []
        is_new_line = True
        pending_amount = 0.0
        currency = self._get_reconcile_currency()
        for line in data:
            if line["kind"] != "suspense":
                pending_amount += self._get_amount_currency(line, currency)
            if move_line.id in line.get("counterpart_line_ids", []):
                is_new_line = False
                if keep_current:
                    new_data.append(line)
            else:
                new_data.append(line)
        if not is_new_line and not keep_current:
            new_data = self._remove_early_payment_discount_lines(
                new_data, move_line.ids
            )
        reconcile_auxiliary_id = self.reconcile_data_info["reconcile_auxiliary_id"]
        if is_new_line:
            apply_epd = self._is_early_payment_discount_applicable(
                move_line, currency.round(pending_amount)
            )
            reconcile_auxiliary_id, lines = self._get_reconcile_line(
                move_line,
                "other",
                is_counterpart=True,
                max_amount=not apply_epd and currency.round(pending_amount),
                reconcile_auxiliary_id=reconcile_auxiliary_id,
                move=True,
            )
            new_data += lines
            if apply_epd:
                (
                    reconcile_auxiliary_id,
                    epd_data,
                ) = self._get_early_payment_discount_reconcile_lines(
                    new_data, move_line, reconcile_auxiliary_id
                )
                new_data += epd_data
        self.reconcile_data_info = self._recompute_suspense_line(
            new_data,
            reconcile_auxiliary_id,
            self.manual_reference,
        )
        self.can_reconcile = self.reconcile_data_info.get("can_reconcile", False)

    def _recompute_suspense_line(self, data, reconcile_auxiliary_id, manual_reference):
        can_reconcile = True
        total_amount = 0
        currency_amount = 0
        new_data = []
        suspense_line = False
        counterparts = []
        suspense_currency = self.foreign_currency_id or self.currency_id
        for line in data:
            if line.get("counterpart_line_ids"):
                counterparts += line["counterpart_line_ids"]
            if (
                line["account_id"][0] == self.journal_id.suspense_account_id.id
                or not line["account_id"][0]
            ) and line["kind"] != "suspense":
                can_reconcile = False
            if line["kind"] != "suspense":
                new_data.append(line)
                total_amount += line["amount"]
                if not line.get("is_exchange_counterpart"):
                    # case of statement line with foreign_currency
                    if (
                        line["kind"] == "liquidity"
                        and line["line_currency_id"] != suspense_currency.id
                    ):
                        currency_amount += self.amount_currency
                    elif (
                        line.get("currency_amount")
                        and line.get("line_currency_id") == suspense_currency.id
                    ):
                        currency_amount += line.get("currency_amount")
                    else:
                        currency_amount += self.company_id.currency_id._convert(
                            line["amount"],
                            suspense_currency,
                            self.company_id,
                            self.date,
                        )
            else:
                suspense_line = line
        if not float_is_zero(
            total_amount, precision_digits=self.company_id.currency_id.decimal_places
        ):
            can_reconcile = False
            if suspense_line:
                suspense_line.update(
                    {
                        "amount": -total_amount,
                        "credit": total_amount if total_amount > 0 else 0.0,
                        "debit": -total_amount if total_amount < 0 else 0.0,
                        "currency_amount": -currency_amount,
                    }
                )
            else:
                account = self.journal_id.suspense_account_id
                partner = self.partner_id.with_company(self.company_id)
                if partner and total_amount > 0:
                    can_reconcile = True
                    account = partner.property_account_receivable_id
                elif partner and total_amount < 0:
                    can_reconcile = True
                    account = partner.property_account_payable_id
                suspense_line = {
                    "reference": f"reconcile_auxiliary;{reconcile_auxiliary_id}",
                    "id": False,
                    "account_id": [account.id, account.display_name],
                    "partner_id": self.partner_id
                    and [self.partner_id.id, self.partner_id.display_name]
                    or (self.partner_name and (False, self.partner_name))
                    or False,
                    "date": fields.Date.to_string(self.date),
                    "name": self.payment_ref or self.name,
                    "amount": -total_amount,
                    "credit": total_amount if total_amount > 0 else 0.0,
                    "debit": -total_amount if total_amount < 0 else 0.0,
                    "kind": "suspense",
                    "currency_id": self.company_id.currency_id.id,
                    "line_currency_id": suspense_currency.id,
                    "currency_amount": -currency_amount,
                }
                reconcile_auxiliary_id += 1
            new_data.append(suspense_line)
        return {
            "data": new_data,
            "counterparts": counterparts,
            "reconcile_auxiliary_id": reconcile_auxiliary_id,
            "can_reconcile": can_reconcile,
            "manual_reference": manual_reference,
        }

    def _check_line_changed(self, line):
        return (
            not float_is_zero(
                self.manual_amount - line["amount"],
                precision_digits=self.company_id.currency_id.decimal_places,
            )
            or self.manual_account_id.id != line["account_id"][0]
            or self.manual_name != line["name"]
            or (
                self.manual_partner_id
                and [self.manual_partner_id.id, self.manual_partner_id.display_name]
                or [False, False]
            )
            != line.get("partner_id")
            or self.analytic_distribution != line.get("analytic_distribution", False)
        )

    def _check_reconcile_data_changed(self):
        self.ensure_one()
        data = self.reconcile_data_info.get("data", [])
        liquidity_lines, _suspense_lines, _other_lines = self._seek_for_lines()
        move_amount_cur = sum(liquidity_lines.mapped("amount_currency"))
        move_credit = sum(liquidity_lines.mapped("credit"))
        move_debit = sum(liquidity_lines.mapped("debit"))
        stmt_amount_curr = stmt_debit = stmt_credit = 0.0
        for line_data in data:
            if line_data["kind"] != "liquidity":
                continue
            stmt_amount_curr += line_data["currency_amount"]
            stmt_debit += line_data["debit"]
            stmt_credit += line_data["credit"]
        prec = self.currency_id.rounding
        return (
            float_compare(move_amount_cur, move_amount_cur, precision_rounding=prec)
            != 0
            or float_compare(move_credit, stmt_credit, precision_rounding=prec) != 0
            or float_compare(move_debit, stmt_debit, precision_rounding=prec) != 0
        )

    def _get_manual_delete_vals(self):
        return {
            "manual_reference": False,
            "manual_account_id": False,
            "manual_amount": False,
            "manual_exchange_counterpart": False,
            "manual_in_currency_id": False,
            "manual_in_currency": False,
            "manual_name": False,
            "manual_partner_id": False,
            "manual_line_id": False,
            "manual_move_id": False,
            "manual_move_type": False,
            "manual_kind": False,
            "manual_original_amount": False,
            "manual_currency_id": False,
            "analytic_distribution": False,
        }

    def _process_manual_reconcile_from_line(self, line):
        self.manual_account_id = line["account_id"][0]
        self.manual_amount = line["amount"]
        self.manual_currency_id = line["currency_id"]
        self.manual_in_currency_id = line.get("line_currency_id")
        self.manual_in_currency = line.get("line_currency_id") and line[
            "currency_id"
        ] != line.get("line_currency_id")
        self.manual_amount_in_currency = line.get("currency_amount")
        self.previous_manual_amount_in_currency = line.get("currency_amount")
        self.manual_name = line["name"]
        self.manual_exchange_counterpart = line.get("is_exchange_counterpart", False)
        self.manual_partner_id = line.get("partner_id") and line["partner_id"][0]
        manual_line = self.env["account.move.line"].browse(line["id"]).exists()
        self.manual_line_id = manual_line
        self.analytic_distribution = line.get("analytic_distribution", {})
        if self.manual_line_id:
            self.manual_move_id = self.manual_line_id.move_id
            self.manual_move_type = self.manual_line_id.move_id.move_type
        self.manual_kind = line["kind"]
        self.manual_original_amount = line.get("original_amount", 0.0)

    @api.onchange("manual_reference", "manual_delete")
    def _onchange_manual_reconcile_reference(self):
        self.ensure_one()
        data = self.reconcile_data_info.get("data", [])
        new_data = []
        related_move_line_id = False
        deleted_move_line_ids = []
        for line in data:
            if (
                self.manual_delete
                and related_move_line_id
                and line.get("original_exchange_line_id") == related_move_line_id
            ):
                # We should remove the related exchange rate line
                continue
            if line["reference"] == self.manual_reference:
                if self.manual_delete:
                    deleted_move_line_ids += line.get("counterpart_line_ids", [])
                    self.update(self._get_manual_delete_vals())
                    continue
                else:
                    self._process_manual_reconcile_from_line(line)
            new_data.append(line)
        new_data = self._remove_early_payment_discount_lines(
            new_data, deleted_move_line_ids
        )
        self.update({"manual_delete": False})
        self.reconcile_data_info = self._recompute_suspense_line(
            new_data,
            self.reconcile_data_info["reconcile_auxiliary_id"],
            self.manual_reference,
        )
        self.can_reconcile = self.reconcile_data_info.get("can_reconcile", False)

    def _get_manual_reconcile_vals(self):
        vals = {
            "name": self.manual_name,
            "partner_id": (
                self.manual_partner_id
                and [self.manual_partner_id.id, self.manual_partner_id.display_name]
                or (self.partner_name and (False, self.partner_name))
                or False
            ),
            "account_id": (
                [self.manual_account_id.id, self.manual_account_id.display_name]
                if self.manual_account_id
                else [False, self.env._("Undefined")]
            ),
            "amount": self.manual_amount,
            "credit": -self.manual_amount if self.manual_amount < 0 else 0.0,
            "debit": self.manual_amount if self.manual_amount > 0 else 0.0,
            "analytic_distribution": self.analytic_distribution,
            "currency_amount": self.manual_amount_in_currency,
        }
        liquidity_lines, _suspense_lines, _other_lines = self._seek_for_lines()
        if self.manual_line_id and self.manual_line_id.id not in liquidity_lines.ids:
            vals.update(
                {
                    "currency_amount": self.manual_currency_id._convert(
                        self.manual_amount,
                        self.manual_in_currency_id,
                        self.company_id,
                        self.manual_line_id.date,
                    ),
                }
            )
        return vals

    @api.onchange(
        "manual_account_id",
        "manual_partner_id",
        "manual_name",
        "manual_amount",
        "analytic_distribution",
        "manual_amount_in_currency",
    )
    def _onchange_manual_reconcile_vals(self):
        self.ensure_one()
        data = self.reconcile_data_info.get("data", [])
        new_data = []
        if (
            self.manual_in_currency_id
            and float_compare(
                self.manual_amount_in_currency,
                self.previous_manual_amount_in_currency,
                precision_rounding=self.manual_in_currency_id.rounding,
            )
            != 0
        ):
            in_currency_date = self.date
            if (
                self.manual_line_id.exists()
                and self.manual_line_id
                and self.manual_kind != "liquidity"
            ):
                in_currency_date = self.manual_line_id.date
            self.manual_amount = self.manual_in_currency_id._convert(
                self.manual_amount_in_currency,
                self.manual_currency_id,
                self.company_id,
                in_currency_date,
            )
        self.previous_manual_amount_in_currency = self.manual_amount_in_currency
        for line in data:
            if line["reference"] == self.manual_reference:
                if self._check_line_changed(line):
                    line_vals = self._get_manual_reconcile_vals()
                    line_vals["kind"] = (
                        line["kind"] if line["kind"] != "suspense" else "other"
                    )
                    line.update(line_vals)
                    if line["kind"] == "liquidity":
                        self._update_move_partner()
            if self.manual_line_id and self.manual_line_id.id == line.get(
                "original_exchange_line_id"
            ):
                # Now, we should edit the amount of the exchange rate
                amount = self._get_exchange_rate_amount(
                    self.manual_amount,
                    self.manual_amount_in_currency,
                    self.manual_line_id.currency_id,
                    self.manual_line_id,
                )
                line.update(
                    {
                        "currency_amount": self.manual_amount_in_currency,
                        "amount": amount,
                        "credit": -amount if amount < 0 else 0.0,
                        "debit": amount if amount > 0 else 0.0,
                    }
                )
            new_data.append(line)
        self.reconcile_data_info = self._recompute_suspense_line(
            new_data,
            self.reconcile_data_info["reconcile_auxiliary_id"],
            self.manual_reference,
        )
        self.can_reconcile = self.reconcile_data_info.get("can_reconcile", False)

    def _update_move_partner(self):
        if self.partner_id == self.manual_partner_id:
            return
        self.partner_id = self.manual_partner_id

    @api.depends("reconcile_data", "is_reconciled")
    def _compute_reconcile_data_info(self):
        for record in self:
            if record.reconcile_data and not record.is_reconciled:
                data = record.reconcile_data
                if isinstance(data, str):
                    data = json.loads(data)
                record.reconcile_data_info = data
            elif record.is_reconciled:
                record.reconcile_data_info = record._default_reconcile_data()
            else:
                record._do_auto_reconcile(False)

            record.can_reconcile = record.reconcile_data_info.get(
                "can_reconcile", False
            )

    def action_show_move(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "account.action_move_journal_line"
        )
        action.update(
            {"res_id": self.move_id.id, "views": [[False, "form"]], "view_mode": "form"}
        )
        return action

    def _inverse_reconcile_data_info(self):
        for record in self:
            record.reconcile_data = record.reconcile_data_info

    def _reconcile_data_by_model(self, data, reconcile_model, reconcile_auxiliary_id):
        new_data = []
        liquidity_amount = 0.0
        currency = self._get_reconcile_currency()
        currency_amount = False
        for line_data in data:
            if line_data["kind"] == "suspense":
                continue
            new_data.append(line_data)
            liquidity_amount += line_data["amount"]
        partner = self.partner_id
        for line in reconcile_model._get_write_off_move_lines_dict(
            -liquidity_amount, partner.id, self
        ):
            new_line = line.copy()
            new_line["partner_id"] = (
                partner and [partner.id, partner.display_name] or False
            )
            amount = line.get("balance")
            if self.foreign_currency_id:
                amount = self.foreign_currency_id._convert(
                    amount,
                    self.journal_id.currency_id or self.company_currency_id,
                    self.company_id,
                    self.date,
                )
            if currency != self.company_id.currency_id:
                currency_amount = self.company_id.currency_id._convert(
                    amount,
                    currency,
                    self.company_id,
                    self.date,
                )
            new_line.update(
                {
                    "reference": f"reconcile_auxiliary;{reconcile_auxiliary_id}",
                    "id": False,
                    "amount": amount,
                    "debit": amount if amount > 0 else 0,
                    "credit": -amount if amount < 0 else 0,
                    "kind": "other",
                    "account_id": [
                        line["account_id"],
                        self.env["account.account"]
                        .with_company(self.company_id)
                        .browse(line["account_id"])
                        .display_name,
                    ],
                    "date": fields.Date.to_string(self.date),
                    "line_currency_id": currency.id,
                    "currency_id": self.company_id.currency_id.id,
                    "currency_amount": currency_amount or amount,
                    "name": line.get("name") or self.payment_ref,
                }
            )
            reconcile_auxiliary_id += 1
            if line.get("partner_id"):
                new_line["partner_id"] = (
                    line["partner_id"],
                    self.env["res.partner"].browse(line["partner_id"]).display_name,
                )
            elif self.partner_id:
                new_line["partner_id"] = (
                    self.partner_id.id,
                    self.partner_id.display_name,
                )
            new_data.append(new_line)
        return new_data, reconcile_auxiliary_id

    def _default_reconcile_data(self):
        liquidity_lines, suspense_lines, other_lines = self._seek_for_lines()
        data = []
        reconcile_auxiliary_id = 1
        for line in liquidity_lines:
            reconcile_auxiliary_id, lines = self._get_reconcile_line(
                line,
                "liquidity",
                reconcile_auxiliary_id=reconcile_auxiliary_id,
                move=True,
            )
            data += lines
        for line in other_lines:
            partial_lines = self._all_partials_lines(line)
            if partial_lines:
                for reconciled_line in (
                    partial_lines.debit_move_id + partial_lines.credit_move_id - line
                ):
                    if (
                        reconciled_line.move_id.journal_id
                        == self.company_id.currency_exchange_journal_id
                    ):
                        for rl_item in (
                            reconciled_line.move_id.line_ids - reconciled_line
                        ):
                            reconcile_auxiliary_id, lines = self._get_reconcile_line(
                                rl_item,
                                "other",
                                from_unreconcile=False,
                                move=True,
                                is_reconciled=self.is_reconciled,
                            )
                            data += lines
                        continue
                    partial = partial_lines.filtered(
                        lambda r, line=reconciled_line: r.debit_move_id == line
                        or r.credit_move_id == line
                    )
                    partial_amount = sum(
                        partial.filtered(
                            lambda r, line=reconciled_line: r.credit_move_id == line
                        ).mapped("amount")
                    ) - sum(
                        partial.filtered(
                            lambda r, line=reconciled_line: r.debit_move_id == line
                        ).mapped("amount")
                    )
                    reconcile_auxiliary_id, lines = self._get_reconcile_line(
                        reconciled_line,
                        "other",
                        from_unreconcile={
                            "amount": partial_amount,
                            "credit": partial_amount > 0 and partial_amount,
                            "debit": partial_amount < 0 and -partial_amount,
                            "currency_amount": sum(
                                partial.filtered(
                                    lambda r, line=reconciled_line: r.credit_move_id
                                    == line
                                ).mapped("credit_amount_currency")
                            )
                            - sum(
                                partial.filtered(
                                    lambda r, line=reconciled_line: r.debit_move_id
                                    == line
                                ).mapped("debit_amount_currency")
                            ),
                        },
                        move=True,
                    )
                    data += lines
            else:
                reconcile_auxiliary_id, lines = self._get_reconcile_line(
                    line,
                    "other",
                    from_unreconcile=False,
                    is_reconciled=self.is_reconciled,
                )
                data += lines

        return self._recompute_suspense_line(
            data,
            reconcile_auxiliary_id,
            self.manual_reference,
        )

    def _is_early_payment_discount_applicable(self, move_line, pending_amount):
        """Check if the early payment discount of the journal item must be applied:
        the discount must be available at the statement date and the amount left
        on the statement line must be exactly the discounted amount.
        """
        self.ensure_one()
        currency = self._get_reconcile_currency()
        return bool(
            move_line.display_type == "payment_term"
            and move_line.currency_id == currency
            and move_line.discount_date
            and move_line.move_id._is_eligible_for_early_payment_discount(
                currency, self.date
            )
            and currency.compare_amounts(
                move_line.amount_residual_currency, move_line.amount_currency
            )
            == 0
            and currency.compare_amounts(
                pending_amount, move_line.discount_amount_currency
            )
            == 0
        )

    def _get_early_payment_discount_reconcile_lines(
        self, data, move_lines, reconcile_auxiliary_id
    ):
        """Compute the early payment discount lines (discount, tax reduction and
        exchange difference) using the payment terms of the invoices, as done by
        the register payment wizard.
        :param data: The current reconcile lines, containing the counterpart lines
          of move_lines at their full residual amount.
        :param move_lines: The payment term lines paid with the discount.
        :return: A tuple (reconcile_auxiliary_id, list of reconcile lines).
        """
        self.ensure_one()
        company_currency = self.company_id.currency_id
        open_balance = -sum(
            line["amount"] for line in data if line["kind"] != "suspense"
        )
        if company_currency.is_zero(open_balance):
            return reconcile_auxiliary_id, []
        aml_values_list = [
            {
                "aml": aml,
                "amount_currency": -aml.amount_residual_currency,
                "balance": -aml.amount_residual,
            }
            for aml in move_lines
        ]
        epd_values = self.env[
            "account.move"
        ]._get_invoice_counterpart_amls_for_early_payment_discount(
            aml_values_list, open_balance
        )
        new_data = []
        for vals in itertools.chain.from_iterable(epd_values.values()):
            balance = company_currency.round(vals["balance"])
            if company_currency.is_zero(balance):
                continue
            account = (
                self.env["account.account"]
                .with_company(self.company_id)
                .browse(vals["account_id"])
            )
            partner = self.env["res.partner"].browse(vals.get("partner_id"))
            new_data.append(
                {
                    "reference": f"reconcile_auxiliary;{reconcile_auxiliary_id}",
                    "id": False,
                    "account_id": [account.id, account.display_name],
                    "partner_id": partner
                    and [partner.id, partner.display_name]
                    or False,
                    "date": fields.Date.to_string(self.date),
                    "name": vals.get("name") or self.payment_ref,
                    "amount": balance,
                    "net_amount": balance,
                    "debit": balance if balance > 0 else 0.0,
                    "credit": -balance if balance < 0 else 0.0,
                    "kind": "other",
                    "currency_id": company_currency.id,
                    "line_currency_id": vals.get("currency_id") or company_currency.id,
                    "currency_amount": vals.get("amount_currency") or 0.0,
                    "analytic_distribution": vals.get("analytic_distribution"),
                    "tax_ids": vals.get("tax_ids", []),
                    "tax_tag_ids": vals.get("tax_tag_ids", []),
                    "tax_repartition_line_id": vals.get("tax_repartition_line_id"),
                    "group_tax_id": vals.get("group_tax_id"),
                    # Removed with the journal items they are computed from
                    "epd_counterpart_line_ids": move_lines.ids,
                }
            )
            reconcile_auxiliary_id += 1
        return reconcile_auxiliary_id, new_data

    def _remove_early_payment_discount_lines(self, data, move_line_ids):
        """Remove the early payment discount lines computed from the given journal
        items, when they are removed from the reconciliation.
        """
        if not move_line_ids:
            return data
        return [
            line
            for line in data
            if not set(line.get("epd_counterpart_line_ids", [])) & set(move_line_ids)
        ]

    def _all_partials_lines(self, lines):
        reconciliation_lines = lines.filtered(
            lambda x: x.account_id.reconcile
            or x.account_id.account_type in ("asset_cash", "liability_credit_card")
        )
        current_lines = reconciliation_lines
        current_partials = self.env["account.partial.reconcile"]
        partials = self.env["account.partial.reconcile"]
        while current_lines:
            current_partials = (
                current_lines.matched_debit_ids + current_lines.matched_credit_ids
            ) - current_partials
            current_lines = (
                current_partials.debit_move_id + current_partials.credit_move_id
            ) - current_lines
            partials += current_partials
        return partials

    def clean_reconcile(self):
        self._do_auto_reconcile(False)
        self.can_reconcile = self.reconcile_data_info.get("can_reconcile", False)

    def reconcile_bank_line(self):
        self.ensure_one()
        self.reconcile_mode = self.journal_id.reconcile_mode
        result = getattr(self, f"_reconcile_bank_line_{self.reconcile_mode}")(
            self._prepare_reconcile_line_data(self.reconcile_data_info["data"])
        )
        self.reconcile_data = False
        return result

    def _reconcile_bank_line_edit(self, data):
        _liquidity_lines, suspense_lines, other_lines = self._seek_for_lines()
        lines_to_remove = [
            Command.delete(line.id) for line in suspense_lines + other_lines
        ]

        # Cleanup previous lines.
        move = self.move_id
        container = {"records": move, "self": move}
        to_reconcile = []
        with move._check_balanced(container):
            move.with_context(
                skip_account_move_synchronization=True,
                force_delete=True,
                skip_invoice_sync=True,
                skip_readonly_check=True,
            ).write(
                {
                    "line_ids": lines_to_remove,
                }
            )
            for line_vals in data:
                if line_vals["kind"] == "liquidity":
                    continue
                line = (
                    self.env["account.move.line"]
                    .with_context(
                        check_move_validity=False,
                        skip_sync_invoice=True,
                        skip_invoice_sync=True,
                        validate_analytic=True,
                    )
                    .create(self._reconcile_move_line_vals(line_vals))
                )
                if line_vals.get("counterpart_line_ids"):
                    to_reconcile.append(
                        self.env["account.move.line"].browse(
                            line_vals.get("counterpart_line_ids")
                        )
                        + line
                    )
        for reconcile_items in to_reconcile:
            reconcile_items.reconcile()

    def _reconcile_bank_line_keep_move_vals(self):
        return {
            "journal_id": self.journal_id.id,
        }

    def _reconcile_bank_line_keep(self, data):
        move = (
            self.env["account.move"]
            .with_context(skip_invoice_sync=True)
            .create(self._reconcile_bank_line_keep_move_vals())
        )
        _liquidity_lines, suspense_lines, other_lines = self._seek_for_lines()
        container = {"records": move, "self": move}
        to_reconcile = defaultdict(lambda: self.env["account.move.line"])
        with move._check_balanced(container):
            for line in suspense_lines | other_lines:
                to_reconcile[line.account_id.id] |= line
                line_data = line.with_context(
                    active_test=False,
                    include_business_fields=True,
                ).copy_data({"move_id": move.id})[0]
                to_reconcile[line.account_id.id] |= (
                    self.env["account.move.line"]
                    .with_context(
                        check_move_validity=False,
                        skip_sync_invoice=True,
                        skip_invoice_sync=True,
                    )
                    .create(line_data)
                )
            move.write(
                {
                    "line_ids": [
                        Command.update(
                            line.id,
                            {
                                "balance": -line.balance,
                                "amount_currency": -line.amount_currency,
                            },
                        )
                        for line in move.line_ids
                        if line.move_id.move_type == "entry"
                        or line.display_type == "cogs"
                    ]
                }
            )
            for line_vals in data:
                if line_vals["kind"] == "liquidity":
                    continue
                if line_vals["kind"] == "suspense":
                    raise UserError(
                        self.env._("No supense lines are allowed when reconciling")
                    )
                line = (
                    self.env["account.move.line"]
                    .with_context(check_move_validity=False, skip_invoice_sync=True)
                    .create(self._reconcile_move_line_vals(line_vals, move.id))
                )
                if line_vals.get("counterpart_line_ids") and line.account_id.reconcile:
                    to_reconcile[line.account_id.id] |= (
                        self.env["account.move.line"].browse(
                            line_vals.get("counterpart_line_ids")
                        )
                        | line
                    )
            move.invalidate_recordset()
        move._post()
        for _account, lines in to_reconcile.items():
            lines.reconcile()

    def unreconcile_bank_line(self):
        self.ensure_one()
        return getattr(
            self, "_unreconcile_bank_line_%s" % (self.reconcile_mode or "edit")
        )()

    def _unreconcile_bank_line_edit(self):
        self.reconcile_data_info = self._default_reconcile_data()
        self.action_undo_reconciliation()

    def _unreconcile_bank_line_keep(self):
        self.reconcile_data_info = self._default_reconcile_data()
        # Reverse reconciled journal entry
        to_reverse = (
            self.line_ids._all_reconciled_lines()
            .filtered(
                lambda line: line.move_id != self.move_id
                and (line.matched_debit_ids or line.matched_credit_ids)
            )
            .mapped("move_id")
        )
        if to_reverse:
            default_values_list = [
                {
                    "date": move.date,
                    "ref": self.env._("Reversal of: %s", move.name),
                }
                for move in to_reverse
            ]
            to_reverse._reverse_moves(default_values_list, cancel=True)

    def _reconcile_move_line_vals(self, line, move_id=False):
        vals = {
            "move_id": move_id or self.move_id.id,
            "account_id": line["account_id"][0],
            "partner_id": line.get("partner_id") and line["partner_id"][0],
            "credit": line["credit"],
            "debit": line["debit"],
            "currency_id": line.get("line_currency_id", self.company_id.currency_id.id),
            "tax_ids": line.get("tax_ids", []),
            "tax_tag_ids": line.get("tax_tag_ids", []),
            "group_tax_id": line.get("group_tax_id"),
            "tax_repartition_line_id": line.get("tax_repartition_line_id"),
            "analytic_distribution": line.get("analytic_distribution"),
            "name": line.get("name"),
            "reconcile_model_id": line.get("reconcile_model_id"),
        }
        if line.get("line_currency_id") and line["currency_id"] != line.get(
            "line_currency_id"
        ):
            vals["amount_currency"] = line["currency_amount"]
        return vals

    @api.model_create_multi
    def create(self, mvals):
        result = super().create(mvals)
        result._retrieve_partner()
        if tools.config["test_enable"] and not self.env.context.get(
            "_test_account_reconcile_oca"
        ):
            return result
        result._auto_reconcile()
        return result

    def _auto_reconcile(self):
        """Try to auto reconcile records that are not yet reconciled"""
        self._do_auto_reconcile(True)

    def _do_auto_reconcile(self, reconcile_if_possible=True):
        to_do = self.filtered(lambda rec: not rec.is_reconciled)
        res = self.env["account.reconcile.model"]._get_rules(to_do)
        done = self.browse()
        for record_id, rule_models in res.items():
            record = self.browse(record_id).with_prefetch(to_do.ids)
            liquidity_lines, suspense_lines, other_lines = record._seek_for_lines()
            data = []
            reconcile_auxiliary_id = 1
            for line in liquidity_lines:
                reconcile_auxiliary_id, lines = record._get_reconcile_line(
                    line,
                    "liquidity",
                    reconcile_auxiliary_id=reconcile_auxiliary_id,
                    move=True,
                )
                data += lines
            record.reconcile_data_info = record._recompute_suspense_line(
                *record._reconcile_data_by_model(
                    data,
                    self.env["account.reconcile.model"].browse(rule_models[0]),
                    reconcile_auxiliary_id,
                ),
                record.manual_reference,
            )
            done |= record
        to_do, invoices_done = (to_do - done)._do_auto_reconcile_invoices()
        for record in to_do:
            record.reconcile_data_info = record._default_reconcile_data()
        if reconcile_if_possible:
            # Apply reconciliation model matches independently of the
            # automatic invoice reconciliation configuration.
            records_to_reconcile = done
            # Invoice matches are only automatically applied when enabled
            # on the corresponding company.
            records_to_reconcile |= invoices_done.filtered(
                lambda line: line.company_id.reconcile_invoices_auto_reconcile
            )
            for record in records_to_reconcile:
                record.reconcile_bank_line()

    def _get_st_line_strings_for_matching(self, allowed_fields=None):
        """Collect the strings that could be used on the statement line to perform
        some matching.

        :param allowed_fields: A explicit list of fields to consider.
        :return: A list of strings.
        """
        self.ensure_one()
        st_line_text_values = []
        if not allowed_fields or "payment_ref" in allowed_fields:
            if self.payment_ref:
                st_line_text_values.append(self.payment_ref)
        if not allowed_fields or "narration" in allowed_fields:
            value = html2plaintext(self.narration or "")
            if value:
                st_line_text_values.append(value)
        if not allowed_fields or "ref" in allowed_fields:
            if self.ref:
                st_line_text_values.append(self.ref)
        return st_line_text_values

    def _get_st_line_text_values_for_matching(self):
        """Collect the strings that could be used on the statement line to perform
        some matching.

        :return: A list of strings.
        """
        self.ensure_one()
        allowed_fields = [("payment_ref"), ("narration"), ("ref")]
        return self._get_st_line_strings_for_matching(allowed_fields=allowed_fields)

    def _get_invoice_matching_st_line_tokens(self):
        """Parse the textual information from the statement line passed as parameter
        in order to extract from it the meaningful information in order to perform the
        matching.

        :return:    A tuple of list of tokens, each one being a string.
                    The first element is a list of tokens you may match on numerical
                    information.
                    The second element is a list of tokens you may match exactly.
        """
        res = {}
        for item in self:
            st_line_text_values = item._get_st_line_text_values_for_matching()
            significant_token_size = 4
            numerical_tokens = []
            exact_tokens = []
            text_tokens = []
            for text_value in st_line_text_values:
                tokens = [
                    "".join(x for x in token if re.match(r"[0-9a-zA-Z\s]", x))
                    for token in (text_value or "").split()
                ]
                # Numerical tokens
                for token in tokens:
                    # The token is too short to be significant.
                    if len(token) < significant_token_size:
                        continue
                    text_tokens.append(token)
                    formatted_token = "".join(x for x in token if x.isdecimal())
                    # The token is too short after formatting to be significant.
                    if len(formatted_token) < significant_token_size:
                        continue
                    numerical_tokens.append(formatted_token)
                # Exact tokens.
                if len(tokens) == 1:
                    exact_tokens.append(text_value)
            res[item.id] = numerical_tokens, exact_tokens, text_tokens
        return res

    def _do_auto_reconcile_invoices_query(self):
        self.flush_recordset()
        self.env["account.move"].flush_model()
        self.env["account.move.line"].flush_model()
        query = Query(self.env, self._table, self._table_sql)
        move = self.env["account.move"]
        move_line = self.env["account.move.line"]
        account = self.env["account.account"]
        company = self.company_id
        query.add_join(
            "JOIN",
            move_line._table,
            move_line._table,
            SQL(
                """%(parent_state)s = 'posted' AND not %(reconciled)s AND (
                (%(line_balance)s > 0 and %(st_amount)s > 0)
                OR (%(line_balance)s < 0 AND %(st_amount)s < 0))""",
                parent_state=SQL.identifier(move_line._table, "parent_state"),
                line_balance=SQL.identifier(move_line._table, "balance"),
                st_amount=SQL.identifier(self._table, "amount"),
                reconciled=SQL.identifier(move_line._table, "reconciled"),
            ),
        )
        query.add_join(
            "JOIN",
            account._table,
            account._table,
            SQL(
                "%s = %s AND %s",
                SQL.identifier(account._table, "id"),
                SQL.identifier(move_line._table, "account_id"),
                SQL.identifier(account._table, "reconcile"),
            ),
        )
        query.add_join(
            "JOIN",
            move._table,
            move._table,
            SQL(
                "%s = %s",
                SQL.identifier(move._table, "id"),
                SQL.identifier(move_line._table, "move_id"),
            ),
        )
        if company.reconcile_invoices_match_partner:
            st_partner = SQL.identifier(self._table, "partner_id")
            aml_partner = SQL.identifier(move_line._table, "partner_id")
            query.add_where(SQL("%s = %s", aml_partner, st_partner))
            partners = company.reconcile_invoices_match_partner_ids
            if partners:
                query.add_where(
                    SQL(
                        "%s IN (%s)",
                        st_partner,
                        SQL(", ").join(partners.ids),
                    )
                )
            categories = company.reconcile_invoices_match_partner_category_ids
            if categories:
                query.add_where(
                    SQL(
                        "%s IN ("
                        "SELECT res_partner_id "
                        "FROM res_partner_res_partner_category_rel "
                        "WHERE res_partner_category_id IN (%s)"
                        ")",
                        st_partner,
                        SQL(", ").join(categories.ids),
                    )
                )
        query.add_where(
            SQL(
                "%s = %s",
                SQL.identifier(self._table, "currency_id"),
                SQL.identifier(move_line._table, "currency_id"),
            )
        )
        query.add_where(
            SQL(
                "%s = %s",
                SQL.identifier(self._table, "company_id"),
                SQL.identifier(move_line._table, "company_id"),
            )
        )
        query.add_where(
            SQL("%s in %s", SQL.identifier(self._table, "id"), tuple(self.ids))
        )
        if company.reconcile_invoices_match_text:
            tokens_by_line = self._get_invoice_matching_st_line_tokens()
            token_rows = []
            for st_line in self:
                numerical_tokens, exact_tokens, _text_tokens = tokens_by_line[
                    st_line.id
                ]
                if not numerical_tokens and not exact_tokens:
                    continue
                token_rows.append(
                    SQL(
                        "(%s, %s, %s::text[], %s::text[])",
                        st_line.id,
                        st_line.company_id.id,
                        numerical_tokens,
                        exact_tokens,
                    )
                )
            if not token_rows:
                query.add_where(SQL("FALSE"))
            else:
                token_table = SQL(
                    """
                    (
                        SELECT *
                        FROM (VALUES %s) AS token_values (
                            st_line_id,
                            company_id,
                            numerical_tokens,
                            exact_tokens
                        )
                    )
                    """,
                    SQL(", ").join(token_rows),
                )
                query.add_join(
                    "JOIN",
                    "st_line_tokens",
                    token_table,
                    SQL(
                        "%s = %s AND %s = %s",
                        SQL.identifier("st_line_tokens", "st_line_id"),
                        SQL.identifier(self._table, "id"),
                        SQL.identifier("st_line_tokens", "company_id"),
                        SQL.identifier(self._table, "company_id"),
                    ),
                )
                enabled_matches = [
                    (move_line._table, "name"),
                    (move._table, "name"),
                    (move._table, "ref"),
                ]
                conditions = []
                for table, field in enabled_matches:
                    match_field = SQL.identifier(table, field)
                    conditions.append(
                        SQL(
                            """
                            %s IS NOT NULL
                            AND EXISTS (
                                SELECT 1
                                FROM UNNEST(
                                    REGEXP_SPLIT_TO_ARRAY(
                                        SUBSTRING(
                                            REGEXP_REPLACE(
                                                %s,
                                                '[^0-9\\s]',
                                                '',
                                                'g'
                                            ),
                                            '\\S(?:.*\\S)*'
                                        ),
                                        '\\s+'
                                    )
                                ) AS token
                                WHERE token = ANY(
                                    st_line_tokens.numerical_tokens
                                )
                            )
                            """,
                            match_field,
                            match_field,
                        )
                    )
                    conditions.append(
                        SQL(
                            """
                            %s IS NOT NULL
                            AND %s = ANY(st_line_tokens.exact_tokens)
                            """,
                            match_field,
                            match_field,
                        )
                    )
                query.add_where(SQL("(%s)", SQL(" OR ").join(conditions)))
        past_months_limit = company.reconcile_invoices_past_months_limit
        if past_months_limit:
            date_limit = fields.Date.context_today(self) - relativedelta(
                months=past_months_limit
            )
            query.add_where(
                SQL(
                    "%s >= %s",
                    SQL.identifier(move._table, "date"),
                    date_limit,
                )
            )
        query.groupby = SQL.identifier(self._table, "id")
        if company.reconcile_invoices_unique_matching:
            query.having = SQL("COUNT(*) = 1")
        return query

    def _do_auto_reconcile_invoices(self):
        if not self:
            return self, self
        query = self._do_auto_reconcile_invoices_query()
        query_st = query.select(
            SQL.identifier(self._table, "id"),
            SQL("max(%s)", SQL.identifier(self.env["account.move.line"]._table, "id")),
        )
        self.env.cr.execute(query_st)
        done = self.browse()
        for statement_line_id, move_line_id in self.env.cr.fetchall():
            record = self.browse(statement_line_id)
            liquidity_lines, suspense_lines, other_lines = record._seek_for_lines()
            data = []
            reconcile_auxiliary_id = 1
            for line in liquidity_lines:
                reconcile_auxiliary_id, lines = record._get_reconcile_line(
                    line,
                    "liquidity",
                    reconcile_auxiliary_id=reconcile_auxiliary_id,
                    move=True,
                )
                data += lines
            move_line = self.env["account.move.line"].browse(move_line_id)
            currency = record._get_reconcile_currency()
            apply_epd = record._is_early_payment_discount_applicable(
                move_line,
                currency.round(
                    sum(record._get_amount_currency(line, currency) for line in data)
                ),
            )
            reconcile_auxiliary_id, line_datas = record._get_reconcile_line(
                move_line,
                "other",
                is_counterpart=True,
                # With an early payment discount, the line is fully paid
                max_amount=not apply_epd and (record.amount_currency or record.amount),
                move=True,
            )
            data += line_datas
            if apply_epd:
                (
                    reconcile_auxiliary_id,
                    epd_data,
                ) = record._get_early_payment_discount_reconcile_lines(
                    data, move_line, reconcile_auxiliary_id
                )
                data += epd_data
            record.reconcile_data_info = record._recompute_suspense_line(
                data,
                reconcile_auxiliary_id,
                record.manual_reference,
            )
            if record.reconcile_data_info.get("can_reconcile"):
                done |= record
        return self - done, done

    def _synchronize_to_moves(self, changed_fields):
        """We want to avoid to change stuff (mainly amounts ) in accounting entries
        when some changes happen in the reconciliation widget. The only change
        (among the fields triggering the synchronization) possible from the
        reconciliation widget is the partner_id field.

        So, in case of change on partner_id field we do not call super but make
        only the required change (relative to partner) on accounting entries.

        And if something else changes, we then re-define reconcile_data_info to
        make the data consistent (for example, if debit/credit has changed by
        applying a different rate or even if there was a correction on statement
        line amount).
        """
        if self.env.context.get("skip_account_move_synchronization"):
            return
        if "partner_id" in changed_fields and not any(
            field_name in changed_fields
            for field_name in (
                "payment_ref",
                "amount",
                "amount_currency",
                "foreign_currency_id",
                "currency_id",
            )
        ):
            for st_line in self.with_context(skip_account_move_synchronization=True):
                (
                    liquidity_lines,
                    suspense_lines,
                    _other_lines,
                ) = st_line._seek_for_lines()
                line_vals = {"partner_id": st_line.partner_id.id}
                line_ids_commands = [(1, liquidity_lines.id, line_vals)]
                if suspense_lines:
                    line_ids_commands.append((1, suspense_lines.id, line_vals))
                st_line_vals = {"line_ids": line_ids_commands}
                if st_line.move_id.partner_id != st_line.partner_id:
                    st_line_vals["partner_id"] = st_line.partner_id.id
                st_line.move_id.with_context(skip_readonly_check=True).write(
                    st_line_vals
                )
        else:
            super()._synchronize_to_moves(changed_fields=changed_fields)

        if not any(
            field_name in changed_fields
            for field_name in (
                "payment_ref",
                "amount",
                "amount_currency",
                "foreign_currency_id",
                "currency_id",
                "partner_id",
            )
        ):
            return
        # reset reconcile_data_info if amounts are not consistent anymore with the
        # amounts of the accounting entries
        for st_line in self:
            if st_line._check_reconcile_data_changed():
                st_line._do_auto_reconcile(False)

    def _prepare_reconcile_line_data(self, lines):
        new_lines = []
        reverse_lines = {}
        for line in lines:
            if not line.get("id") and not line.get("original_exchange_line_id"):
                new_lines.append(line)
            elif not line.get("original_exchange_line_id"):
                reverse_lines[line["id"]] = line
        for line in lines:
            if line.get("original_exchange_line_id"):
                reverse_lines[line["original_exchange_line_id"]].update(
                    {
                        "amount": reverse_lines[line["original_exchange_line_id"]][
                            "amount"
                        ]
                        + line["amount"],
                        "credit": reverse_lines[line["original_exchange_line_id"]][
                            "credit"
                        ]
                        + line["credit"],
                        "debit": reverse_lines[line["original_exchange_line_id"]][
                            "debit"
                        ]
                        + line["debit"],
                    }
                )
        return new_lines + list(reverse_lines.values())

    def button_manual_reference_full_paid(self):
        self.ensure_one()
        if not self.reconcile_data_info["manual_reference"]:
            return
        manual_reference = self.reconcile_data_info["manual_reference"]
        data = self.reconcile_data_info.get("data", [])
        new_data = []
        reconcile_auxiliary_id = self.reconcile_data_info["reconcile_auxiliary_id"]
        for line in data:
            if line["reference"] == manual_reference and line.get("id"):
                # `original_amount_unsigned` is only written when the amount
                # differs from the original one (`_get_reconcile_line`), so a
                # line reconciled in full does not carry it: default to its own
                # amount, which is the original by construction.
                original_amount = line.get("original_amount_unsigned", line["amount"])
                total_amount = -line["amount"] + original_amount
                reconcile_auxiliary_id, lines = self._get_reconcile_line(
                    self.env["account.move.line"].browse(line["id"]),
                    "other",
                    is_counterpart=True,
                    reconcile_auxiliary_id=reconcile_auxiliary_id,
                    max_amount=original_amount,
                    move=True,
                )
                new_data += lines
                new_data.append(
                    {
                        "reference": f"reconcile_auxiliary;{reconcile_auxiliary_id}",
                        "id": False,
                        "account_id": line["account_id"],
                        "partner_id": line.get("partner_id"),
                        "date": line["date"],
                        "name": line["name"],
                        "amount": -total_amount,
                        "credit": total_amount if total_amount > 0 else 0.0,
                        "debit": -total_amount if total_amount < 0 else 0.0,
                        "kind": "other",
                        "currency_id": line["currency_id"],
                        "line_currency_id": line["currency_id"],
                        "currency_amount": -total_amount,
                    }
                )
                reconcile_auxiliary_id += 1
            else:
                new_data.append(line)
        self.reconcile_data_info = self._recompute_suspense_line(
            new_data,
            reconcile_auxiliary_id,
            self.manual_reference,
        )
        self.can_reconcile = self.reconcile_data_info.get("can_reconcile", False)

    def action_to_check(self):
        self.ensure_one()
        self.move_id.write({"checked": False})
        if self.can_reconcile and self.journal_id.reconcile_mode == "edit":
            self.reconcile_bank_line()

    def action_checked(self):
        self.ensure_one()
        self.move_id.write({"checked": True})

    def _get_reconcile_line(
        self,
        line,
        kind,
        is_counterpart=False,
        max_amount=False,
        from_unreconcile=False,
        reconcile_auxiliary_id=False,
        move=False,
        is_reconciled=False,
    ):
        new_vals = super()._get_reconcile_line(
            line,
            kind,
            is_counterpart=is_counterpart,
            max_amount=max_amount,
            from_unreconcile=from_unreconcile,
            move=move,
            is_reconciled=is_reconciled,
        )
        rates = []
        for vals in new_vals:
            rate = False
            if vals["partner_id"] is False:
                vals["partner_id"] = (False, self.partner_name)
            if vals.get("kind") not in ("suspense", "liquidity"):
                reconcile_auxiliary_id, rate = self._compute_exchange_rate(
                    vals, line, reconcile_auxiliary_id
                )
            if rate:
                rates.append(rate)
        new_vals += rates
        return reconcile_auxiliary_id, new_vals

    def _get_exchange_rate_amount(self, amount, currency_amount, currency, line):
        if self.foreign_currency_id == currency:
            # take real rate of statement line to compute the exchange rate gain/loss
            real_rate = self.amount / self.amount_currency
            to_amount_journal_currency = currency_amount * real_rate
            to_amount_company_currency = self.currency_id._convert(
                to_amount_journal_currency,
                self.company_id.currency_id,
                self.company_id,
                self.date,
            )
            to_amount = self.company_id.currency_id.round(to_amount_company_currency)
        elif self.currency_id == currency and not self.foreign_currency_id:
            liquidity_lines, _suspense_lines, _other_lines = self._seek_for_lines()
            real_rate = (
                liquidity_lines[:1].balance / liquidity_lines[:1].amount_currency
            )
            to_amount = self.company_id.currency_id.round(currency_amount * real_rate)
        else:
            to_amount = currency._convert(
                currency_amount,
                self.company_id.currency_id,
                self.company_id,
                self.date,
            )
        return self.company_id.currency_id.round(to_amount - amount)

    def _compute_exchange_rate(
        self,
        vals,
        line,
        reconcile_auxiliary_id,
    ):
        foreign_currency = (
            self.currency_id != self.company_id.currency_id
            or self.foreign_currency_id
            or vals["currency_id"] != vals["line_currency_id"]
        )
        if not foreign_currency or self.is_reconciled:
            return reconcile_auxiliary_id, False
        currency = self.env["res.currency"].browse(vals["line_currency_id"])
        amount = self._get_exchange_rate_amount(
            vals.get("amount", 0), vals.get("currency_amount", 0), currency, line
        )
        if currency.is_zero(amount):
            return reconcile_auxiliary_id, False
        account = self.company_id.expense_currency_exchange_account_id
        if amount < 0:
            account = self.company_id.income_currency_exchange_account_id
        data = {
            "is_exchange_counterpart": True,
            "original_exchange_line_id": line.id,
            "reference": f"reconcile_auxiliary;{reconcile_auxiliary_id}",
            "id": False,
            "account_id": (account.id, account.display_name),
            "partner_id": False,
            "date": fields.Date.to_string(self.date),
            "name": self.payment_ref or self.name,
            "amount": amount,
            "net_amount": amount,
            "credit": -amount if amount < 0 else 0.0,
            "debit": amount if amount > 0 else 0.0,
            "kind": "other",
            "currency_id": self.company_id.currency_id.id,
            "line_currency_id": currency.id,
            "currency_amount": 0,
        }
        reconcile_auxiliary_id += 1
        return reconcile_auxiliary_id, data

    def add_statement(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "account_reconcile_oca.account_bank_statement_action_edit"
        )
        previous_line_with_statement = self.env["account.bank.statement.line"].search(
            [
                ("internal_index", "<", self.internal_index),
                ("journal_id", "=", self.journal_id.id),
                ("state", "=", "posted"),
                ("statement_id", "!=", self.statement_id.id),
                ("statement_id", "!=", False),
            ],
            limit=1,
        )
        balance = previous_line_with_statement.statement_id.balance_end_real
        action["context"] = {
            "default_journal_id": self.journal_id.id,
            "default_balance_start": balance,
            "split_line_id": self.id,
        }
        return action

    def _get_reconcile_currency(self):
        return (
            self.foreign_currency_id
            or self.journal_id.currency_id
            or self.company_id.currency_id
        )

    def add_multiple_lines(self, domain):
        res = super().add_multiple_lines(domain)
        lines = self.env["account.move.line"].search(domain)
        for line in lines:
            self._add_account_move_line(line, keep_current=True)
        return res

    def _retrieve_partner(self):
        if self.env.context.get("skip_retrieve_partner"):
            return
        # We want to save to ensure that the everything is on Database.
        # We will handle everything on DB in order to make it fast
        self.env.flush_all()
        to_retrieve = self.filtered(
            lambda line: not line.partner_id and not line.is_reconciled
        )
        if not to_retrieve:
            return
        to_retrieve_account = to_retrieve.filtered(lambda line: line.account_number)
        if to_retrieve_account:
            account_query = to_retrieve_account._get_retrieve_partner_account_query()
            self.env.cr.execute(
                account_query.select(
                    SQL.identifier(self._table, "id"),
                    SQL(
                        "ARRAY_AGG(DISTINCT %s)",
                        SQL.identifier(
                            self.env["res.partner"]._table, "commercial_partner_id"
                        ),
                    ),
                )
            )
            account_results = {res[0]: res[1] for res in self.env.cr.fetchall()}
            for line in to_retrieve_account:
                if account_results.get(line.id):
                    line.partner_id = account_results[line.id][0]
            to_retrieve = to_retrieve.filtered(
                lambda line: line.id not in account_results
            )
            if not to_retrieve:
                return
        to_retrieve_partner = to_retrieve.filtered(lambda line: line.partner_name)
        if to_retrieve_partner:
            partner_query = to_retrieve_partner._get_retrieve_partner_name_query()
            self.env.cr.execute(
                partner_query.select(
                    SQL.identifier(self._table, "id"),
                    SQL(
                        "ARRAY_AGG(%(field)s order by (%(partner_name)s ilike "
                        "%(bank_partner_name)s) DESC, %(field)s asc)",
                        field=SQL.identifier(
                            self.env["res.partner"]._table, "commercial_partner_id"
                        ),
                        partner_name=SQL.identifier(
                            self.env["res.partner"]._table, "complete_name"
                        ),
                        bank_partner_name=SQL.identifier(self._table, "partner_name"),
                    ),
                )
            )
            partner_results = {res[0]: res[1] for res in self.env.cr.fetchall()}
            for line in to_retrieve_partner:
                if partner_results.get(line.id):
                    line.partner_id = partner_results[line.id][0]
            to_retrieve = to_retrieve.filtered(
                lambda line: line.id not in partner_results
            )
            if not to_retrieve:
                return
        # TODO: Add more checks

    def _get_retrieve_partner_account_query(self):
        query = Query(self.env, self._table, self._table_sql)
        query.add_join(
            "JOIN",
            self.env["res.partner.bank"]._table,
            self.env["res.partner.bank"]._table,
            SQL(
                "%s ILIKE '%%' || %s || '%%'",
                SQL.identifier(
                    self.env["res.partner.bank"]._table, "sanitized_acc_number"
                ),
                SQL.identifier(self._table, "account_number"),
            ),
        )
        query.add_join(
            "JOIN",
            self.env["res.partner"]._table,
            self.env["res.partner"]._table,
            SQL(
                "%s = %s",
                SQL.identifier(self.env["res.partner"]._table, "id"),
                SQL.identifier(self.env["res.partner.bank"]._table, "partner_id"),
            ),
        )
        query.add_where(
            SQL(
                "%s in %s",
                SQL.identifier(self._table, "id"),
                tuple(self.ids),
            )
        )
        query.add_where(
            SQL(
                "%s = TRUE",
                SQL.identifier(self.env["res.partner"]._table, "active"),
            )
        )
        query.add_where(
            SQL(
                "%s = TRUE",
                SQL.identifier(self.env["res.partner.bank"]._table, "active"),
            )
        )
        # TODO: This will not work properly with child companies...
        query.add_where(
            SQL(
                "(%(partner)s IS NULL OR %(partner)s = %(line)s)",
                partner=SQL.identifier(
                    self.env["res.partner.bank"]._table, "company_id"
                ),
                line=SQL.identifier(self._table, "company_id"),
            )
        )
        query.add_where(
            SQL(
                "(%(partner)s IS NULL OR %(partner)s = %(line)s)",
                partner=SQL.identifier(self.env["res.partner"]._table, "company_id"),
                line=SQL.identifier(self._table, "company_id"),
            )
        )
        query.groupby = SQL.identifier(self._table, "id")
        return query

    def _get_retrieve_partner_name_query(self):
        query = Query(self.env, self._table, self._table_sql)
        query.add_join(
            "JOIN",
            self.env["res.partner"]._table,
            self.env["res.partner"]._table,
            SQL(
                "%s ILIKE '%%' || %s || '%%'",
                SQL.identifier(self.env["res.partner"]._table, "complete_name"),
                SQL.identifier(self._table, "partner_name"),
            ),
        )
        query.add_where(
            SQL(
                "%s in %s",
                SQL.identifier(self._table, "id"),
                tuple(self.ids),
            )
        )
        query.add_where(
            SQL(
                "%s = TRUE",
                SQL.identifier(self.env["res.partner"]._table, "active"),
            )
        )
        # TODO: This will not work properly with child companies...
        query.add_where(
            SQL(
                "(%(partner)s IS NULL OR %(partner)s = %(line)s)",
                partner=SQL.identifier(self.env["res.partner"]._table, "company_id"),
                line=SQL.identifier(self._table, "company_id"),
            )
        )
        query.groupby = SQL.identifier(self._table, "id")
        return query
