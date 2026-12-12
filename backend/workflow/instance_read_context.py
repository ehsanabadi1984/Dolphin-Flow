from django.db.models import Q

from .permission_context import PermissionContext


def get_historical_view_step(
    *,
    instance,
    user,
    form,
    performed_by=None,
    assigned_to=None,
):
    """Return the newest submitted historical step visible to the user."""
    if form is None:
        return None

    executions = instance.step_executions.filter(is_submitted=True)
    if performed_by is not None:
        executions = executions.filter(performed_by=performed_by)
    if assigned_to is not None:
        # Legacy submitted executions predate execution-level assignment.
        # Keep their historical read path available only when the execution
        # has no recorded assignee and the step's legacy default matches.
        executions = executions.filter(
            Q(assigned_to=assigned_to)
            | Q(
                assigned_to__isnull=True,
                workflow_step__assigned_to=assigned_to,
            )
        )

    executions = executions.order_by(
        "-submitted_at",
        "-performed_at",
    ).select_related("workflow_step")

    for execution in executions:
        step = execution.workflow_step
        permission_context = PermissionContext.build(
            workflow=instance.workflow,
            form=form,
            step=step,
            user=user,
        )
        if (
            any(
                permission.can_view
                for permission in permission_context.normal_fields.values()
            )
            or any(
                permission.can_view
                for permission in permission_context.repeatable_fields.values()
            )
            or any(
                permission.can_view
                for permission in permission_context.groups.values()
            )
        ):
            return step

    return None
