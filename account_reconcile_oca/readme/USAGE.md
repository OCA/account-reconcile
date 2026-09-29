## Bank reconcile

Access *Invoicing > Dashboard* with a user with *Show Full Accounting
Features*. On the bank journal of your choice, click *Reconcile*.

The statement lines to reconcile are listed on the left. Select one: on
the right, the *Reconcile* tab lists the open journal items of the
partner. Click on the items that match the statement line (for instance
the receivable line of the invoice): they are added to the
reconciliation. Then click *Reconcile*.

![Bank reconcile](../static/img/bank_reconcile.png)

The *Manual operation* tab allows to create a counterpart on any account,
and the reconcile models of the journal are available as buttons.

## Account reconcile

Access *Invoicing > Accounting > Reconcile*. All the possible
reconcile options will show and you will be able to reconcile properly.
You can access the same widget from accounts and Partners.

## Early payment discounts

Early payment discounts (cash discounts) defined on payment terms are applied
automatically:

- When the statement line is automatically matched with the journal item of an
  invoice and its amount is exactly the discounted amount, before the discount date.
- When you manually add the journal item of an invoice and the amount left on the
  statement line is exactly its discounted amount, before its discount date.

The invoices are then fully paid and the discount lines (discount and tax reduction,
depending on the payment term configuration) are generated on the early payment
discount accounts of the company, as done by the Register Payment wizard. These
accounts must be set in Invoicing / Configuration / Settings / Default Accounts.

The discount only applies to the first payment of an invoice: a partial payment
never gets a prorated discount.
