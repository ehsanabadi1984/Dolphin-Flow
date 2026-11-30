from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from workflow.models import (
    Workflow,
    WorkflowInstance,
    WorkflowMembership,
    WorkflowPermission,
    WorkflowStep,
    WorkflowTransition,
    WorkflowStepExecution,
)


User = get_user_model()


class PermissionIntegrationTests(TestCase):
    """HTTP-level integration tests for the workflow permission contract."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="permission-integration-user",
            password="test-password",
        )
        self.other_user = User.objects.create_user(
            username="permission-integration-other",
            password="test-password",
        )

        self.workflow = Workflow.objects.create(
            name="Permission Integration Workflow",
            code="PERMISSION_INTEGRATION_WF",
            is_active=True,
        )
        self.step_one = WorkflowStep.objects.create(
            workflow=self.workflow,
            name="Integration Step One",
            code="PERMISSION_INTEGRATION_STEP_ONE",
            order=1,
            is_active=True,
        )
        self.step_two = WorkflowStep.objects.create(
            workflow=self.workflow,
            name="Integration Step Two",
            code="PERMISSION_INTEGRATION_STEP_TWO",
            order=2,
            is_active=True,
        )
        self.transition = WorkflowTransition.objects.create(
            workflow=self.workflow,
            name="Integration Transition",
            code="PERMISSION_INTEGRATION_TRANSITION",
            from_step=self.step_one,
            to_step=self.step_two,
            is_active=True,
        )

        # A successful transition must also be able to assign its destination.
        self.step_two.assigned_to = self.other_user
        self.step_two.save(update_fields=["assigned_to"])

        WorkflowMembership.objects.create(
            workflow=self.workflow,
            user=self.user,
            role=WorkflowMembership.Role.EXECUTOR,
            is_active=True,
        )
        WorkflowMembership.objects.create(
            workflow=self.workflow,
            user=self.other_user,
            role=WorkflowMembership.Role.EXECUTOR,
            is_active=True,
        )

    def grant_permission(self, *, user, action, transition=None, step=None):
        return WorkflowPermission.objects.create(
            workflow=self.workflow,
            user=user,
            transition=transition,
            step=step,
            action=action,
            effect=WorkflowPermission.Effect.ALLOW,
        )

    def create_instance(self):
        instance = WorkflowInstance.objects.create(
            workflow=self.workflow,
            current_step=self.step_one,
            started_by=self.other_user,
            status=WorkflowInstance.Status.ACTIVE,
        )
        WorkflowStepExecution.objects.create(
            instance=instance,
            workflow_step=self.step_one,
            performed_by=self.other_user,
            assigned_to=self.user,
        )
        return instance

    def test_instance_endpoint_enforces_view_permission(self):
        instance = self.create_instance()
        self.client.force_login(self.user)

        response = self.client.get(
            reverse(
                "operator_panel:workflow_instance",
                args=[instance.pk],
            ),
        )

        self.assertEqual(response.status_code, 403)

        self.grant_permission(
            user=self.user,
            action=WorkflowPermission.Action.VIEW,
            step=self.step_one,
        )

        response = self.client.get(
            reverse(
                "operator_panel:workflow_instance",
                args=[instance.pk],
            ),
        )

        self.assertEqual(response.status_code, 200)

    def test_direct_instance_url_requires_participation_or_manage_permission(self):
        instance = WorkflowInstance.objects.create(
            workflow=self.workflow,
            current_step=self.step_one,
            started_by=self.other_user,
            status=WorkflowInstance.Status.ACTIVE,
        )
        self.client.force_login(self.user)
        detail_url = reverse(
            "operator_panel:workflow_instance",
            args=[instance.pk],
        )

        # A broad VIEW permission alone must not expose an unrelated instance.
        self.grant_permission(
            user=self.user,
            action=WorkflowPermission.Action.VIEW,
        )
        response = self.client.get(detail_url)
        self.assertEqual(response.status_code, 403)

        # Explicit workflow management permission is the administrative bypass.
        self.grant_permission(
            user=self.user,
            action=WorkflowPermission.Action.MANAGE,
        )
        response = self.client.get(detail_url)
        self.assertEqual(response.status_code, 200)

    def test_my_process_routes_require_instance_participation_not_membership(self):
        instance = WorkflowInstance.objects.create(
            workflow=self.workflow,
            current_step=self.step_one,
            started_by=self.other_user,
            status=WorkflowInstance.Status.ACTIVE,
        )
        self.client.force_login(self.user)

        detail_url = reverse(
            "operator_panel:workflow_instance",
            args=[instance.pk],
        )
        response = self.client.get(f"{detail_url}?source=my_processes")
        self.assertEqual(response.status_code, 403)

        response = self.client.get(
            reverse("operator_panel:dependent_field_options"),
            {
                "instance_id": instance.pk,
                "field_id": 999999,
                "source": "my_processes",
            },
        )
        self.assertEqual(response.status_code, 403)

        response = self.client.get(
            reverse("operator_panel:file_field_definitions", args=[instance.pk]),
        )
        self.assertEqual(response.status_code, 403)

        # A genuine execution responsibility on this instance grants the
        # historical My Processes read path even if the user did not start it.
        WorkflowStepExecution.objects.create(
            instance=instance,
            workflow_step=self.step_one,
            performed_by=self.other_user,
            assigned_to=self.user,
        )

        response = self.client.get(f"{detail_url}?source=my_processes")
        self.assertEqual(response.status_code, 200)

        response = self.client.get(
            reverse("operator_panel:dependent_field_options"),
            {
                "instance_id": instance.pk,
                "field_id": 999999,
                "source": "my_processes",
            },
        )
        self.assertEqual(response.status_code, 200)

        response = self.client.get(
            reverse("operator_panel:file_field_definitions", args=[instance.pk]),
        )
        self.assertEqual(response.status_code, 200)

    def test_transition_endpoint_rejects_execute_without_transition_permission(self):
        instance = self.create_instance()
        self.client.force_login(self.user)

        self.grant_permission(
            user=self.user,
            action=WorkflowPermission.Action.VIEW,
        )
        self.grant_permission(
            user=self.user,
            action=WorkflowPermission.Action.EXECUTE,
            step=self.step_one,
        )

        response = self.client.post(
            reverse(
                "operator_panel:execute_transition",
                args=[instance.pk, self.transition.pk],
            ),
        )

        self.assertEqual(response.status_code, 403)

        instance.refresh_from_db()
        self.assertEqual(instance.current_step_id, self.step_one.pk)

    def test_transition_endpoint_advances_instance_with_transition_permission(self):
        instance = self.create_instance()
        self.client.force_login(self.user)

        self.grant_permission(
            user=self.user,
            action=WorkflowPermission.Action.VIEW,
        )
        self.grant_permission(
            user=self.user,
            action=WorkflowPermission.Action.EXECUTE,
            step=self.step_one,
        )
        self.grant_permission(
            user=self.user,
            action=WorkflowPermission.Action.TRANSITION,
            transition=self.transition,
        )
        self.grant_permission(
            user=self.other_user,
            action=WorkflowPermission.Action.EXECUTE,
            step=self.step_two,
        )

        response = self.client.post(
            reverse(
                "operator_panel:execute_transition",
                args=[instance.pk, self.transition.pk],
            ),
        )

        self.assertEqual(response.status_code, 302)

        instance.refresh_from_db()
        self.assertEqual(instance.current_step_id, self.step_two.pk)
