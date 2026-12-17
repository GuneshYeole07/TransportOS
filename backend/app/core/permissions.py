"""Permission catalogue and default role grants. Roles are stored in the DB; this is the seed source."""

PERMISSIONS = {
    "dashboard.view": "View operational dashboard",
    "orders.read": "View transport orders", "orders.write": "Create / edit / cancel orders",
    "trips.read": "View trips", "trips.write": "Plan trips, assign vehicle & driver", "trips.dispatch": "Dispatch & update trip lifecycle",
    "fleet.read": "View vehicles", "fleet.write": "Manage vehicles & maintenance",
    "drivers.read": "View drivers", "drivers.write": "Manage drivers & advances",
    "customers.read": "View customers", "customers.write": "Manage customers & billing requirements",
    "documents.read": "View documents", "documents.write": "Upload / generate documents", "documents.verify": "Verify / reject documents & OCR",
    "pod.submit": "Submit proof of delivery", "pod.verify": "Approve / reject PODs",
    "expenses.read": "View expenses", "expenses.submit": "Submit expenses", "expenses.approve": "Approve / reject expenses",
    "invoices.read": "View invoices", "invoices.write": "Create & update invoices", "invoices.cancel": "Cancel invoices / approve deductions",
    "collections.read": "View receivables & reminders", "collections.manage": "Send reminders, log responses, manage disputes",
    "collections.configure": "Configure reminder policies & templates",
    "payments.read": "View payments", "payments.record": "Record payments & import statements",
    "payments.reconcile": "Verify payments and approve allocations",
    "analytics.view": "Operational analytics", "profitability.view": "Trip profitability & margins",
    "settings.manage": "Company, branches & settings", "users.manage": "Manage users & roles",
    "integrations.manage": "Configure integrations", "audit.view": "View audit trail", "ai.use": "Use AI insights",
    "driver.app": "Driver mobile app (own trips only)", "customer.portal": "Customer portal (own records only)",
    "platform.admin": "Platform super administration",
}

ALL = set(PERMISSIONS) - {"driver.app", "customer.portal"}
OPS = {"dashboard.view", "orders.read", "orders.write", "trips.read", "trips.write", "trips.dispatch", "fleet.read",
       "fleet.write", "drivers.read", "drivers.write", "customers.read", "documents.read", "documents.write",
       "documents.verify", "pod.submit", "pod.verify", "expenses.read", "expenses.submit", "expenses.approve"}
FIN = {"invoices.read", "invoices.write", "invoices.cancel", "collections.read", "collections.manage",
       "collections.configure", "payments.read", "payments.record", "payments.reconcile", "customers.read",
       "customers.write"}

ROLES = {
    "super_admin": ("Super Administrator", "platform", ALL),
    "owner": ("Company Owner", "company", ALL - {"platform.admin"}),
    "branch_manager": ("Branch Manager", "branch", OPS | {"invoices.read", "collections.read", "payments.read",
                                                         "analytics.view", "profitability.view", "customers.write", "ai.use"}),
    "operations_manager": ("Operations Manager", "company", OPS | {"analytics.view", "invoices.read", "ai.use"}),
    "dispatcher": ("Dispatcher", "company", {"dashboard.view", "orders.read", "orders.write", "trips.read", "trips.write",
                                             "trips.dispatch", "fleet.read", "drivers.read", "customers.read",
                                             "documents.read", "documents.write", "pod.submit", "expenses.read",
                                             "expenses.submit"}),
    "accounts_manager": ("Accounts Manager", "company", FIN | {"dashboard.view", "expenses.read", "expenses.approve",
                                                               "documents.read", "documents.verify", "pod.verify",
                                                               "trips.read", "orders.read", "analytics.view",
                                                               "profitability.view", "audit.view", "ai.use",
                                                               "integrations.manage"}),
    "accountant": ("Accountant", "company", {"dashboard.view", "invoices.read", "invoices.write", "collections.read",
                                             "collections.manage", "payments.read", "payments.record", "expenses.read",
                                             "documents.read", "trips.read", "orders.read", "customers.read"}),
    "driver": ("Driver", "self", {"driver.app", "pod.submit", "expenses.submit"}),
    "customer": ("Customer", "customer", {"customer.portal"}),
}
