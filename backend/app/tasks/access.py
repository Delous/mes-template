from fastapi import HTTPException

from sqlalchemy import and_, case, cast, false, or_, true
from sqlalchemy.dialects.postgresql import JSONB

from app.core.schema import UserPublic
from app.db.models.task import Task
from app.tasks.schema import UpdateTaskRequest
from app.tasks.status_model import OPERATOR_TASK_TYPES, TASK_STATUS_FLOW


VISIBLE_ACTIVE_STATUSES = {"waiting", "to_do", "in_progress", "blocked"}


def route_workstation_ids(task: Task) -> set[int]:
    if task.workstation_id is not None:
        return {task.workstation_id}
    return {step['workstation_id'] for route in (task.routes or []) for step in route['steps']}


def visible_task_filter(user: UserPublic):
    if user.role == "admin":
        return true()

    if user.role == "operator":
        return and_(
            Task.task_type.in_(OPERATOR_TASK_TYPES),
            or_(
                Task.workstation_id.in_(user.workstation_ids),
                and_(
                    Task.route_key.is_(None),
                    or_(false(), *[
                        cast(Task.routes, JSONB).contains([
                            {'steps': [{'workstation_id': workstation_id}]}
                        ])
                        for workstation_id in user.workstation_ids
                    ]),
                ),
            ),
            or_(
                and_(
                    Task.status == "in_progress",
                    Task.executor_id == user.id,
                ),
                and_(
                    Task.status.in_(["waiting", "to_do", "blocked"]),
                    Task.executor_id.is_(None),
                ),
            ),
        )

    if user.role == "reviewer":
        return and_(
            Task.task_type == "quality_review",
            Task.status.in_(VISIBLE_ACTIVE_STATUSES),
        )

    return false()


def can_view_task(user: UserPublic, task: Task) -> bool:
    if user.role == "admin":
        return True

    if task.status not in VISIBLE_ACTIVE_STATUSES:
        return False

    if user.role == "operator":
        if task.task_type not in OPERATOR_TASK_TYPES:
            return False
        if not route_workstation_ids(task).intersection(user.workstation_ids):
            return False
        if task.status == "in_progress":
            return task.executor_id == user.id
        return task.executor_id is None

    if user.role == "reviewer":
        return task.task_type == "quality_review"

    return False


def validate_update_task_status(
    user: UserPublic,
    task: Task,
    new_status: str,
) -> None:
    if new_status == "rejected":
        if user.role not in {"reviewer", "admin"} or task.task_type != "quality_review":
            raise HTTPException(status_code=403, detail="Task rejection is forbidden")
        if task.status not in {"to_do", "in_progress"}:
            raise HTTPException(status_code=403, detail="Task rejection is forbidden")
        return

    transition_rules = TASK_STATUS_FLOW.get(task.status, {}).get(new_status)
    if transition_rules is None:
        raise HTTPException(
            status_code=403,
            detail=f"Transition from {task.status} to {new_status} is forbidden",
        )

    if user.role not in transition_rules.get("roles", set()):
        raise HTTPException(
            status_code=403,
            detail=f"Transition from {task.status} to {new_status} is forbidden",
        )

    if user.role == "operator":
        if (
            task.task_type not in OPERATOR_TASK_TYPES
            or not route_workstation_ids(task).intersection(user.workstation_ids)
        ):
            raise HTTPException(status_code=403, detail="Task update is forbidden")

    if user.role == "reviewer" and task.task_type != "quality_review":
        raise HTTPException(status_code=403, detail="Task update is forbidden")


def validate_task_update_payload(
    user: UserPublic,
    task: Task,
    payload: UpdateTaskRequest,
) -> None:
    if payload.actual_quantity_delta is not None and task.task_type != "operation":
        raise HTTPException(
            status_code=422,
            detail="Actual quantity can be changed only for operation tasks",
        )

    if payload.status == "rejected" and payload.defect_quantity_delta is None:
        raise HTTPException(
            status_code=422,
            detail="Defect quantity is required when rejecting quality review",
        )

    if user.role not in {"operator", "admin"} and payload.actual_quantity_delta is not None:
        raise HTTPException(
            status_code=403,
            detail="Only operators and admins can set actual quantity",
        )

    if user.role not in {"reviewer", "admin"} and payload.defect_quantity_delta is not None:
        raise HTTPException(
            status_code=403,
            detail="Only reviewers and admins can set defect quantity",
        )

    if payload.defect_quantity_delta is not None and task.task_type != "quality_review":
        raise HTTPException(
            status_code=422,
            detail="Defect quantity can be changed only for quality review tasks",
        )

    if user.role not in {"reviewer", "admin"} and payload.comment is not None:
        raise HTTPException(
            status_code=403,
            detail="Only reviewers and admins can set review comment",
        )

    if (
        user.role in {"operator", "admin"}
        and task.task_type == "operation"
        and payload.status == "done"
        and payload.actual_quantity_delta is None
    ):
        raise HTTPException(
            status_code=422,
            detail="Actual quantity is required when completing an operation task",
        )


def task_status_order_expression():
    return case(
        (Task.status == "waiting_reservation", 0),
        (Task.status == "in_progress", 1),
        (Task.status == "waiting", 2),
        (Task.status == "to_do", 3),
        (Task.status == "blocked", 4),
        (Task.status == "done", 5),
        (Task.status == "cancelled", 6),
        else_=100,
    )
