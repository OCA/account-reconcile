import {Deferred, animationFrame, click, expect, test} from "@odoo/hoot";
import {
    MockServer,
    defineActions,
    defineModels,
    fields,
    getService,
    models,
    mountView,
    mountWithCleanup,
    onRpc,
} from "@web/../tests/web_test_helpers";
import {WebClient} from "@web/webclient/webclient";
import {defineMailModels} from "@mail/../tests/mail_test_helpers";
import {queryAllTexts} from "@odoo/hoot-dom";

class MainElement extends models.Model {
    _name = "main.element";

    name = fields.Char();

    _views = {
        kanban: `
            <kanban js_class="reconcile">
                <templates>
                    <t t-name="card">
                        <div class="o_kanban_record_title" t-att-data-id="record.name.raw_value"><field name="name"/></div>
                    </t>
                </templates>
            </kanban>
        `,
        form: `
            <form>
                <group><field name="name"/></group>
            </form>
        `,
    };
    _records = [
        {id: 1, name: "value 1"},
        {id: 2, name: "value 2"},
    ];
}

defineModels([MainElement]);
// As we use mail as a dependancy, we need to declare models.
defineMailModels();

test("Check Kanban View", async () => {
    await mountView({
        type: "kanban",
        resIds: [1, 2],
        resModel: "main.element",
    });
    expect(".o_kanban_record .o_kanban_record_title").toHaveCount(2);
    expect(queryAllTexts(".o_kanban_record .o_kanban_record_title")).toEqual([
        "value 1",
        "value 2",
    ]);
    expect(".o_account_reconcile_oca_info .o_form_view").toHaveCount(0);
    await click(".o_kanban_record .o_kanban_record_title");
    await animationFrame();
    expect(".o_account_reconcile_oca_info .o_form_view").toHaveCount(1);
    expect(
        queryAllTexts(
            ".o_kanban_record.o_kanban_record_reconcile_oca_selected .o_kanban_record_title"
        )
    ).toEqual(["value 1"]);
    await animationFrame();
    expect(
        ".o_account_reconcile_oca_info .o_form_view .o_field_widget[name='name'] input"
    ).toHaveValue("value 1");
    await click(".o_kanban_record .o_kanban_record_title[data-id='value 2']");
    await animationFrame();
    expect(
        queryAllTexts(
            ".o_kanban_record.o_kanban_record_reconcile_oca_selected .o_kanban_record_title"
        )
    ).toEqual(["value 2"]);
    await animationFrame();
    expect(
        ".o_account_reconcile_oca_info .o_form_view .o_field_widget[name='name'] input"
    ).toHaveValue("value 2");
});

test("Replacing reconcile view while Create dialog is open does not crash or poison later close actions", async () => {
    defineActions([
        {
            id: 1,
            name: "Reconcile",
            res_model: "main.element",
            type: "ir.actions.act_window",
            views: [[false, "kanban"]],
        },
        {
            id: 2,
            name: "Create Line",
            res_model: "main.element",
            target: "new",
            type: "ir.actions.act_window",
            views: [[false, "form"]],
        },
    ]);
    let blockSearchRead = null;
    onRpc("main.element", "action_new_line", () => 2);
    onRpc("main.element", "web_search_read", async () => {
        if (blockSearchRead) {
            await blockSearchRead;
        }
    });

    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    await animationFrame();
    expect(".o_kanban_record .o_kanban_record_title").toHaveCount(2);

    await click(".o_control_panel_main_buttons button:contains('Create')");
    await animationFrame();
    expect(".o_dialog .o_form_view").toHaveCount(1);

    blockSearchRead = new Deferred();
    const reloadAction = getService("action").doAction(1);
    await animationFrame();
    blockSearchRead.resolve();
    blockSearchRead = null;
    await reloadAction;
    await animationFrame();
    expect(".o_dialog").toHaveCount(0);

    await getService("action").doAction(
        {type: "ir.actions.act_window_close"},
        {
            onClose: () => {
                expect.step("subsequent_close_ok");
            },
        }
    );
    expect.verifySteps(["subsequent_close_ok"]);
});

test("Closing Create dialog normally reloads the reconcile list", async () => {
    defineActions([
        {
            id: 1,
            name: "Reconcile",
            res_model: "main.element",
            type: "ir.actions.act_window",
            views: [[false, "kanban"]],
        },
        {
            id: 2,
            name: "Create Line",
            res_model: "main.element",
            target: "new",
            type: "ir.actions.act_window",
            views: [[false, "form"]],
        },
    ]);
    onRpc("main.element", "action_new_line", () => 2);

    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
    await animationFrame();
    expect(".o_kanban_record .o_kanban_record_title").toHaveCount(2);

    await click(".o_control_panel_main_buttons button:contains('Create')");
    await animationFrame();
    expect(".o_dialog .o_form_view").toHaveCount(1);

    MockServer.env["main.element"].create({name: "value 3"});
    await getService("action").doAction({type: "ir.actions.act_window_close"});
    await animationFrame();

    expect(".o_dialog").toHaveCount(0);
    expect(".o_kanban_record .o_kanban_record_title").toHaveCount(3);
});
