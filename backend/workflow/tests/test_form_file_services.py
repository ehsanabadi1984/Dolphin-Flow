from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.test import TestCase
from django.utils import timezone
from unittest.mock import patch
from django.urls import reverse

from workflow.form_draft_save_services import FormDraftSaveService
from workflow.form_file_models import FormFile, SharedFileAsset
from workflow.file_lifecycle_services import FileLifecycleService
from workflow.form_file_services import _replace_file, save_uploaded_form_files
import workflow.form_file_services as form_file_services
from workflow.models import (
    FieldAccess,
    FormData,
    FormDefinition,
    FormField,
    FormRepeatableGroup,
    FormSection,
    RepeatableGroupAccess,
    RepeatableRow,
    Workflow,
    WorkflowInstance,
    WorkflowMembership,
    WorkflowPermission,
    WorkflowStep,
    WorkflowStepExecution,
    FileShareMessage,
)
from django.contrib.auth import get_user_model


class RepeatableFilePersistenceTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(
            username="repeatable-file-user",
            password="password",
        )
        self.workflow = Workflow.objects.create(
            name="Repeatable File Workflow",
            code="REPEATABLE_FILE_WF",
        )
        self.step = WorkflowStep.objects.create(
            workflow=self.workflow,
            name="File Step",
            code="FILE_STEP",
            order=1,
        )
        self.form = FormDefinition.objects.create(
            workflow=self.workflow,
            name="File Form",
        )
        self.section = FormSection.objects.create(
            form=self.form,
            name="File Section",
            code="FILE_SECTION",
            order=1,
        )
        self.group = FormRepeatableGroup.objects.create(
            section=self.section,
            name="Items",
            code="items_file",
            order=1,
        )
        self.file_field = FormField.objects.create(
            section=self.section,
            repeatable_group=self.group,
            name="Attachment",
            code="attachment",
            label="Attachment",
            field_type=FormField.FieldType.FILE,
            is_required=False,
        )
        RepeatableGroupAccess.objects.create(
            group=self.group,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
            can_add=True,
            can_delete=True,
        )
        FieldAccess.objects.create(
            field=self.file_field,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
        )
        self.instance = WorkflowInstance.objects.create(
            workflow=self.workflow,
            current_step=self.step,
            started_by=self.user,
        )
        WorkflowStepExecution.objects.create(
            instance=self.instance,
            workflow_step=self.step,
            performed_by=self.user,
            assigned_to=self.user,
        )
        self.form_data = FormData.objects.create(
            instance=self.instance,
            data={},
        )
        WorkflowMembership.objects.create(
            workflow=self.workflow,
            user=self.user,
            role=WorkflowMembership.Role.EXECUTOR,
            is_active=True,
        )

        WorkflowPermission.objects.create(
            workflow=self.workflow,
            role=WorkflowMembership.Role.EXECUTOR,
            action=WorkflowPermission.Action.EXECUTE,
            step=self.step,
            effect=WorkflowPermission.Effect.ALLOW,
        )

    def _save(self, submitted_data):
        return FormDraftSaveService.save(
            instance=self.instance,
            step=self.step,
            user=self.user,
            submitted_data=submitted_data,
            edit_mode=True,
        )

    def _upload(self, name):
        return SimpleUploadedFile(
            name,
            b"file-content",
            content_type="text/plain",
        )

    def test_existing_unchanged_repeatable_row_uses_canonical_row_pk(self):
        row = RepeatableRow.objects.create(
            instance=self.instance,
            group=self.group,
            row_order=0,
        )

        result = self._save(
            submitted_data={
                "items_file": [
                    {
                        "row_id": row.pk,
                    },
                ],
            },
        )

        save_uploaded_form_files(
            instance=self.instance,
            user=self.user,
            submitted_files={
                "items_file_0_attachment": self._upload("existing.txt"),
            },
            save_result=result,
        )

        form_file = FormFile.objects.get(
            form_data=self.form_data,
            field=self.file_field,
        )
        self.assertEqual(form_file.row_id, str(row.pk))
        self.assertNotEqual(form_file.row_id, "")

    def test_new_repeatable_row_uses_created_row_pk(self):
        result = self._save(
            submitted_data={
                "items_file": [
                    {},
                ],
            },
        )

        row = RepeatableRow.objects.get(
            instance=self.instance,
            group=self.group,
        )

        save_uploaded_form_files(
            instance=self.instance,
            user=self.user,
            submitted_files={
                "items_file_0_attachment": self._upload("new.txt"),
            },
            save_result=result,
        )

        form_file = FormFile.objects.get(
            form_data=self.form_data,
            field=self.file_field,
        )
        self.assertEqual(form_file.row_id, str(row.pk))

    def test_new_nested_repeatable_row_uses_child_row_pk_for_file(self):
        child_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=self.group,
            name="Child Items",
            code="child_items_file",
            order=2,
        )
        child_file_field = FormField.objects.create(
            section=self.section,
            repeatable_group=child_group,
            name="Child Attachment",
            code="child_attachment",
            label="Child Attachment",
            field_type=FormField.FieldType.FILE,
            is_required=False,
        )
        RepeatableGroupAccess.objects.create(
            group=child_group,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
            can_add=True,
            can_delete=True,
        )
        FieldAccess.objects.create(
            field=child_file_field,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
        )

        result = self._save(
            submitted_data={
                "items_file": [
                    {
                        "child_items_file": [
                            {},
                        ],
                    },
                ],
            },
        )

        parent_row = RepeatableRow.objects.get(
            instance=self.instance,
            group=self.group,
        )
        child_row = RepeatableRow.objects.get(
            instance=self.instance,
            group=child_group,
            parent_row=parent_row,
        )

        save_uploaded_form_files(
            instance=self.instance,
            user=self.user,
            submitted_files={
                "items_file_0_child_items_file_0_child_attachment": self._upload("nested.txt"),
            },
            save_result=result,
        )

        form_file = FormFile.objects.get(
            form_data=self.form_data,
            field=child_file_field,
        )
        self.assertEqual(form_file.row_id, str(child_row.pk))
        self.assertNotEqual(form_file.row_id, str(parent_row.pk))


    def test_nested_files_resolve_child_row_pk_across_multiple_parent_rows(self):
        child_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=self.group,
            name="Child Items",
            code="child_items_file_multi",
            order=2,
        )
        child_file_field = FormField.objects.create(
            section=self.section,
            repeatable_group=child_group,
            name="Child Attachment",
            code="child_attachment",
            label="Child Attachment",
            field_type=FormField.FieldType.FILE,
            is_required=False,
        )
        RepeatableGroupAccess.objects.create(
            group=child_group,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
            can_add=True,
            can_delete=True,
        )
        FieldAccess.objects.create(
            field=child_file_field,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
        )

        result = self._save(
            submitted_data={
                "items_file": [
                    {
                        "child_items_file_multi": [{}, {}],
                    },
                    {
                        "child_items_file_multi": [{}, {}],
                    },
                ],
            },
        )

        parent_rows = list(
            RepeatableRow.objects.filter(
                instance=self.instance,
                group=self.group,
                parent_row__isnull=True,
            ).order_by("row_order", "pk")
        )
        self.assertEqual(len(parent_rows), 2)

        child_rows = list(
            RepeatableRow.objects.filter(
                instance=self.instance,
                group=child_group,
            ).order_by("parent_row_id", "row_order", "pk")
        )
        self.assertEqual(len(child_rows), 4)

        save_uploaded_form_files(
            instance=self.instance,
            user=self.user,
            submitted_files={
                "items_file_0_child_items_file_multi_0_child_attachment": self._upload("nested-0-0.txt"),
                "items_file_0_child_items_file_multi_1_child_attachment": self._upload("nested-0-1.txt"),
                "items_file_1_child_items_file_multi_0_child_attachment": self._upload("nested-1-0.txt"),
                "items_file_1_child_items_file_multi_1_child_attachment": self._upload("nested-1-1.txt"),
            },
            save_result=result,
        )

        files = list(
            FormFile.objects.filter(
                form_data=self.form_data,
                field=child_file_field,
            ).order_by("row_id")
        )
        self.assertEqual(len(files), 4)
        self.assertEqual(
            {item.row_id for item in files},
            {str(row.pk) for row in child_rows},
        )
        self.assertTrue(
            {str(row.pk) for row in child_rows}.isdisjoint(
                {str(row.pk) for row in parent_rows}
            )
        )


    def test_nested_files_use_parent_context_in_http_field_names(self):
        child_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=self.group,
            name="Child Items",
            code="child_items_file_context",
            order=2,
        )
        child_file_field = FormField.objects.create(
            section=self.section,
            repeatable_group=child_group,
            name="Child Attachment",
            code="child_attachment",
            label="Child Attachment",
            field_type=FormField.FieldType.FILE,
            is_required=False,
        )
        RepeatableGroupAccess.objects.create(
            group=child_group,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
            can_add=True,
            can_delete=True,
        )
        FieldAccess.objects.create(
            field=child_file_field,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
        )

        result = self._save(
            submitted_data={
                "items_file": [
                    {"child_items_file_context": [{}]},
                    {"child_items_file_context": [{}]},
                ],
            },
        )

        parent_rows = list(
            RepeatableRow.objects.filter(
                instance=self.instance,
                group=self.group,
                parent_row__isnull=True,
            ).order_by("row_order", "pk")
        )
        child_rows = list(
            RepeatableRow.objects.filter(
                instance=self.instance,
                group=child_group,
            ).order_by("parent_row_id", "row_order", "pk")
        )
        self.assertEqual(len(parent_rows), 2)
        self.assertEqual(len(child_rows), 2)
        self.assertEqual(
            [row.parent_row_id for row in child_rows],
            [row.pk for row in parent_rows],
        )

        save_uploaded_form_files(
            instance=self.instance,
            user=self.user,
            submitted_files={
                "items_file_0_child_items_file_context_0_child_attachment":
                    self._upload("parent-0-child.txt"),
                "items_file_1_child_items_file_context_0_child_attachment":
                    self._upload("parent-1-child.txt"),
            },
            save_result=result,
        )

        files = list(
            FormFile.objects.filter(
                form_data=self.form_data,
                field=child_file_field,
            ).order_by("row_id")
        )

        self.assertEqual(len(files), 2)
        self.assertEqual(
            {item.row_id for item in files},
            {str(row.pk) for row in child_rows},
        )
        self.assertEqual(
            {
                item.row_id: item.original_name
                for item in files
            },
            {
                str(child_rows[0].pk): "parent-0-child.txt",
                str(child_rows[1].pk): "parent-1-child.txt",
            },
        )


    def test_new_grandchild_repeatable_row_uses_grandchild_row_pk_for_file(self):
        child_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=self.group,
            name="Child Items",
            code="child_items_file_grandchild",
            order=2,
        )
        grandchild_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=child_group,
            name="Grandchild Items",
            code="grandchild_items_file",
            order=3,
        )
        grandchild_file_field = FormField.objects.create(
            section=self.section,
            repeatable_group=grandchild_group,
            name="Grandchild Attachment",
            code="grandchild_attachment",
            label="Grandchild Attachment",
            field_type=FormField.FieldType.FILE,
            is_required=False,
        )
        for group in (child_group, grandchild_group):
            RepeatableGroupAccess.objects.create(
                group=group,
                step=self.step,
                user=self.user,
                can_view=True,
                can_edit=True,
                can_add=True,
                can_delete=True,
            )
        FieldAccess.objects.create(
            field=grandchild_file_field,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
        )

        result = self._save(
            submitted_data={
                "items_file": [
                    {
                        "child_items_file_grandchild": [
                            {
                                "grandchild_items_file": [
                                    {},
                                ],
                            },
                        ],
                    },
                ],
            },
        )

        parent_row = RepeatableRow.objects.get(
            instance=self.instance,
            group=self.group,
            parent_row__isnull=True,
        )
        child_row = RepeatableRow.objects.get(
            instance=self.instance,
            group=child_group,
            parent_row=parent_row,
        )
        grandchild_row = RepeatableRow.objects.get(
            instance=self.instance,
            group=grandchild_group,
            parent_row=child_row,
        )

        save_uploaded_form_files(
            instance=self.instance,
            user=self.user,
            submitted_files={
                (
                    "items_file_0_child_items_file_grandchild_0_"
                    "grandchild_items_file_0_grandchild_attachment"
                ): self._upload("grandchild.txt"),
            },
            save_result=result,
        )

        form_file = FormFile.objects.get(
            form_data=self.form_data,
            field=grandchild_file_field,
        )
        self.assertEqual(form_file.row_id, str(grandchild_row.pk))
        self.assertNotEqual(form_file.row_id, str(child_row.pk))
        self.assertNotEqual(form_file.row_id, str(parent_row.pk))


    def test_my_processes_keeps_historical_file_visible_and_downloadable(self):
        next_step = WorkflowStep.objects.create(
            workflow=self.workflow,
            name="Next Step",
            code="NEXT_FILE_STEP",
            order=2,
        )
        previous_execution = WorkflowStepExecution.objects.get(
            instance=self.instance,
            workflow_step=self.step,
        )
        previous_execution.assigned_to = self.user
        previous_execution.is_submitted = True
        previous_execution.submitted_at = timezone.now()
        previous_execution.save(
            update_fields=["assigned_to", "is_submitted", "submitted_at"]
        )
        self.instance.current_step = next_step
        self.instance.save(update_fields=["current_step"])

        row = RepeatableRow.objects.create(
            instance=self.instance,
            group=self.group,
            row_order=0,
        )
        form_file = FormFile.objects.create(
            form_data=self.form_data,
            field=self.file_field,
            row_id=str(row.pk),
            file=self._upload("historical-invoice.txt"),
            original_name="historical-invoice.txt",
            file_size=len(b"file-content"),
            content_type="text/plain",
            uploaded_by=self.user,
        )
        normal_file_field = FormField.objects.create(
            section=self.section,
            name="Invoice",
            code="invoice",
            label="Invoice",
            field_type=FormField.FieldType.FILE,
            is_required=False,
        )
        FieldAccess.objects.create(
            field=normal_file_field,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
        )
        normal_file = FormFile.objects.create(
            form_data=self.form_data,
            field=normal_file_field,
            row_id="",
            file=self._upload("normal-historical-invoice.txt"),
            original_name="normal-historical-invoice.txt",
            file_size=len(b"file-content"),
            content_type="text/plain",
            uploaded_by=self.user,
        )

        self.client.force_login(self.user)
        response = self.client.get(
            reverse(
                "operator_panel:file_field_definitions",
                args=[self.instance.pk],
            ),
            {"source": "my_processes"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        group_payload = next(
            item for item in payload["groups"]
            if item["code"] == self.group.code
        )
        self.assertEqual(group_payload["files"][0]["id"], form_file.pk)
        self.assertIn("source=my_processes", group_payload["files"][0]["url"])
        self.assertEqual(payload["fields"][0]["file"]["id"], normal_file.pk)
        self.assertIn("source=my_processes", payload["fields"][0]["file"]["url"])

        for file_url in (
            group_payload["files"][0]["url"],
            payload["fields"][0]["file"]["url"],
        ):
            download_response = self.client.get(file_url)
            self.assertEqual(download_response.status_code, 200)
            self.assertEqual(
                b"".join(download_response.streaming_content),
                b"file-content",
            )

    def test_repeatable_file_definition_exposes_ui_contract(self):
        row = RepeatableRow.objects.create(
            instance=self.instance,
            group=self.group,
            row_order=0,
        )
        form_file = FormFile.objects.create(
            form_data=self.form_data,
            field=self.file_field,
            row_id=str(row.pk),
            file=self._upload("contract.txt"),
            original_name="contract.txt",
            file_size=len(b"file-content"),
            content_type="text/plain",
            uploaded_by=self.user,
        )

        self.client.force_login(self.user)
        response = self.client.get(
            reverse(
                "operator_panel:file_field_definitions",
                args=[self.instance.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        group_payload = next(
            item for item in payload["groups"]
            if item["code"] == self.group.code
        )

        self.assertEqual(
            group_payload["fields"],
            [{
                "field_id": self.file_field.pk,
                "code": self.file_field.code,
                "label": self.file_field.label,
                "editable": True,
                "shareable": False,
                "required": False,
                "column_index": 0,
            }],
        )
        self.assertFalse(group_payload["is_table"])
        self.assertEqual(
            group_payload["files"],
            [{
                "field_code": self.file_field.code,
                "row_id": str(row.pk),
                "row_index": 0,
                "input_name": f"{self.group.code}_0_{self.file_field.code}",
                "id": form_file.pk,
                "name": "contract.txt",
                "url": reverse(
                    "operator_panel:download_form_file",
                    args=[form_file.pk],
                ),
                "delete_url": reverse(
                    "operator_panel:delete_form_file",
                    args=[form_file.pk],
                ),
            }],
        )

    def test_repeatable_file_definition_preserves_field_edit_and_required_flags(self):
        self.file_field.is_required = True
        self.file_field.save(update_fields=["is_required"])
        FieldAccess.objects.filter(
            field=self.file_field,
            step=self.step,
            user=self.user,
        ).update(can_edit=False)

        self.client.force_login(self.user)
        response = self.client.get(
            reverse(
                "operator_panel:file_field_definitions",
                args=[self.instance.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        group_payload = next(
            item for item in payload["groups"]
            if item["code"] == self.group.code
        )
        self.assertFalse(group_payload["fields"][0]["editable"])
        self.assertTrue(group_payload["fields"][0]["required"])

    def test_repeatable_file_definition_omits_file_group_when_field_is_not_viewable(self):
        FieldAccess.objects.filter(
            field=self.file_field,
            step=self.step,
            user=self.user,
        ).update(can_view=False, can_edit=False)

        self.client.force_login(self.user)
        response = self.client.get(
            reverse(
                "operator_panel:file_field_definitions",
                args=[self.instance.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertFalse(
            any(
                item["code"] == self.group.code
                for item in payload["groups"]
            )
        )

    def test_repeatable_table_file_definition_uses_visible_column_index(self):
        self.file_field.order = 1
        self.file_field.save(update_fields=["order"])
        FormField.objects.create(
            section=self.section,
            repeatable_group=self.group,
            name="Name",
            code="name",
            label="Name",
            field_type=FormField.FieldType.TEXT,
            order=0,
        )
        name_field = FormField.objects.get(
            repeatable_group=self.group,
            code="name",
        )
        FieldAccess.objects.create(
            field=name_field,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
        )
        row = RepeatableRow.objects.create(
            instance=self.instance,
            group=self.group,
            row_order=0,
        )
        form_file = FormFile.objects.create(
            form_data=self.form_data,
            field=self.file_field,
            row_id=str(row.pk),
            file=self._upload("table-contract.txt"),
            original_name="table-contract.txt",
            file_size=len(b"file-content"),
            content_type="text/plain",
            uploaded_by=self.user,
        )
        self.group.display_type = FormRepeatableGroup.DisplayType.TABLE
        self.group.save(update_fields=["display_type"])

        self.client.force_login(self.user)
        response = self.client.get(
            reverse(
                "operator_panel:file_field_definitions",
                args=[self.instance.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        group_payload = next(
            item for item in payload["groups"]
            if item["code"] == self.group.code
        )
        self.assertTrue(group_payload["is_table"])
        self.assertEqual(
            group_payload["fields"][0]["column_index"],
            1,
        )
        self.assertEqual(
            group_payload["files"][0]["row_id"],
            str(row.pk),
        )
        self.assertEqual(
            group_payload["files"][0]["input_name"],
            "items_file_0_attachment",
        )
        self.assertEqual(
            group_payload["files"][0]["id"],
            form_file.pk,
        )



class NestedRepeatableFileValidationTests(RepeatableFilePersistenceTests):
    def _create_nested_required_file_field(self):
        child_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=self.group,
            name="Child Items",
            code="child_items_file_validation",
            order=2,
        )
        grandchild_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=child_group,
            name="Grandchild Items",
            code="grandchild_items_file_validation",
            order=3,
        )
        field = FormField.objects.create(
            section=self.section,
            repeatable_group=grandchild_group,
            name="Grandchild Attachment",
            code="grandchild_attachment",
            label="Grandchild Attachment",
            field_type=FormField.FieldType.FILE,
            is_required=True,
        )
        for group in (child_group, grandchild_group):
            RepeatableGroupAccess.objects.create(
                group=group,
                step=self.step,
                user=self.user,
                can_view=True,
                can_edit=True,
                can_add=True,
                can_delete=True,
            )
        FieldAccess.objects.create(
            field=field,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
        )
        return child_group, grandchild_group, field

    def _nested_submitted_data(self):
        return {
            "items_file_0__id": "",
            "items_file_0_child_items_file_validation_0__id": "",
            "items_file_0_child_items_file_validation_0_grandchild_items_file_validation_0__id": "",
        }

    def test_nested_required_file_accepts_canonical_upload_path(self):
        _, grandchild_group, field = self._create_nested_required_file_field()

        form_file_services.validate_uploaded_files(
            instance=self.instance,
            user=self.user,
            submitted_data=self._nested_submitted_data(),
            submitted_files={
                (
                    "items_file_0_child_items_file_validation_0_"
                    "grandchild_items_file_validation_0_grandchild_attachment"
                ): self._upload("nested-validation.txt"),
            },
        )

        self.assertEqual(field.repeatable_group_id, grandchild_group.pk)

    def test_nested_required_file_reports_missing_canonical_upload(self):
        _, grandchild_group, field = self._create_nested_required_file_field()

        with self.assertRaises(ValidationError) as raised:
            form_file_services.validate_uploaded_files(
                instance=self.instance,
                user=self.user,
                submitted_data=self._nested_submitted_data(),
                submitted_files={},
            )

        errors = raised.exception.validation_errors
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["group_code"], grandchild_group.code)
        self.assertEqual(errors[0]["field_code"], field.code)
        self.assertEqual(errors[0]["item_index"], 0)



class DirectFormFileDeletionTests(RepeatableFilePersistenceTests):
    def _create_form_file(self, name="direct-delete.txt"):
        return FormFile.objects.create(
            form_data=self.form_data,
            field=self.file_field,
            row_id="direct-delete-row",
            file=self._upload(name),
            original_name=name,
            file_size=len(b"file-content"),
            content_type="text/plain",
            uploaded_by=self.user,
        )

    def test_delete_endpoint_removes_storage_after_transaction_commit(self):
        form_file = self._create_form_file()
        file_name = form_file.file.name

        self.client.force_login(self.user)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse(
                    "operator_panel:delete_form_file",
                    args=[form_file.pk],
                )
            )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(FormFile.objects.filter(pk=form_file.pk).exists())
        self.assertFalse(default_storage.exists(file_name))

    def test_delete_endpoint_keeps_storage_when_database_delete_rolls_back(self):
        form_file = self._create_form_file("direct-delete-rollback.txt")
        file_name = form_file.file.name

        self.client.force_login(self.user)
        with patch.object(
            FormFile,
            "delete",
            autospec=True,
            side_effect=RuntimeError("forced delete failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    reverse(
                        "operator_panel:delete_form_file",
                        args=[form_file.pk],
                    )
                )

        self.assertTrue(FormFile.objects.filter(pk=form_file.pk).exists())
        self.assertTrue(default_storage.exists(file_name))

    def _make_shared_message(self, form_file, recipient_suffix):
        recipient = get_user_model().objects.create_user(
            username=f"share-retention-{recipient_suffix}",
            password="password",
        )
        asset, _ = FileLifecycleService.get_or_create_asset(form_file)
        return FileShareMessage.objects.create(
            asset=asset,
            sender=self.user,
            recipient=recipient,
            workflow_instance=self.instance,
            workflow_step=self.step,
        )

    def _create_shared_test_file(self, name, row_id="lifecycle-row"):
        return FormFile.objects.create(
            form_data=self.form_data,
            field=self.file_field,
            row_id=row_id,
            file=self._upload(name),
            original_name=name,
            file_size=len(b"file-content"),
            content_type="text/plain",
            uploaded_by=self.user,
        )

    def test_three_recipients_share_one_file_until_all_active_messages_end(self):
        form_file = self._create_shared_test_file("three-recipients.txt")
        file_name = form_file.file.name
        messages = [
            self._make_shared_message(form_file, suffix)
            for suffix in ("one", "two", "three")
        ]
        self.assertEqual(SharedFileAsset.objects.count(), 1)
        self.assertEqual(FileShareMessage.objects.count(), 3)

        messages[0].status = FileShareMessage.Status.CANCELLED
        messages[0].cancelled_at = timezone.now()
        with self.captureOnCommitCallbacks(execute=True):
            messages[0].save()
        self.assertTrue(default_storage.exists(file_name))

        with self.captureOnCommitCallbacks(execute=True):
            FileLifecycleService.delete_form_file(form_file)
        self.assertTrue(default_storage.exists(file_name))

        for message in messages[1:]:
            message.status = FileShareMessage.Status.CANCELLED
            message.cancelled_at = timezone.now()
            with self.captureOnCommitCallbacks(execute=True):
                message.save()

        self.assertFalse(default_storage.exists(file_name))

    def test_completed_message_keeps_file_after_form_reference_is_removed(self):
        form_file = self._create_shared_test_file("completed-shared.txt")
        file_name = form_file.file.name
        message = self._make_shared_message(form_file, "completed")
        message.status = FileShareMessage.Status.COMPLETED
        message.completed_at = timezone.now()
        message.save()

        with self.captureOnCommitCallbacks(execute=True):
            FileLifecycleService.delete_form_file(form_file)

        self.assertTrue(default_storage.exists(file_name))
        self.assertEqual(message.asset.messages.get().status, FileShareMessage.Status.COMPLETED)

    def test_last_cancelled_message_keeps_file_while_form_still_references_it(self):
        form_file = self._create_shared_test_file("cancelled-still-in-form.txt")
        file_name = form_file.file.name
        message = self._make_shared_message(form_file, "still-in-form")

        message.status = FileShareMessage.Status.CANCELLED
        message.cancelled_at = timezone.now()
        with self.captureOnCommitCallbacks(execute=True):
            message.save()

        self.assertTrue(default_storage.exists(file_name))
        with self.captureOnCommitCallbacks(execute=True):
            FileLifecycleService.delete_form_file(form_file)
        self.assertFalse(default_storage.exists(file_name))

    def test_expired_message_releases_detached_file(self):
        form_file = self._create_shared_test_file("expired-detached.txt")
        file_name = form_file.file.name
        message = self._make_shared_message(form_file, "expired")
        with self.captureOnCommitCallbacks(execute=True):
            FileLifecycleService.delete_form_file(form_file)
        self.assertTrue(default_storage.exists(file_name))

        message.status = FileShareMessage.Status.EXPIRED
        message.expires_at = timezone.now()
        with self.captureOnCommitCallbacks(execute=True):
            message.save()

        self.assertFalse(default_storage.exists(file_name))

    def test_repeatable_row_file_deletion_preserves_active_share(self):
        form_file = self._create_shared_test_file("repeatable-shared.txt", row_id="row-shared")
        file_name = form_file.file.name
        self._make_shared_message(form_file, "repeatable")

        with self.captureOnCommitCallbacks(execute=True):
            FormFile.delete_for_row(
                form_data=self.form_data,
                row_id="row-shared",
            )

        self.assertFalse(FormFile.objects.filter(pk=form_file.pk).exists())
        self.assertTrue(default_storage.exists(file_name))

    def test_replacing_form_file_preserves_original_shared_object(self):
        old = self._create_shared_test_file("replace-shared-old.txt")
        old_name = old.file.name
        asset, _ = FileLifecycleService.get_or_create_asset(old)
        self._make_shared_message(old, "replace")

        with self.captureOnCommitCallbacks(execute=True):
            _replace_file(
                form_data=self.form_data,
                field=self.file_field,
                row_id="lifecycle-row",
                upload=self._upload("replace-shared-new.txt"),
                user=self.user,
            )

        old.refresh_from_db()
        asset.refresh_from_db()
        self.assertNotEqual(old.file.name, old_name)
        self.assertTrue(default_storage.exists(old_name))
        self.assertIsNone(asset.form_file_id)
        self.assertEqual(asset.storage_name, old_name)


class FormFileRowLifecycleTests(RepeatableFilePersistenceTests):
    def test_delete_for_row_deletes_storage_after_transaction_commit(self):
        form_file = FormFile.objects.create(
            form_data=self.form_data,
            field=self.file_field,
            row_id="row-1",
            file=self._upload("row-delete.txt"),
            original_name="row-delete.txt",
            file_size=len(b"file-content"),
            content_type="text/plain",
            uploaded_by=self.user,
        )

        file_name = form_file.file.name
        self.assertTrue(default_storage.exists(file_name))

        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            FormFile.delete_for_row(
                form_data=self.form_data,
                row_id="row-1",
            )

        self.assertEqual(len(callbacks), 1)
        self.assertFalse(FormFile.objects.filter(pk=form_file.pk).exists())
        self.assertFalse(default_storage.exists(file_name))

    def test_create_file_persists_storage_on_commit(self):
        with self.captureOnCommitCallbacks(execute=True):
            _replace_file(
                form_data=self.form_data,
                field=self.file_field,
                row_id="create-1",
                upload=self._upload("create-success.txt"),
                user=self.user,
            )

        form_file = FormFile.objects.get(
            form_data=self.form_data,
            field=self.file_field,
            row_id="create-1",
        )
        self.assertTrue(default_storage.exists(form_file.file.name))

    def test_batch_file_failure_cleans_previous_storage_writes(self):
        first_field = FormField.objects.create(
            section=self.section,
            name="First Attachment",
            code="first_attachment",
            label="First Attachment",
            field_type=FormField.FieldType.FILE,
            is_required=False,
            order=3,
        )
        second_field = FormField.objects.create(
            section=self.section,
            name="Second Attachment",
            code="second_attachment",
            label="Second Attachment",
            field_type=FormField.FieldType.FILE,
            is_required=False,
            order=4,
        )

        original_replace = form_file_services._replace_file
        call_count = {"value": 0}
        stored_names = []

        def replace_then_fail(*args, **kwargs):
            call_count["value"] += 1
            original_replace(*args, **kwargs)
            form_file = FormFile.objects.order_by("-pk").first()
            if form_file and form_file.file:
                stored_names.append(form_file.file.name)
            if call_count["value"] == 2:
                raise RuntimeError("forced batch failure")

        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                with patch.object(
                    form_file_services,
                    "_replace_file",
                    side_effect=replace_then_fail,
                ):
                    save_uploaded_form_files(
                        instance=self.instance,
                        user=self.user,
                        submitted_files={
                            "first_attachment": self._upload("batch-first.txt"),
                            "second_attachment": self._upload("batch-second.txt"),
                        },
                    )

        self.assertFalse(
            FormFile.objects.filter(
                form_data=self.form_data,
                field__in=[first_field, second_field],
            ).exists()
        )
        self.assertEqual(len(stored_names), 2)
        for file_name in stored_names:
            self.assertFalse(default_storage.exists(file_name))

    def test_create_file_cleans_storage_when_save_fails(self):
        original_save = FormFile.save
        created_name = {}

        def save_then_fail(instance, *args, **kwargs):
            original_save(instance, *args, **kwargs)
            created_name["name"] = instance.file.name
            raise RuntimeError("forced file save failure")

        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                with patch.object(FormFile, "save", autospec=True, side_effect=save_then_fail):
                    _replace_file(
                        form_data=self.form_data,
                        field=self.file_field,
                        row_id="create-fail",
                        upload=self._upload("create-fail.txt"),
                        user=self.user,
                    )

        self.assertFalse(
            FormFile.objects.filter(
                form_data=self.form_data,
                field=self.file_field,
                row_id="create-fail",
            ).exists()
        )
        self.assertFalse(default_storage.exists(created_name["name"]))

    def test_replace_file_keeps_old_storage_until_commit(self):
        old = FormFile.objects.create(
            form_data=self.form_data,
            field=self.file_field,
            row_id="replace-1",
            file=self._upload("replace-old.txt"),
            original_name="replace-old.txt",
            file_size=len(b"file-content"),
            content_type="text/plain",
            uploaded_by=self.user,
        )
        old_name = old.file.name

        with self.captureOnCommitCallbacks(execute=True):
            _replace_file(
                form_data=self.form_data,
                field=self.file_field,
                row_id="replace-1",
                upload=self._upload("replace-new.txt"),
                user=self.user,
            )

        old.refresh_from_db()
        self.assertTrue(default_storage.exists(old.file.name))
        self.assertFalse(default_storage.exists(old_name))
        self.assertEqual(old.original_name, "replace-new.txt")

    def test_replace_file_cleans_new_storage_when_save_fails(self):
        old = FormFile.objects.create(
            form_data=self.form_data,
            field=self.file_field,
            row_id="replace-fail",
            file=self._upload("replace-old-fail.txt"),
            original_name="replace-old-fail.txt",
            file_size=len(b"file-content"),
            content_type="text/plain",
            uploaded_by=self.user,
        )
        old_name = old.file.name
        original_save = FormFile.save
        new_name = {}

        def save_then_fail(instance, *args, **kwargs):
            original_save(instance, *args, **kwargs)
            new_name["name"] = instance.file.name
            raise RuntimeError("forced replace save failure")

        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                with patch.object(FormFile, "save", autospec=True, side_effect=save_then_fail):
                    _replace_file(
                        form_data=self.form_data,
                        field=self.file_field,
                        row_id="replace-fail",
                        upload=self._upload("replace-new-fail.txt"),
                        user=self.user,
                    )

        old.refresh_from_db()
        self.assertEqual(old.file.name, old_name)
        self.assertTrue(default_storage.exists(old_name))
        self.assertFalse(default_storage.exists(new_name["name"]))

    def test_delete_for_row_does_not_delete_storage_on_transaction_rollback(self):
        form_file = FormFile.objects.create(
            form_data=self.form_data,
            field=self.file_field,
            row_id="row-rollback",
            file=self._upload("row-rollback.txt"),
            original_name="row-rollback.txt",
            file_size=len(b"file-content"),
            content_type="text/plain",
            uploaded_by=self.user,
        )

        file_name = form_file.file.name
        self.assertTrue(default_storage.exists(file_name))

        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                FormFile.delete_for_row(
                    form_data=self.form_data,
                    row_id="row-rollback",
                )
                raise RuntimeError("rollback")

        self.assertTrue(FormFile.objects.filter(pk=form_file.pk).exists())
        self.assertTrue(default_storage.exists(file_name))


class FileFieldDefinitionsNestedRowTests(RepeatableFilePersistenceTests):
    def test_nested_file_definition_uses_canonical_child_row_index(self):
        child_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=self.group,
            name="Child Items",
            code="child_items_file_definitions",
            order=2,
        )
        child_file_field = FormField.objects.create(
            section=self.section,
            repeatable_group=child_group,
            name="Child Attachment",
            code="child_attachment",
            label="Child Attachment",
            field_type=FormField.FieldType.FILE,
            is_required=False,
        )
        RepeatableGroupAccess.objects.create(
            group=child_group,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
            can_add=True,
            can_delete=True,
        )
        FieldAccess.objects.create(
            field=child_file_field,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
        )

        parent_row = RepeatableRow.objects.create(
            instance=self.instance,
            group=self.group,
            row_order=0,
        )
        child_row = RepeatableRow.objects.create(
            instance=self.instance,
            group=child_group,
            parent_row=parent_row,
            row_order=0,
        )
        FormFile.objects.create(
            form_data=self.form_data,
            field=child_file_field,
            row_id=str(child_row.pk),
            file=self._upload("nested-definition.txt"),
            original_name="nested-definition.txt",
            file_size=len(b"file-content"),
            content_type="text/plain",
            uploaded_by=self.user,
        )

        self.client.force_login(self.user)
        response = self.client.get(
            reverse(
                "operator_panel:file_field_definitions",
                args=[self.instance.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        group_payload = next(
            item for item in payload["groups"]
            if item["code"] == child_group.code
        )
        self.assertEqual(len(group_payload["files"]), 1)
        self.assertEqual(
            group_payload["files"][0]["row_id"],
            str(child_row.pk),
        )
        self.assertEqual(group_payload["files"][0]["row_index"], 0)


    def test_nested_file_definition_uses_full_canonical_input_name(self):
        child_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=self.group,
            name="Child Items",
            code="child_items_file_path",
            order=2,
        )
        grandchild_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=child_group,
            name="Grandchild Items",
            code="grandchild_items_file_path",
            order=3,
        )
        grandchild_file_field = FormField.objects.create(
            section=self.section,
            repeatable_group=grandchild_group,
            name="Grandchild Attachment",
            code="grandchild_attachment",
            label="Grandchild Attachment",
            field_type=FormField.FieldType.FILE,
            is_required=False,
        )
        for group in (child_group, grandchild_group):
            RepeatableGroupAccess.objects.create(
                group=group,
                step=self.step,
                user=self.user,
                can_view=True,
                can_edit=True,
                can_add=True,
                can_delete=True,
            )
        FieldAccess.objects.create(
            field=grandchild_file_field,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
        )

        parent_rows = [
            RepeatableRow.objects.create(
                instance=self.instance,
                group=self.group,
                row_order=index,
            )
            for index in range(2)
        ]
        child_rows = [
            RepeatableRow.objects.create(
                instance=self.instance,
                group=child_group,
                parent_row=parent_rows[0],
                row_order=index,
            )
            for index in range(2)
        ]
        grandchild_row = RepeatableRow.objects.create(
            instance=self.instance,
            group=grandchild_group,
            parent_row=child_rows[1],
            row_order=0,
        )
        FormFile.objects.create(
            form_data=self.form_data,
            field=grandchild_file_field,
            row_id=str(grandchild_row.pk),
            file=self._upload("grandchild-definition.txt"),
            original_name="grandchild-definition.txt",
            file_size=len(b"file-content"),
            content_type="text/plain",
            uploaded_by=self.user,
        )

        self.client.force_login(self.user)
        response = self.client.get(
            reverse(
                "operator_panel:file_field_definitions",
                args=[self.instance.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        group_payload = next(
            item for item in payload["groups"]
            if item["code"] == grandchild_group.code
        )
        self.assertEqual(len(group_payload["files"]), 1)
        file_payload = group_payload["files"][0]
        self.assertEqual(file_payload["row_id"], str(grandchild_row.pk))
        self.assertEqual(file_payload["row_index"], 0)
        self.assertEqual(
            file_payload["input_name"],
            (
                "items_file_0_"
                "child_items_file_path_1_"
                "grandchild_items_file_path_0_"
                "grandchild_attachment"
            ),
        )
