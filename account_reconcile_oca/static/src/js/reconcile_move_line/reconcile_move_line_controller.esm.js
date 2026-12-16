import {ListController} from "@web/views/list/list_controller";
import {useBus} from "@web/core/utils/hooks";

export class ReconcileMoveLineController extends ListController {
    setup() {
        super.setup(...arguments);
        // The buttons of the parent form (e.g. a partial reconciliation) can
        // change the candidates without changing the domain. That reload is
        // skipped by ReconcileMoveLineModel, so the form requests it explicitly.
        useBus(this.props.parentRecord.model.bus, "RELOAD_RECONCILE_MOVE_LINES", () =>
            this.model.load()
        );
    }
    async openRecord(record) {
        // Selecting a counterpart updates the parent record, which re-renders
        // the whole reconcile form and reloads this list. Keep the scroll
        // position of the right panel so the user stays where they were (the
        // current page is preserved by ReconcileMoveLineModel).
        const scroller = document.querySelector(".o_account_reconcile_oca_info");
        const scrollTop = scroller ? scroller.scrollTop : null;
        var data = {};
        data[this.props.parentField] = [record.resId, record.display_name];
        await this.props.parentRecord.update(data);
        if (scroller && scrollTop !== null) {
            // The update re-renders the form asynchronously, so restore the
            // scroll across the next couple of frames to make sure it sticks
            // once the DOM has been patched.
            const restore = () => {
                scroller.scrollTop = scrollTop;
            };
            restore();
            requestAnimationFrame(() => {
                restore();
                requestAnimationFrame(restore);
            });
        }
    }
    async clickAddAll() {
        await this.props.parentRecord.save();
        await this.model.orm.call(
            this.props.parentRecord.resModel,
            "add_multiple_lines",
            [this.props.parentRecord.resIds, this.model.root.domain]
        );
        await this.props.parentRecord.load();
        this.props.parentRecord.model.notify();
    }
}

ReconcileMoveLineController.template = `account_reconcile_oca.ReconcileMoveLineController`;
ReconcileMoveLineController.props = {
    ...ListController.props,
    parentRecord: {type: Object, optional: true},
    parentField: {type: String, optional: true},
};
