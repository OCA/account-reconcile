- On the Payment Provider, set *Payment Creation Mode* to
  *Statement Import*. Do not use this mode on a provider used for
  Point of Sale online payments: they need the payment created by Odoo.
- On the journal of the credit card statement, enable *Journal used
  for completion* and add the rule *Match from line name (based on payment
  transaction reference)*.
