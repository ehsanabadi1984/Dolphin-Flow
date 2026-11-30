from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from workflow.models import (
    FormData,
    Workflow,
    WorkflowInstance,
    WorkflowInstanceEvent,
    WorkflowMembership,
    WorkflowPermission,
    WorkflowStep,
    WorkflowStepAssignmentHistory,
    WorkflowStepExecution,
    WorkflowTransition,
    WorkflowTransitionExecution,
)
from operator_panel.dashboard_services import DashboardService


User = get_user_model()


class DashboardPermissionContractTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="dashboard_permission_user",
            password="test-password",
        )
        self.other_user = User.objects.create_user(
            username="dashboard_permission_other",
            password="test-password",
        )

        self.workflow = Workflow.objects.create(
            name="Dashboard Permission Test",
            code="DASHBOARD_PERMISSION_TEST",
            is_active=True,
        )
        self.step = WorkflowStep.objects.create(
            workflow=self.workflow,
            name="Dashboard Step",
            code="DASHBOARD_PERMISSION_STEP",
            order=1,
            is_active=True,
            assigned_to=self.user,
        )

        WorkflowMembership.objects.create(
            workflow=self.workflow,
            user=self.user,
            role=WorkflowMembership.Role.EXECUTOR,
            is_active=True,
        )

        self.instance = WorkflowInstance.objects.create(
            workflow=self.workflow,
            current_step=self.step,
            started_by=self.other_user,
            status=WorkflowInstance.Status.ACTIVE,
        )

        FormData.objects.create(instance=self.instance)

    def add_permission(self, *, action, effect, user=None, role=None):
        return WorkflowPermission.objects.create(
            workflow=self.workflow,
            step=self.step,
            user=user,
            role=role,
            action=action,
            effect=effect,
        )

    def grant_view(self):
        self.add_permission(
            action=WorkflowPermission.Action.VIEW,
            effect=WorkflowPermission.Effect.ALLOW,
            user=self.user,
        )

    def grant_execute(self):
        self.add_permission(
            action=WorkflowPermission.Action.EXECUTE,
            effect=WorkflowPermission.Effect.ALLOW,
            user=self.user,
        )

    def accessible_ids(self):
        return set(
            DashboardService(self.user)
            ._accessible_active_queryset()
            .values_list("pk", flat=True)
        )

    def actionable_ids(self):
        return {
            item.pk
            for item in DashboardService(self.user)._pending_instances(
                assigned_only=True,
            )
        }

    def my_process_ids(self, user=None):
        return set(
            DashboardService(user or self.user)
            .my_processes_queryset()
            .values_list("pk", flat=True)
        )

    def test_membership_alone_does_not_make_instance_mine(self):
        self.assertNotIn(self.instance.pk, self.my_process_ids())

    def test_starter_sees_own_instance_without_form_data_or_active_membership(self):
        FormData.objects.filter(instance=self.instance).delete()
        self.instance.started_by = self.user
        self.instance.save(update_fields=["started_by"])
        WorkflowMembership.objects.filter(
            workflow=self.workflow,
            user=self.user,
        ).update(is_active=False)

        self.assertIn(self.instance.pk, self.my_process_ids())

    def test_current_or_historical_execution_assignee_sees_instance(self):
        WorkflowStepExecution.objects.create(
            instance=self.instance,
            workflow_step=self.step,
            performed_by=self.other_user,
            assigned_to=self.user,
        )

        self.assertIn(self.instance.pk, self.my_process_ids())

    def test_previous_assignee_from_assignment_history_sees_instance_without_membership(
        self,
    ):
        WorkflowMembership.objects.filter(
            workflow=self.workflow,
            user=self.user,
        ).update(is_active=False)
        WorkflowStepAssignmentHistory.objects.create(
            instance=self.instance,
            workflow_step=self.step,
            previous_assignee=self.user,
            new_assignee=self.other_user,
            source=WorkflowStepAssignmentHistory.Source.OVERRIDE,
        )

        self.assertIn(self.instance.pk, self.my_process_ids())

    def test_new_assignee_from_assignment_history_sees_instance_without_membership(self):
        WorkflowMembership.objects.filter(
            workflow=self.workflow,
            user=self.user,
        ).update(is_active=False)
        WorkflowStepAssignmentHistory.objects.create(
            instance=self.instance,
            workflow_step=self.step,
            previous_assignee=self.other_user,
            new_assignee=self.user,
            source=WorkflowStepAssignmentHistory.Source.OVERRIDE,
        )

        self.assertIn(self.instance.pk, self.my_process_ids())

    def test_event_assignee_snapshot_is_a_participation_signal(self):
        WorkflowMembership.objects.filter(
            workflow=self.workflow,
            user=self.user,
        ).update(is_active=False)
        WorkflowInstanceEvent.objects.create(
            instance=self.instance,
            workflow_step=self.step,
            event_type=WorkflowInstanceEvent.EventType.STEP_ENTERED,
            assigned_to=self.user,
            occurred_at=timezone.now(),
        )

        self.assertIn(self.instance.pk, self.my_process_ids())

    def test_administrative_override_actor_alone_is_not_a_participant(self):
        WorkflowInstanceEvent.objects.create(
            instance=self.instance,
            workflow_step=self.step,
            event_type=WorkflowInstanceEvent.EventType.OVERRIDE,
            actor=self.user,
            occurred_at=timezone.now(),
        )

        self.assertNotIn(self.instance.pk, self.my_process_ids())

    def test_assignment_changer_alone_is_not_a_participant(self):
        WorkflowStepAssignmentHistory.objects.create(
            instance=self.instance,
            workflow_step=self.step,
            previous_assignee=self.other_user,
            new_assignee=self.other_user,
            changed_by=self.user,
            source=WorkflowStepAssignmentHistory.Source.OVERRIDE,
        )

        self.assertNotIn(self.instance.pk, self.my_process_ids())

    def test_submitted_execution_assignee_remains_a_participant(self):
        WorkflowStepExecution.objects.create(
            instance=self.instance,
            workflow_step=self.step,
            performed_by=self.other_user,
            assigned_to=self.user,
            is_submitted=True,
        )

        self.assertIn(self.instance.pk, self.my_process_ids())

    def test_step_performer_and_completer_see_instance(self):
        execution = WorkflowStepExecution.objects.create(
            instance=self.instance,
            workflow_step=self.step,
            performed_by=self.user,
            completed_by=self.other_user,
            is_submitted=True,
        )
        self.assertIn(self.instance.pk, self.my_process_ids())

        execution.performed_by = self.other_user
        execution.completed_by = self.user
        execution.save(update_fields=["performed_by", "completed_by"])
        self.assertIn(self.instance.pk, self.my_process_ids())

    def test_transition_performer_sees_instance(self):
        next_step = WorkflowStep.objects.create(
            workflow=self.workflow,
            name="Next Step",
            code="DASHBOARD_PERMISSION_NEXT",
            order=2,
            is_active=True,
        )
        transition = WorkflowTransition.objects.create(
            workflow=self.workflow,
            from_step=self.step,
            to_step=next_step,
            name="Continue",
            code="DASHBOARD_PERMISSION_CONTINUE",
            is_active=True,
        )
        WorkflowTransitionExecution.objects.create(
            instance=self.instance,
            transition=transition,
            performed_by=self.user,
        )

        self.assertIn(self.instance.pk, self.my_process_ids())

    def test_view_permission_alone_does_not_make_instance_mine(self):
        self.grant_view()

        self.assertIn(self.instance.pk, self.accessible_ids())
        self.assertNotIn(self.instance.pk, self.my_process_ids())

    def test_my_processes_excludes_unrelated_non_member(self):
        outsider = User.objects.create_user(
            username="dashboard_permission_outsider",
            password="test-password",
        )

        self.assertNotIn(
            self.instance.pk,
            DashboardService(outsider).my_processes_queryset().values_list("pk", flat=True),
        )

    def test_membership_alone_does_not_grant_dashboard_view(self):
        self.assertNotIn(self.instance.pk, self.accessible_ids())

    def test_view_permission_makes_instance_visible_but_not_actionable(self):
        self.grant_view()

        self.assertIn(self.instance.pk, self.accessible_ids())
        self.assertNotIn(self.instance.pk, self.actionable_ids())

    def test_execute_without_view_does_not_make_instance_actionable(self):
        self.grant_execute()

        self.assertNotIn(self.instance.pk, self.accessible_ids())
        self.assertNotIn(self.instance.pk, self.actionable_ids())

    def test_view_and_execute_make_instance_actionable(self):
        self.grant_view()
        self.grant_execute()
        WorkflowStepExecution.objects.create(
            instance=self.instance,
            workflow_step=self.step,
            performed_by=self.other_user,
            assigned_to=self.user,
            is_submitted=False,
        )

        self.assertIn(self.instance.pk, self.accessible_ids())
        self.assertIn(self.instance.pk, self.actionable_ids())

    def test_explicit_view_deny_overrides_role_view_allow(self):
        self.add_permission(
            action=WorkflowPermission.Action.VIEW,
            effect=WorkflowPermission.Effect.ALLOW,
            role=WorkflowMembership.Role.EXECUTOR,
        )
        self.add_permission(
            action=WorkflowPermission.Action.VIEW,
            effect=WorkflowPermission.Effect.DENY,
            user=self.user,
        )

        self.assertNotIn(self.instance.pk, self.accessible_ids())

    def test_explicit_user_view_allow_overrides_role_view_deny(self):
        self.add_permission(
            action=WorkflowPermission.Action.VIEW,
            effect=WorkflowPermission.Effect.DENY,
            role=WorkflowMembership.Role.EXECUTOR,
        )
        self.add_permission(
            action=WorkflowPermission.Action.VIEW,
            effect=WorkflowPermission.Effect.ALLOW,
            user=self.user,
        )

        self.assertIn(self.instance.pk, self.accessible_ids())

    def test_owner_has_implicit_view_but_explicit_deny_still_blocks_it(self):
        self.instance.started_by = self.user
        self.instance.save(update_fields=["started_by"])

        self.assertIn(self.instance.pk, self.accessible_ids())

        self.add_permission(
            action=WorkflowPermission.Action.VIEW,
            effect=WorkflowPermission.Effect.DENY,
            user=self.user,
        )

        self.assertNotIn(self.instance.pk, self.accessible_ids())
