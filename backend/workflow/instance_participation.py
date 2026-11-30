"""Instance-scoped participation checks shared by detail and auxiliary endpoints."""

from django.db.models import Q

from .models import (
    WorkflowInstanceEvent,
    WorkflowStepAssignmentHistory,
    WorkflowStepExecution,
    WorkflowTransitionExecution,
)


def user_participates_in_instance(user, instance):
    """Return whether the user has a genuine participation signal on the instance.

    Workflow membership and VIEW permission are deliberately excluded. Audit
    actors who only changed routing or assignments are also excluded.
    """
    if not getattr(user, "is_authenticated", False):
        return False

    if instance.started_by_id == user.pk:
        return True

    if WorkflowStepExecution.objects.filter(instance_id=instance.pk).filter(
        Q(assigned_to=user)
        | Q(performed_by=user)
        | Q(completed_by=user)
    ).exists():
        return True

    if WorkflowStepAssignmentHistory.objects.filter(
        instance_id=instance.pk,
    ).filter(
        Q(previous_assignee=user)
        | Q(new_assignee=user)
    ).exists():
        return True

    if WorkflowInstanceEvent.objects.filter(
        instance_id=instance.pk,
        assigned_to=user,
    ).exists():
        return True

    return WorkflowTransitionExecution.objects.filter(
        instance_id=instance.pk,
        performed_by=user,
    ).exists()
