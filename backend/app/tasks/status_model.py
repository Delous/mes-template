USER_ROLES = {
    "admin",
    "operator",
    "reviewer",
}

TASK_TYPES = {"operation", "quality_review"}

TASK_STATUSES = {
    "waiting_reservation",
    "waiting",
    "to_do",
    "in_progress",
    "blocked",
    "done",
    "cancelled",
}

OPERATOR_TASK_TYPES = {"operation"}

TransitionRuleType = dict[str, set[str]]
StatusTransitionsType = dict[str, TransitionRuleType]
TaskStatusFlowType = dict[str, StatusTransitionsType]


TASK_STATUS_FLOW: TaskStatusFlowType = {
    "waiting_reservation": {"cancelled": {"roles": {"admin"}}},
    "waiting": {
        "cancelled": {
            "roles": {"admin"},
        },
    },
    "to_do": {
        "in_progress": {
            "roles": {"operator", "reviewer", "admin"},
        },
        "cancelled": {
            "roles": {"admin"},
        },
    },
    "in_progress": {
        "cancelled": {
            "roles": {"operator", "admin"},
        },
        "blocked": {
            "roles": {"admin"},
        },
        "done": {
            "roles": {"operator", "reviewer", "admin"},
        },
    },
    "blocked": {
        "in_progress": {
            "roles": {"operator", "admin"},
        },
        "cancelled": {
            "roles": {"admin"},
        },
    },
    "done": {},
    "cancelled": {},
}
