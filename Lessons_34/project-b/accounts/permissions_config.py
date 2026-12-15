"""Single source of truth for groups and their permissions."""

from __future__ import annotations

MANAGERS = "Warehouse Managers"
OPERATORS = "Warehouse Operators"
SERVICES = "Service Clients"

# group -> {model: [permission codenames]}
GROUPS_PERMISSIONS: dict[str, dict[str, list[str]]] = {
    MANAGERS: {
        "stockitem": ["add_stockitem", "change_stockitem", "delete_stockitem", "view_stockitem", "receive_stock"],
        "reservation": ["view_reservation", "manage_reservations"],
        "stockmovement": ["view_stockmovement"],
    },
    OPERATORS: {
        "stockitem": ["view_stockitem", "receive_stock"],
        "reservation": ["view_reservation"],
        "stockmovement": ["view_stockmovement"],
    },
    # machine clients, e.g. ProjectA: may read stock and drive the reservation lifecycle only
    SERVICES: {
        "stockitem": ["view_stockitem"],
        "reservation": ["view_reservation", "manage_reservations"],
    },
}
