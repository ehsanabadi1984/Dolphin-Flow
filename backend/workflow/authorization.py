from django.core.exceptions import PermissionDenied
from django.db.models import Q

from .models import WorkflowPermission
from .history_permissions import HISTORY_ACTION


class WorkflowAuthorizationService:
    """
    Centralized authorization service for Workflow operations.

    Authorization is resolved using:
        1. Explicit user permission
        2. Role-based permission
        3. Instance-level implicit permissions
           (e.g. the user who started an instance
            may implicitly VIEW that instance)
        4. Deny by default

    Explicit DENY always overrides ALLOW
    at the same authorization level.
    """

    @staticmethod
    def has_permission(
        *,
        user,
        workflow,
        action,
        action_code=None,
        step=None,
        transition=None,
        instance=None,
    ):
        """
        Return True if the user is authorized to perform
        the requested action.

        When ``instance`` is provided and ``action`` is VIEW,
        the user who started the instance is implicitly
        authorized to view it — without requiring an
        explicit VIEW permission record.
        """

        # -----------------------------------------------------
        # 1. Basic user validation
        # -----------------------------------------------------

        if not user or not user.is_authenticated:
            return False

        if not user.is_active:
            return False

        if not workflow or not workflow.is_active:
            return False

        # -----------------------------------------------------
        # 2. Collect active workflow roles
        # -----------------------------------------------------

        roles = list(
            workflow.memberships.filter(
                user=user,
                is_active=True,
            ).values_list(
                "role",
                flat=True,
            )
        )

        # No membership means no workflow authorization.
        if not roles:
            return False

        # An instance VIEW grant must not expose every instance in a
        # workflow. Require genuine participation in this exact instance,
        # unless the user has explicit workflow-level MANAGE permission.
        # A configured VIEW DENY still takes precedence over that bypass.
        if action == WorkflowPermission.Action.VIEW and instance is not None:
            from .instance_participation import user_participates_in_instance

            if not user_participates_in_instance(user, instance):
                view_denials = WorkflowPermission.objects.filter(
                    workflow=workflow,
                    action=WorkflowPermission.Action.VIEW,
                    effect=WorkflowPermission.Effect.DENY,
                ).filter(
                    Q(step__isnull=True, transition__isnull=True)
                    | Q(step=step)
                )
                if (
                    view_denials.filter(user=user).exists()
                    or view_denials.filter(
                        role__in=roles,
                        user__isnull=True,
                    ).exists()
                ):
                    return False

                return WorkflowAuthorizationService.has_permission(
                    user=user,
                    workflow=workflow,
                    action=WorkflowPermission.Action.MANAGE,
                )

        # -----------------------------------------------------
        # 3. Base permission queryset
        # -----------------------------------------------------

        permissions = WorkflowPermission.objects.filter(
            workflow=workflow,
            action=action,
        )

        # -----------------------------------------------------
        # 4. Resolve action subtype
        # -----------------------------------------------------

        if action == WorkflowPermission.Action.STEP_ACTION:
            if not action_code:
                return False
            permissions = permissions.filter(
                action_code=action_code,
            )
        elif action_code is not None:
            return False

        # -----------------------------------------------------
        # 5. Resolve authorization scope
        # -----------------------------------------------------

        if transition is not None:

            if transition.workflow_id != workflow.id:
                return False

            permissions = permissions.filter(
                transition=transition,
            )

        elif step is not None:

            if step.workflow_id != workflow.id:
                return False

            permissions = permissions.filter(
                step=step,
            )

        else:
            permissions = permissions.filter(
                step__isnull=True,
                transition__isnull=True,
            )

        # -----------------------------------------------------
        # 6. Explicit user permissions
        # -----------------------------------------------------

        user_permissions = permissions.filter(
            user=user,
        )

        if user_permissions.filter(
            effect=WorkflowPermission.Effect.DENY,
        ).exists():
            return False

        if user_permissions.filter(
            effect=WorkflowPermission.Effect.ALLOW,
        ).exists():
            return True

        # -----------------------------------------------------
        # 7. Role-based permissions
        # -----------------------------------------------------

        role_permissions = permissions.filter(
            role__in=roles,
            user__isnull=True,
        )

        if role_permissions.filter(
            effect=WorkflowPermission.Effect.DENY,
        ).exists():
            return False

        if role_permissions.filter(
            effect=WorkflowPermission.Effect.ALLOW,
        ).exists():
            return True

        # -----------------------------------------------------
        # 8. Instance-level implicit permissions
        # -----------------------------------------------------
        #
        # The user who started a WorkflowInstance is
        # implicitly authorized to VIEW that specific
        # instance, without an explicit VIEW permission.
        #
        # This does NOT create a database record and
        # does NOT grant access to other instances.
        #
        # Explicit DENY (checked above in steps 5–6)
        # always takes precedence over this implicit
        # grant.

        if (
            action == WorkflowPermission.Action.VIEW
            and instance is not None
            and instance.started_by_id == user.pk
        ):
            return True

        # HISTORY is intentionally independent from VIEW.
        # There is no implicit HISTORY grant for an instance starter.

        # -----------------------------------------------------
        # 9. Deny by default
        # -----------------------------------------------------

        return False

    @staticmethod
    def get_users_with_step_action_permission(
        *,
        workflow,
        step,
        action_code,
    ):
        """Return active workflow members with effective STEP_ACTION permission."""
        if not workflow or not workflow.is_active:
            return []

        if not step or step.workflow_id != workflow.id:
            return []

        memberships = (
            workflow.memberships
            .filter(
                is_active=True,
                user__is_active=True,
            )
            .select_related("user")
        )

        return [
            membership.user
            for membership in memberships
            if WorkflowAuthorizationService.has_permission(
                user=membership.user,
                workflow=workflow,
                action=WorkflowPermission.Action.STEP_ACTION,
                action_code=action_code,
                step=step,
            )
        ]
    @staticmethod
    def get_users_with_step_execute_permission(
        *,
        workflow,
        step,
    ):
        """Return active workflow members with effective step-level EXECUTE permission."""
        if not workflow or not workflow.is_active:
            return []

        if not step or step.workflow_id != workflow.id:
            return []

        memberships = (
            workflow.memberships
            .filter(
                is_active=True,
                user__is_active=True,
            )
            .select_related("user")
        )

        return [
            membership.user
            for membership in memberships
            if WorkflowAuthorizationService.has_permission(
                user=membership.user,
                workflow=workflow,
                action=WorkflowPermission.Action.EXECUTE,
                step=step,
            )
        ]

    @staticmethod
    def require_permission(
        *,
        user,
        workflow,
        action,
        action_code=None,
        step=None,
        transition=None,
        instance=None,
    ):
        """
        Require authorization.

        Raises PermissionDenied when the user is not authorized.
        """

        allowed = WorkflowAuthorizationService.has_permission(
            user=user,
            workflow=workflow,
            action=action,
            action_code=action_code,
            step=step,
            transition=transition,
            instance=instance,
        )

        if not allowed:
            raise PermissionDenied(
                "کاربر اجازه انجام این عملیات را ندارد."
            )
            
        return True


    @staticmethod
    def get_startable_workflows(user):
        """
        Return a queryset of active Workflow objects
        that the user is authorized to start.

        A workflow is startable if:
          1. The workflow is active.
          2. The user has an active membership.
          3. The user has effective START permission
             (no explicit DENY overrides).
        """
        from .models import Workflow, WorkflowMembership

        if not user or not user.is_authenticated:
            return Workflow.objects.none()

        if not user.is_active:
            return Workflow.objects.none()

        # Get workflows where user has active membership.
        workflows = Workflow.objects.filter(
            is_active=True,
            memberships__user=user,
            memberships__is_active=True,
        ).distinct()

        startable = []

        for workflow in workflows:
            if WorkflowAuthorizationService.has_permission(
                user=user,
                workflow=workflow,
                action=WorkflowPermission.Action.START,
            ):
                startable.append(workflow.pk)

        return Workflow.objects.filter(pk__in=startable)

    @staticmethod
    def get_allowed_transitions(
        *,
        user,
        workflow,
        from_step,
    ):
        """
        Return active transitions from the given step
        that the user is authorized to execute.
        """

        transitions = (
            workflow.transitions
            .filter(
                from_step=from_step,
                is_active=True,
            )
            .select_related(
                "from_step",
                "to_step",
            )
        )

        return [
            transition
            for transition in transitions
            if WorkflowAuthorizationService.has_permission(
                user=user,
                workflow=workflow,
                action=WorkflowPermission.Action.TRANSITION,
                transition=transition,
            )
        ]