import {FetchRecordError} from "@web/model/relational_model/errors";
import {FormController} from "@web/views/form/form_controller";
import {useService} from "@web/core/utils/hooks";
import {useViewButtons} from "@web/views/view_button/view_button_hook";

export class ReconcileFormController extends FormController {
    setup() {
        super.setup(...arguments);
        this.env.exposeController(this);
        this.orm = useService("orm");
        useViewButtons(this.rootRef, {
            reload: this.reloadFormController.bind(this),
            beforeExecuteAction: this.beforeExecuteActionButton.bind(this),
            afterExecuteAction: this.afterExecuteActionButton.bind(this),
        });
    }
    displayName() {
        return this.env.config.getDisplayName();
    }
    async reloadFormController() {
        const {
            is_reconciled: isReconciled,
            review_state: reviewState,
            journal_id: journalId,
        } = this.model.root.data;
        var forceRefresh = false;
        try {
            await this.model.root.load();
        } catch (e) {
            // If the record is not found, we need to reload the parent controller
            if (e instanceof FetchRecordError) {
                forceRefresh = true;
            } else {
                throw e;
            }
        }
        const parentController = this.env.parentController;
        const data = this.model.root.data;
        if (
            parentController &&
            (forceRefresh ||
                isReconciled !== data.is_reconciled ||
                reviewState !== data.review_state)
        ) {
            // We will update the parent controller every time we reload the form.
            await parentController.model.root.load();
            await parentController.scope.render(true);
            if (journalId && !isReconciled && data.is_reconciled) {
                // This only happens when we press the reconcile button for showing rainbow man
                // Should not affect if we are in the reconcile view
                const message = await this.orm.call(
                    "account.journal",
                    "get_rainbowman_message",
                    [[journalId.id]]
                );
                if (message) {
                    parentController.setRainbowMan(message);
                }
            }
            // Refreshing
            await parentController.selectRecord();
        }
    }
}
