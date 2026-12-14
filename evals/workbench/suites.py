"""All suites by name (crm is the CRM study's environment, unchanged). The code suite takes a sandbox backend: code (bubblewrap), code@podman, code@podman-runsc."""
from . import servicedesk, tracker, warehouse, code, crm

APPS = ("crm", "servicedesk", "tracker", "warehouse", "code")


def get(name):
    if name.startswith("code"):
        backend = name.split("@", 1)[1] if "@" in name else "bwrap"
        return code.suite(backend)
    return {"crm": crm.SUITE, "servicedesk": servicedesk.SUITE, "tracker": tracker.SUITE, "warehouse": warehouse.SUITE}[name]
