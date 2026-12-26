from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.http import QueryDict
from django.test import TestCase
from unittest.mock import patch

from operator_panel.form_post_adapter import OperatorPanelFormPostAdapter

from workflow.form_draft_diff_services import RowChangeAction
from workflow.form_draft_save_services import (
    FormDraftSaveResult,
    FormDraftSaveService,
)
from workflow.models import (
    Device,
    DeviceIdentifier,
    DeviceModel,
    DeviceType,
    FormData,
    FormDefinition,
    FormField,
    FormRepeatableGroup,
    FormSection,
    FieldAccess,
    RepeatableGroupAccess,
    Workflow,
    WorkflowInstance,
    WorkflowMembership,
    WorkflowPermission,
    WorkflowStep,
    WorkflowStepExecution,
    InstanceDevice,
    LookupItem,
    LookupList,
    RepeatableRow,
    RepeatableRowValue,
)


class FormDraftSaveServiceContractTests(TestCase):

    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(
            username="draft-save-user",
            password="password",
        )
        self.workflow = Workflow.objects.create(
            name="Draft Save Workflow",
            code="DRAFT_SAVE_WF",
            is_active=True,
        )
        self.step = WorkflowStep.objects.create(
            workflow=self.workflow,
            name="Draft Step",
            code="DRAFT_STEP",
            order=1,
        )
        self.form = FormDefinition.objects.create(
            workflow=self.workflow,
            name="Draft Form",
        )
        self.section = FormSection.objects.create(
            form=self.form,
            name="Draft Section",
            code="DRAFT_SECTION",
            order=1,
        )
        self.form_field = FormField.objects.create(
            section=self.section,
            name="Customer Name",
            code="customer_name",
            label="Customer Name",
            field_type=FormField.FieldType.TEXT,
        )
        FormSection.objects.create(
            form=self.form,
            name="Draft Section 2",
            code="DRAFT_SECTION_2",
            order=2,
        )
        self.membership = WorkflowMembership.objects.create(
            workflow=self.workflow,
            user=self.user,
            role=WorkflowMembership.Role.EXECUTOR,
            is_active=True,
        )
        self.execute_permission = WorkflowPermission.objects.create(
            workflow=self.workflow,
            step=self.step,
            user=self.user,
            action=WorkflowPermission.Action.EXECUTE,
            effect=WorkflowPermission.Effect.ALLOW,
        )
        self.instance = WorkflowInstance.objects.create(
            workflow=self.workflow,
            current_step=self.step,
            started_by=self.user,
            status=WorkflowInstance.Status.ACTIVE,
        )
        self.execution = WorkflowStepExecution.objects.create(
            instance=self.instance,
            workflow_step=self.step,
            performed_by=self.user,
            assigned_to=self.user,
        )
        FieldAccess.objects.create(
            field=self.form_field,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
        )

    def call(self, **overrides):
        params = {
            "instance": self.instance,
            "step": self.step,
            "user": self.user,
            "submitted_data": {},
            "edit_mode": True,
        }
        params.update(overrides)
        return FormDraftSaveService.save(**params)


    def grant_repeatable_write_permissions(self, group, field):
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


    def test_nested_repeatable_groups_are_normalized_recursively_to_grandchild(self):
        parent_group = FormRepeatableGroup.objects.create(
            section=self.section,
            name="Parents",
            code="parents_depth_three",
            order=1,
        )
        parent_field = FormField.objects.create(
            section=self.section,
            repeatable_group=parent_group,
            name="Parent Name",
            code="parent_name_depth_three",
            label="Parent Name",
            field_type=FormField.FieldType.TEXT,
        )
        child_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=parent_group,
            name="Children",
            code="children_depth_three",
            order=2,
        )
        child_field = FormField.objects.create(
            section=self.section,
            repeatable_group=child_group,
            name="Child Name",
            code="child_name_depth_three",
            label="Child Name",
            field_type=FormField.FieldType.TEXT,
        )
        grandchild_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=child_group,
            name="Grandchildren",
            code="grandchildren_depth_three",
            order=3,
        )
        grandchild_field = FormField.objects.create(
            section=self.section,
            repeatable_group=grandchild_group,
            name="Grandchild Name",
            code="grandchild_name_depth_three",
            label="Grandchild Name",
            field_type=FormField.FieldType.TEXT,
        )

        normalized = FormDraftSaveService._normalize_submitted_data(
            form=self.form,
            submitted_data={
                "parents_depth_three": [
                    {
                        "row_id": None,
                        "parent_name_depth_three": "Parent",
                        "children_depth_three": [
                            {
                                "row_id": None,
                                "child_name_depth_three": "Child",
                                "grandchildren_depth_three": [
                                    {
                                        "row_id": None,
                                        "grandchild_name_depth_three": "Grandchild",
                                    },
                                ],
                            },
                        ],
                    },
                ],
            },
        )

        parent = normalized.repeatable_groups["parents_depth_three"][0]
        child = parent.child_groups["children_depth_three"][0]
        grandchild = child.child_groups["grandchildren_depth_three"][0]

        self.assertEqual(parent.fields, {parent_field.code: "Parent"})
        self.assertEqual(child.fields, {child_field.code: "Child"})
        self.assertEqual(
            grandchild.fields,
            {grandchild_field.code: "Grandchild"},
        )
        self.assertEqual(grandchild.child_groups, {})

    def test_valid_context_builds_permission_snapshot(self):
        result = self.call(
            submitted_data={"customer_name": "Ehsan"},
        )

        self.assertIsInstance(result, FormDraftSaveResult)
        self.assertTrue(result.saved)
        self.assertTrue(result.is_draft)
        self.assertIsNotNone(result.permission_context)
        self.assertEqual(
            result.normalized_payload.normal_fields,
            {"customer_name": "Ehsan"},
        )
        self.assertEqual(result.diff.groups, ())

    def test_normal_field_is_created_in_form_data(self):
        result = self.call(
            submitted_data={"customer_name": "Ehsan"},
        )

        form_data = FormData.objects.get(instance=self.instance)
        self.assertEqual(form_data.data, {"customer_name": "Ehsan"})
        self.assertEqual(result.form_data.pk, form_data.pk)

    def test_normal_field_is_updated_in_form_data(self):
        FormData.objects.create(
            instance=self.instance,
            data={"customer_name": "Original"},
        )

        result = self.call(
            submitted_data={"customer_name": "Updated"},
        )

        form_data = FormData.objects.get(instance=self.instance)
        self.assertEqual(form_data.data, {"customer_name": "Updated"})
        self.assertEqual(result.form_data.pk, form_data.pk)

    def test_color_only_change_is_persisted_without_changing_text_value(self):
        FormData.objects.create(
            instance=self.instance,
            data={"customer_name": "Original"},
            field_styles={"customer_name": "#000000"},
        )

        result = self.call(
            submitted_data={
                "__field_styles__": {"customer_name": "#D32F2F"},
            },
        )

        form_data = FormData.objects.get(instance=self.instance)
        self.assertEqual(form_data.data, {"customer_name": "Original"})
        self.assertEqual(
            form_data.field_styles,
            {"customer_name": "#D32F2F"},
        )
        self.assertTrue(result.saved)

    def test_invalid_normal_field_color_is_rejected_before_persistence(self):
        FormData.objects.create(
            instance=self.instance,
            data={"customer_name": "Original"},
            field_styles={"customer_name": "#000000"},
        )

        with self.assertRaises(ValidationError):
            self.call(
                submitted_data={
                    "customer_name": "Original",
                    "__field_styles__": {"customer_name": "red; background:url(x)"},
                },
            )

        form_data = FormData.objects.get(instance=self.instance)
        self.assertEqual(form_data.data, {"customer_name": "Original"})
        self.assertEqual(form_data.field_styles, {"customer_name": "#000000"})

    def test_invalid_normal_field_value_is_rejected_before_persistence(self):
        number_field = FormField.objects.create(
            section=self.section,
            name="Amount",
            code="amount",
            label="Amount",
            field_type=FormField.FieldType.NUMBER,
            order=2,
        )
        FieldAccess.objects.create(
            field=number_field,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
        )
        FormData.objects.create(
            instance=self.instance,
            data={"amount": "12.50"},
        )

        with self.assertRaises(ValidationError):
            self.call(
                submitted_data={"amount": "not-a-number"},
            )

        form_data = FormData.objects.get(instance=self.instance)
        self.assertEqual(form_data.data, {"amount": "12.50"})

    def test_invalid_dependent_select_is_rejected_before_persistence(self):
        lookup = LookupList.objects.create(
            name="Regions",
            code="DRAFT_REGIONS",
        )
        parent = LookupItem.objects.create(
            lookup_list=lookup,
            value="TEHRAN",
            label="Tehran",
        )
        other_parent = LookupItem.objects.create(
            lookup_list=lookup,
            value="TABRIZ",
            label="Tabriz",
        )
        child = LookupItem.objects.create(
            lookup_list=lookup,
            parent=other_parent,
            value="NORTH",
            label="North",
        )
        parent_field = FormField.objects.create(
            section=self.section,
            name="Region",
            code="region",
            label="Region",
            field_type=FormField.FieldType.SELECT,
            choice_source=FormField.ChoiceSource.LOOKUP,
            choice_lookup_list=lookup,
            order=2,
        )
        child_field = FormField.objects.create(
            section=self.section,
            name="Area",
            code="area",
            label="Area",
            field_type=FormField.FieldType.SELECT,
            choice_source=FormField.ChoiceSource.LOOKUP,
            choice_lookup_list=lookup,
            choice_parent_field=parent_field,
            order=3,
        )
        FieldAccess.objects.create(
            field=parent_field,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
        )
        FieldAccess.objects.create(
            field=child_field,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
        )
        FormData.objects.create(
            instance=self.instance,
            data={"region": parent.value, "area": ""},
        )

        with self.assertRaises(ValidationError):
            self.call(
                submitted_data={"area": child.value},
            )

        form_data = FormData.objects.get(instance=self.instance)
        self.assertEqual(
            form_data.data,
            {"region": parent.value, "area": ""},
        )

    def test_save_builds_repeatable_diff(self):
        group = FormRepeatableGroup.objects.create(
            section=self.section,
            name="Items",
            code="items",
            order=1,
        )
        field = FormField.objects.create(
            section=self.section,
            repeatable_group=group,
            name="Item Name",
            code="item_name",
            label="Item Name",
            field_type=FormField.FieldType.TEXT,
        )
        self.grant_repeatable_write_permissions(group, field)
        existing_row = RepeatableRow.objects.create(
            instance=self.instance,
            group=group,
            row_order=0,
        )
        deleted_row = RepeatableRow.objects.create(
            instance=self.instance,
            group=group,
            row_order=1,
        )

        result = self.call(
            submitted_data={
                "items": [
                    {
                        "row_id": existing_row.pk,
                        "item_name": "Updated",
                    },
                    {
                        "row_id": None,
                        "item_name": "New",
                    },
                ],
            },
        )

        self.assertEqual(len(result.diff.groups), 1)
        changes = result.diff.groups[0].changes
        self.assertEqual(
            [change.action for change in changes],
            [
                RowChangeAction.UPDATE,
                RowChangeAction.CREATE,
                RowChangeAction.DELETE,
            ],
        )
        self.assertEqual(changes[0].row_id, existing_row.pk)
        self.assertIsNone(changes[1].row_id)
        self.assertEqual(changes[2].row_id, deleted_row.pk)

        self.assertEqual(
            result.diff.groups[0].group.pk,
            group.pk,
        )

        self.assertTrue(RepeatableRow.objects.filter(pk=existing_row.pk).exists())
        self.assertFalse(RepeatableRow.objects.filter(pk=deleted_row.pk).exists())
        created_row = RepeatableRow.objects.get(
            instance=self.instance,
            group=group,
            values__field=field,
            values__text_value="New",
        )
        existing_row.refresh_from_db()
        self.assertEqual(existing_row.values.get(field=field).text_value, "Updated")

    def test_save_applies_repeatable_diff(self):
        group = FormRepeatableGroup.objects.create(
            section=self.section,
            name="Items",
            code="items",
            order=1,
        )
        field = FormField.objects.create(
            section=self.section,
            repeatable_group=group,
            name="Item Name",
            code="item_name",
            label="Item Name",
            field_type=FormField.FieldType.TEXT,
        )
        self.grant_repeatable_write_permissions(group, field)

        result = self.call(
            submitted_data={
                "items": [
                    {
                        "row_id": None,
                        "item_name": "New",
                    },
                ],
            },
        )

        self.assertEqual(
            [change.action for change in result.diff.groups[0].changes],
            [RowChangeAction.CREATE],
        )
        created_row = RepeatableRow.objects.get(instance=self.instance, group=group)
        self.assertEqual(created_row.values.get(field=field).text_value, "New")

    def test_save_applies_device_create_with_new_normal_parent(self):
        parent_group = FormRepeatableGroup.objects.create(
            section=self.section,
            name="Parents",
            code="parents_device_integration",
            order=1,
        )
        parent_field = FormField.objects.create(
            section=self.section,
            repeatable_group=parent_group,
            name="Parent Name",
            code="parent_name_device_integration",
            label="Parent Name",
            field_type=FormField.FieldType.TEXT,
            order=0,
        )

        device_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=parent_group,
            name="Devices",
            code="devices_device_integration",
            group_type=FormRepeatableGroup.GroupType.DEVICE,
            order=2,
        )
        device_fields = {}
        definitions = (
            (FormField.SystemKey.IMEI, "device_imei", FormField.FieldType.TEXT),
            (FormField.SystemKey.DEVICE_TYPE, "device_type", FormField.FieldType.SELECT),
            (FormField.SystemKey.DEVICE_MODEL, "device_model", FormField.FieldType.SELECT),
        )
        for field_order, (system_key, code, field_type) in enumerate(definitions):
            device_fields[system_key] = FormField.objects.create(
                section=self.section,
                repeatable_group=device_group,
                name=code,
                code=code,
                label=code,
                field_type=field_type,
                system_key=system_key,
                order=field_order,
            )

        device_type = DeviceType.objects.create(
            name="Phone",
            code="PHONE_INTEGRATION",
            is_active=True,
        )
        device_model = DeviceModel.objects.create(
            device_type=device_type,
            brand="Test",
            name="Phone X",
            code="PHONE_X_INTEGRATION",
            is_active=True,
        )

        self.grant_repeatable_write_permissions(parent_group, parent_field)
        for field in device_fields.values():
            self.grant_repeatable_write_permissions(device_group, field)

        result = self.call(
            submitted_data={
                "parents_device_integration": [
                    {
                        "parent_name_device_integration": "Parent",
                        "devices_device_integration": [
                            {
                                "device_imei": "",
                                "device_type": device_type.pk,
                                "device_model": device_model.pk,
                            },
                        ],
                    },
                ],
            },
        )

        parent_row = RepeatableRow.objects.get(
            instance=self.instance,
            group=parent_group,
        )
        child_row = RepeatableRow.objects.get(
            instance=self.instance,
            group=device_group,
        )
        instance_device = InstanceDevice.objects.get(
            instance=self.instance,
            device=None,
        )

        self.assertEqual(parent_row.values.get(field=parent_field).text_value, "Parent")
        self.assertEqual(child_row.parent_row_id, parent_row.pk)
        self.assertEqual(child_row.instance_device_id, instance_device.pk)
        self.assertEqual(instance_device.draft_device_model_id, device_model.pk)
        self.assertEqual(instance_device.draft_device_type_id, device_type.pk)
        self.assertTrue(result.saved)

    def test_save_preserves_independent_nested_children_for_multiple_devices(self):
        device_group = FormRepeatableGroup.objects.create(
            section=self.section,
            name="Devices",
            code="devices_nested_isolation",
            group_type=FormRepeatableGroup.GroupType.DEVICE,
            order=20,
        )

        device_fields = {}
        definitions = (
            (
                FormField.SystemKey.IMEI,
                "nested_device_imei",
                FormField.FieldType.TEXT,
            ),
            (
                FormField.SystemKey.DEVICE_TYPE,
                "nested_device_type",
                FormField.FieldType.SELECT,
            ),
            (
                FormField.SystemKey.DEVICE_MODEL,
                "nested_device_model",
                FormField.FieldType.SELECT,
            ),
        )
        for field_order, (system_key, code, field_type) in enumerate(definitions):
            device_fields[system_key] = FormField.objects.create(
                section=self.section,
                repeatable_group=device_group,
                name=code,
                code=code,
                label=code,
                field_type=field_type,
                system_key=system_key,
                order=field_order,
            )

        child_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=device_group,
            name="Device Details",
            code="device_details_nested_isolation",
            order=21,
        )
        child_field = FormField.objects.create(
            section=self.section,
            repeatable_group=child_group,
            name="Child Name",
            code="nested_child_name",
            label="Child Name",
            field_type=FormField.FieldType.TEXT,
            order=0,
        )

        grandchild_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=child_group,
            name="Parts",
            code="device_parts_nested_isolation",
            order=22,
        )
        grandchild_field = FormField.objects.create(
            section=self.section,
            repeatable_group=grandchild_group,
            name="Part Name",
            code="nested_part_name",
            label="Part Name",
            field_type=FormField.FieldType.TEXT,
            order=0,
        )

        device_type = DeviceType.objects.create(
            name="Nested Isolation Phone",
            code="NESTED_ISOLATION_PHONE",
            is_active=True,
        )
        device_model = DeviceModel.objects.create(
            device_type=device_type,
            brand="Test",
            name="Nested Isolation Model",
            code="NESTED_ISOLATION_MODEL",
            is_active=True,
        )

        for field in device_fields.values():
            self.grant_repeatable_write_permissions(device_group, field)
        self.grant_repeatable_write_permissions(child_group, child_field)
        self.grant_repeatable_write_permissions(
            grandchild_group,
            grandchild_field,
        )

        result = self.call(
            submitted_data={
                "devices_nested_isolation": [
                    {
                        "nested_device_imei": "860000000000001",
                        "delete_nested_device_type": device_type.pk,
                        "delete_nested_device_model": device_model.pk,
                        "device_details_nested_isolation": [
                            {
                                "nested_child_name": "Child A",
                                "device_parts_nested_isolation": [
                                    {
                                        "nested_part_name": "Part A",
                                    },
                                ],
                            },
                        ],
                    },
                    {
                        "nested_device_imei": "860000000000002",
                        "delete_nested_device_type": device_type.pk,
                        "delete_nested_device_model": device_model.pk,
                        "device_details_nested_isolation": [
                            {
                                "nested_child_name": "Child B",
                                "device_parts_nested_isolation": [
                                    {
                                        "nested_part_name": "Part B",
                                    },
                                ],
                            },
                        ],
                    },
                ],
            },
        )

        self.assertTrue(result.saved)

        device_rows = list(
            RepeatableRow.objects.filter(
                instance=self.instance,
                group=device_group,
            ).order_by("row_order", "pk")
        )
        self.assertEqual(len(device_rows), 2)

        child_rows = list(
            RepeatableRow.objects.filter(
                instance=self.instance,
                group=child_group,
            ).order_by("row_order", "pk")
        )
        self.assertEqual(len(child_rows), 2)

        grandchild_rows = list(
            RepeatableRow.objects.filter(
                instance=self.instance,
                group=grandchild_group,
            ).order_by("row_order", "pk")
        )
        self.assertEqual(len(grandchild_rows), 2)

        device_by_imei = {
            row.instance_device.draft_imei: row
            for row in device_rows
        }
        self.assertEqual(
            set(device_by_imei),
            {"860000000000001", "860000000000002"},
        )

        child_by_name = {
            row.values.get(field=child_field).text_value: row
            for row in child_rows
        }
        grandchild_by_name = {
            row.values.get(field=grandchild_field).text_value: row
            for row in grandchild_rows
        }

        self.assertEqual(
            child_by_name["Child A"].parent_row_id,
            device_by_imei["860000000000001"].pk,
        )
        self.assertEqual(
            child_by_name["Child B"].parent_row_id,
            device_by_imei["860000000000002"].pk,
        )
        self.assertEqual(
            grandchild_by_name["Part A"].parent_row_id,
            child_by_name["Child A"].pk,
        )
        self.assertEqual(
            grandchild_by_name["Part B"].parent_row_id,
            child_by_name["Child B"].pk,
        )

        self.assertNotEqual(
            child_by_name["Child A"].parent_row_id,
            child_by_name["Child B"].parent_row_id,
        )
        self.assertNotEqual(
            grandchild_by_name["Part A"].parent_row_id,
            grandchild_by_name["Part B"].parent_row_id,
        )

        device_instances = list(
            InstanceDevice.objects.filter(
                instance=self.instance,
            ).order_by("pk")
        )
        self.assertEqual(len(device_instances), 2)
        self.assertEqual(
            {row.instance_device_id for row in device_rows},
            {device.pk for device in device_instances},
        )
        self.assertTrue(
            all(
                device.draft_device_type_id == device_type.pk
                and device.draft_device_model_id == device_model.pk
                for device in device_instances
            )
        )

    def test_save_deleting_one_device_preserves_the_other_nested_subtree(self):
        device_group = FormRepeatableGroup.objects.create(
            section=self.section,
            name="Devices",
            code="devices_nested_delete_isolation",
            group_type=FormRepeatableGroup.GroupType.DEVICE,
            order=30,
        )
        device_fields = {}
        definitions = (
            (
                FormField.SystemKey.IMEI,
                "delete_nested_device_imei",
                FormField.FieldType.TEXT,
            ),
            (
                FormField.SystemKey.DEVICE_TYPE,
                "delete_nested_device_type",
                FormField.FieldType.SELECT,
            ),
            (
                FormField.SystemKey.DEVICE_MODEL,
                "delete_nested_device_model",
                FormField.FieldType.SELECT,
            ),
        )
        for field_order, (system_key, code, field_type) in enumerate(definitions):
            device_fields[system_key] = FormField.objects.create(
                section=self.section,
                repeatable_group=device_group,
                name=code,
                code=code,
                label=code,
                field_type=field_type,
                system_key=system_key,
                order=field_order,
            )

        child_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=device_group,
            name="Device Details",
            code="device_details_nested_delete_isolation",
            order=31,
        )
        child_field = FormField.objects.create(
            section=self.section,
            repeatable_group=child_group,
            name="Child Name",
            code="delete_nested_child_name",
            label="Child Name",
            field_type=FormField.FieldType.TEXT,
            order=0,
        )
        grandchild_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=child_group,
            name="Parts",
            code="device_parts_nested_delete_isolation",
            order=32,
        )
        grandchild_field = FormField.objects.create(
            section=self.section,
            repeatable_group=grandchild_group,
            name="Part Name",
            code="delete_nested_part_name",
            label="Part Name",
            field_type=FormField.FieldType.TEXT,
            order=0,
        )

        device_type = DeviceType.objects.create(
            name="Nested Delete Isolation Phone",
            code="NESTED_DELETE_ISOLATION_PHONE",
            is_active=True,
        )
        device_model = DeviceModel.objects.create(
            device_type=device_type,
            brand="Test",
            name="Nested Delete Isolation Model",
            code="NESTED_DELETE_ISOLATION_MODEL",
            is_active=True,
        )

        for field in device_fields.values():
            self.grant_repeatable_write_permissions(device_group, field)
        self.grant_repeatable_write_permissions(child_group, child_field)
        self.grant_repeatable_write_permissions(
            grandchild_group,
            grandchild_field,
        )

        first_save = self.call(
            submitted_data={
                "devices_nested_delete_isolation": [
                    {
                        "delete_nested_device_imei": "870000000000001",
                        "delete_nested_device_type": device_type.pk,
                        "delete_nested_device_model": device_model.pk,
                        "device_details_nested_delete_isolation": [
                            {
                                "delete_nested_child_name": "Child A",
                                "device_parts_nested_delete_isolation": [
                                    {
                                        "delete_nested_part_name": "Part A",
                                    },
                                ],
                            },
                        ],
                    },
                    {
                        "delete_nested_device_imei": "870000000000002",
                        "delete_nested_device_type": device_type.pk,
                        "delete_nested_device_model": device_model.pk,
                        "device_details_nested_delete_isolation": [
                            {
                                "delete_nested_child_name": "Child B",
                                "device_parts_nested_delete_isolation": [
                                    {
                                        "delete_nested_part_name": "Part B",
                                    },
                                ],
                            },
                        ],
                    },
                ],
            },
        )
        self.assertTrue(first_save.saved)

        device_rows = {
            row.instance_device.draft_imei: row
            for row in RepeatableRow.objects.filter(
                instance=self.instance,
                group=device_group,
            )
        }
        child_rows = {
            row.values.get(field=child_field).text_value: row
            for row in RepeatableRow.objects.filter(
                instance=self.instance,
                group=child_group,
            )
        }
        grandchild_rows = {
            row.values.get(field=grandchild_field).text_value: row
            for row in RepeatableRow.objects.filter(
                instance=self.instance,
                group=grandchild_group,
            )
        }

        device_a = device_rows["870000000000001"]
        device_b = device_rows["870000000000002"]
        child_a = child_rows["Child A"]
        child_b = child_rows["Child B"]
        grandchild_a = grandchild_rows["Part A"]
        grandchild_b = grandchild_rows["Part B"]

        instance_device_a = InstanceDevice.objects.get(
            pk=device_a.instance_device_id,
        )
        instance_device_b = InstanceDevice.objects.get(
            pk=device_b.instance_device_id,
        )

        second_save = self.call(
            submitted_data={
                "devices_nested_delete_isolation": [
                    {
                        "row_id": device_b.pk,
                        "delete_nested_device_imei": "870000000000002",
                        "delete_nested_device_type": device_type.pk,
                        "delete_nested_device_model": device_model.pk,
                        "device_details_nested_delete_isolation": [
                            {
                                "row_id": child_b.pk,
                                "delete_nested_child_name": "Child B",
                                "device_parts_nested_delete_isolation": [
                                    {
                                        "row_id": grandchild_b.pk,
                                        "delete_nested_part_name": "Part B",
                                    },
                                ],
                            },
                        ],
                    },
                ],
            },
        )
        self.assertTrue(second_save.saved)

        self.assertFalse(
            RepeatableRow.objects.filter(pk=device_a.pk).exists()
        )
        self.assertFalse(
            RepeatableRow.objects.filter(pk=child_a.pk).exists()
        )
        self.assertFalse(
            RepeatableRow.objects.filter(pk=grandchild_a.pk).exists()
        )

        self.assertTrue(
            RepeatableRow.objects.filter(pk=device_b.pk).exists()
        )
        self.assertTrue(
            RepeatableRow.objects.filter(pk=child_b.pk).exists()
        )
        self.assertTrue(
            RepeatableRow.objects.filter(pk=grandchild_b.pk).exists()
        )

        child_b.refresh_from_db()
        grandchild_b.refresh_from_db()
        self.assertEqual(child_b.parent_row_id, device_b.pk)
        self.assertEqual(grandchild_b.parent_row_id, child_b.pk)
        self.assertEqual(
            child_b.values.get(field=child_field).text_value,
            "Child B",
        )
        self.assertEqual(
            grandchild_b.values.get(field=grandchild_field).text_value,
            "Part B",
        )

        instance_device_a.refresh_from_db()
        instance_device_b.refresh_from_db()
        self.assertFalse(instance_device_a.is_active)
        self.assertTrue(instance_device_b.is_active)
        self.assertEqual(instance_device_b.draft_imei, "870000000000002")

    def test_save_updates_independent_nested_subtrees_for_multiple_devices(self):
        device_group = FormRepeatableGroup.objects.create(
            section=self.section,
            name="Devices",
            code="devices_nested_update_isolation",
            group_type=FormRepeatableGroup.GroupType.DEVICE,
            order=40,
        )
        device_fields = {}
        definitions = (
            (
                FormField.SystemKey.IMEI,
                "update_nested_device_imei",
                FormField.FieldType.TEXT,
            ),
            (
                FormField.SystemKey.DEVICE_TYPE,
                "update_nested_device_type",
                FormField.FieldType.SELECT,
            ),
            (
                FormField.SystemKey.DEVICE_MODEL,
                "update_nested_device_model",
                FormField.FieldType.SELECT,
            ),
        )
        for field_order, (system_key, code, field_type) in enumerate(definitions):
            device_fields[system_key] = FormField.objects.create(
                section=self.section,
                repeatable_group=device_group,
                name=code,
                code=code,
                label=code,
                field_type=field_type,
                system_key=system_key,
                order=field_order,
            )

        child_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=device_group,
            name="Device Details",
            code="device_details_nested_update_isolation",
            order=41,
        )
        child_field = FormField.objects.create(
            section=self.section,
            repeatable_group=child_group,
            name="Child Name",
            code="update_nested_child_name",
            label="Child Name",
            field_type=FormField.FieldType.TEXT,
            order=0,
        )
        grandchild_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=child_group,
            name="Parts",
            code="device_parts_nested_update_isolation",
            order=42,
        )
        grandchild_field = FormField.objects.create(
            section=self.section,
            repeatable_group=grandchild_group,
            name="Part Name",
            code="update_nested_part_name",
            label="Part Name",
            field_type=FormField.FieldType.TEXT,
            order=0,
        )

        device_type = DeviceType.objects.create(
            name="Nested Update Isolation Phone",
            code="NESTED_UPDATE_ISOLATION_PHONE",
            is_active=True,
        )
        device_model = DeviceModel.objects.create(
            device_type=device_type,
            brand="Test",
            name="Nested Update Isolation Model",
            code="NESTED_UPDATE_ISOLATION_MODEL",
            is_active=True,
        )

        for field in device_fields.values():
            self.grant_repeatable_write_permissions(device_group, field)
        self.grant_repeatable_write_permissions(child_group, child_field)
        self.grant_repeatable_write_permissions(
            grandchild_group,
            grandchild_field,
        )

        first_save = self.call(
            submitted_data={
                "devices_nested_update_isolation": [
                    {
                        "update_nested_device_imei": "880000000000001",
                        "update_nested_device_type": device_type.pk,
                        "update_nested_device_model": device_model.pk,
                        "device_details_nested_update_isolation": [
                            {
                                "update_nested_child_name": "Child A",
                                "device_parts_nested_update_isolation": [
                                    {
                                        "update_nested_part_name": "Part A",
                                    },
                                ],
                            },
                        ],
                    },
                    {
                        "update_nested_device_imei": "880000000000002",
                        "update_nested_device_type": device_type.pk,
                        "update_nested_device_model": device_model.pk,
                        "device_details_nested_update_isolation": [
                            {
                                "update_nested_child_name": "Child B",
                                "device_parts_nested_update_isolation": [
                                    {
                                        "update_nested_part_name": "Part B",
                                    },
                                ],
                            },
                        ],
                    },
                ],
            },
        )
        self.assertTrue(first_save.saved)

        device_rows = {
            row.instance_device.draft_imei: row
            for row in RepeatableRow.objects.filter(
                instance=self.instance,
                group=device_group,
            )
        }
        child_rows = {
            row.values.get(field=child_field).text_value: row
            for row in RepeatableRow.objects.filter(
                instance=self.instance,
                group=child_group,
            )
        }
        grandchild_rows = {
            row.values.get(field=grandchild_field).text_value: row
            for row in RepeatableRow.objects.filter(
                instance=self.instance,
                group=grandchild_group,
            )
        }

        device_a = device_rows["880000000000001"]
        device_b = device_rows["880000000000002"]
        child_a = child_rows["Child A"]
        child_b = child_rows["Child B"]
        grandchild_a = grandchild_rows["Part A"]
        grandchild_b = grandchild_rows["Part B"]

        second_save = self.call(
            submitted_data={
                "devices_nested_update_isolation": [
                    {
                        "row_id": device_a.pk,
                        "update_nested_device_imei": "880000000000001",
                        "update_nested_device_type": device_type.pk,
                        "update_nested_device_model": device_model.pk,
                        "device_details_nested_update_isolation": [
                            {
                                "row_id": child_a.pk,
                                "update_nested_child_name": "Child A Updated",
                                "device_parts_nested_update_isolation": [
                                    {
                                        "row_id": grandchild_a.pk,
                                        "update_nested_part_name": "Part A Updated",
                                    },
                                ],
                            },
                        ],
                    },
                    {
                        "row_id": device_b.pk,
                        "update_nested_device_imei": "880000000000002",
                        "update_nested_device_type": device_type.pk,
                        "update_nested_device_model": device_model.pk,
                        "device_details_nested_update_isolation": [
                            {
                                "row_id": child_b.pk,
                                "update_nested_child_name": "Child B Updated",
                                "device_parts_nested_update_isolation": [
                                    {
                                        "row_id": grandchild_b.pk,
                                        "update_nested_part_name": "Part B Updated",
                                    },
                                ],
                            },
                        ],
                    },
                ],
            },
        )
        self.assertTrue(second_save.saved)

        self.assertEqual(
            RepeatableRow.objects.filter(
                instance=self.instance,
                group=device_group,
            ).count(),
            2,
        )
        self.assertEqual(
            RepeatableRow.objects.filter(
                instance=self.instance,
                group=child_group,
            ).count(),
            2,
        )
        self.assertEqual(
            RepeatableRow.objects.filter(
                instance=self.instance,
                group=grandchild_group,
            ).count(),
            2,
        )

        device_a.refresh_from_db()
        device_b.refresh_from_db()
        child_a.refresh_from_db()
        child_b.refresh_from_db()
        grandchild_a.refresh_from_db()
        grandchild_b.refresh_from_db()

        self.assertEqual(child_a.parent_row_id, device_a.pk)
        self.assertEqual(child_b.parent_row_id, device_b.pk)
        self.assertEqual(grandchild_a.parent_row_id, child_a.pk)
        self.assertEqual(grandchild_b.parent_row_id, child_b.pk)

        self.assertEqual(
            child_a.values.get(field=child_field).text_value,
            "Child A Updated",
        )
        self.assertEqual(
            child_b.values.get(field=child_field).text_value,
            "Child B Updated",
        )
        self.assertEqual(
            grandchild_a.values.get(field=grandchild_field).text_value,
            "Part A Updated",
        )
        self.assertEqual(
            grandchild_b.values.get(field=grandchild_field).text_value,
            "Part B Updated",
        )

    def test_save_adds_new_child_to_existing_device_without_cross_linking(self):
        device_group = FormRepeatableGroup.objects.create(
            section=self.section,
            name="Devices",
            code="devices_existing_parent_child_add",
            group_type=FormRepeatableGroup.GroupType.DEVICE,
            order=50,
        )
        device_fields = {}
        definitions = (
            (FormField.SystemKey.IMEI, "existing_parent_device_imei", FormField.FieldType.TEXT),
            (FormField.SystemKey.DEVICE_TYPE, "existing_parent_device_type", FormField.FieldType.SELECT),
            (FormField.SystemKey.DEVICE_MODEL, "existing_parent_device_model", FormField.FieldType.SELECT),
        )
        for field_order, (system_key, code, field_type) in enumerate(definitions):
            device_fields[system_key] = FormField.objects.create(
                section=self.section, repeatable_group=device_group,
                name=code, code=code, label=code, field_type=field_type,
                system_key=system_key, order=field_order,
            )

        child_group = FormRepeatableGroup.objects.create(
            section=self.section, parent_group=device_group,
            name="Device Details", code="device_details_existing_parent_child_add", order=51,
        )
        child_field = FormField.objects.create(
            section=self.section, repeatable_group=child_group,
            name="Child Name", code="existing_parent_child_name", label="Child Name",
            field_type=FormField.FieldType.TEXT, order=0,
        )
        grandchild_group = FormRepeatableGroup.objects.create(
            section=self.section, parent_group=child_group,
            name="Parts", code="device_parts_existing_parent_child_add", order=52,
        )
        grandchild_field = FormField.objects.create(
            section=self.section, repeatable_group=grandchild_group,
            name="Part Name", code="existing_parent_part_name", label="Part Name",
            field_type=FormField.FieldType.TEXT, order=0,
        )

        device_type = DeviceType.objects.create(
            name="Existing Parent Child Add Phone", code="EXISTING_PARENT_CHILD_ADD_PHONE", is_active=True,
        )
        device_model = DeviceModel.objects.create(
            device_type=device_type, brand="Test",
            name="Existing Parent Child Add Model", code="EXISTING_PARENT_CHILD_ADD_MODEL", is_active=True,
        )

        for field in device_fields.values():
            self.grant_repeatable_write_permissions(device_group, field)
        self.grant_repeatable_write_permissions(child_group, child_field)
        self.grant_repeatable_write_permissions(grandchild_group, grandchild_field)

        first_save = self.call(
            submitted_data={
                "devices_existing_parent_child_add": [
                    {
                        "existing_parent_device_imei": "890000000000001",
                        "existing_parent_device_type": device_type.pk,
                        "existing_parent_device_model": device_model.pk,
                        "device_details_existing_parent_child_add": [
                            {"existing_parent_child_name": "Child A",
                             "device_parts_existing_parent_child_add": [
                                 {"existing_parent_part_name": "Part A"}]},
                        ],
                    },
                    {
                        "existing_parent_device_imei": "890000000000002",
                        "existing_parent_device_type": device_type.pk,
                        "existing_parent_device_model": device_model.pk,
                        "device_details_existing_parent_child_add": [
                            {"existing_parent_child_name": "Child B",
                             "device_parts_existing_parent_child_add": [
                                 {"existing_parent_part_name": "Part B"}]},
                        ],
                    },
                ],
            },
        )
        self.assertTrue(first_save.saved)

        device_rows = {
            row.instance_device.draft_imei: row
            for row in RepeatableRow.objects.filter(instance=self.instance, group=device_group)
        }
        child_rows = {
            row.values.get(field=child_field).text_value: row
            for row in RepeatableRow.objects.filter(instance=self.instance, group=child_group)
        }
        grandchild_rows = {
            row.values.get(field=grandchild_field).text_value: row
            for row in RepeatableRow.objects.filter(instance=self.instance, group=grandchild_group)
        }
        device_a, device_b = device_rows["890000000000001"], device_rows["890000000000002"]
        child_a, child_b = child_rows["Child A"], child_rows["Child B"]
        grandchild_a, grandchild_b = grandchild_rows["Part A"], grandchild_rows["Part B"]

        second_save = self.call(
            submitted_data={
                "devices_existing_parent_child_add": [
                    {
                        "row_id": device_a.pk,
                        "existing_parent_device_imei": "890000000000001",
                        "existing_parent_device_type": device_type.pk,
                        "existing_parent_device_model": device_model.pk,
                        "device_details_existing_parent_child_add": [
                            {
                                "row_id": child_a.pk,
                                "existing_parent_child_name": "Child A",
                                "device_parts_existing_parent_child_add": [
                                    {"row_id": grandchild_a.pk, "existing_parent_part_name": "Part A"},
                                ],
                            },
                            {
                                "existing_parent_child_name": "Child A2",
                                "device_parts_existing_parent_child_add": [
                                    {"existing_parent_part_name": "Part A2"},
                                ],
                            },
                        ],
                    },
                    {
                        "row_id": device_b.pk,
                        "existing_parent_device_imei": "890000000000002",
                        "existing_parent_device_type": device_type.pk,
                        "existing_parent_device_model": device_model.pk,
                        "device_details_existing_parent_child_add": [
                            {
                                "row_id": child_b.pk,
                                "existing_parent_child_name": "Child B",
                                "device_parts_existing_parent_child_add": [
                                    {"row_id": grandchild_b.pk, "existing_parent_part_name": "Part B"},
                                ],
                            },
                        ],
                    },
                ],
            },
        )
        self.assertTrue(second_save.saved)

        self.assertEqual(
            RepeatableRow.objects.filter(instance=self.instance, group=device_group).count(), 2
        )
        self.assertEqual(
            RepeatableRow.objects.filter(instance=self.instance, group=child_group).count(), 3
        )
        self.assertEqual(
            RepeatableRow.objects.filter(instance=self.instance, group=grandchild_group).count(), 3
        )

        child_a.refresh_from_db()
        child_b.refresh_from_db()
        grandchild_a.refresh_from_db()
        grandchild_b.refresh_from_db()
        child_a2 = RepeatableRow.objects.get(
            instance=self.instance, group=child_group,
            values__field=child_field, values__text_value="Child A2",
        )
        grandchild_a2 = RepeatableRow.objects.get(
            instance=self.instance, group=grandchild_group,
            values__field=grandchild_field, values__text_value="Part A2",
        )

        self.assertNotEqual(child_a2.pk, child_a.pk)
        self.assertNotEqual(grandchild_a2.pk, grandchild_a.pk)
        self.assertEqual(child_a2.parent_row_id, device_a.pk)
        self.assertEqual(grandchild_a2.parent_row_id, child_a2.pk)
        self.assertEqual(child_b.parent_row_id, device_b.pk)
        self.assertEqual(grandchild_b.parent_row_id, child_b.pk)
        self.assertEqual(child_a.values.get(field=child_field).text_value, "Child A")
        self.assertEqual(child_b.values.get(field=child_field).text_value, "Child B")
        self.assertEqual(grandchild_a.values.get(field=grandchild_field).text_value, "Part A")
        self.assertEqual(grandchild_b.values.get(field=grandchild_field).text_value, "Part B")

    def test_save_deletes_one_child_inside_device_without_deleting_device(self):
        device_group = FormRepeatableGroup.objects.create(
            section=self.section,
            name="Devices",
            code="devices_child_delete_isolation",
            group_type=FormRepeatableGroup.GroupType.DEVICE,
            order=50,
        )
        device_fields = {}
        definitions = (
            (FormField.SystemKey.IMEI, "child_delete_device_imei", FormField.FieldType.TEXT),
            (FormField.SystemKey.DEVICE_TYPE, "child_delete_device_type", FormField.FieldType.SELECT),
            (FormField.SystemKey.DEVICE_MODEL, "child_delete_device_model", FormField.FieldType.SELECT),
        )
        for field_order, (system_key, code, field_type) in enumerate(definitions):
            device_fields[system_key] = FormField.objects.create(
                section=self.section, repeatable_group=device_group,
                name=code, code=code, label=code, field_type=field_type,
                system_key=system_key, order=field_order,
            )

        child_group = FormRepeatableGroup.objects.create(
            section=self.section, parent_group=device_group,
            name="Device Details", code="device_details_child_delete_isolation", order=51,
        )
        child_field = FormField.objects.create(
            section=self.section, repeatable_group=child_group,
            name="Child Name", code="child_delete_name", label="Child Name",
            field_type=FormField.FieldType.TEXT, order=0,
        )
        grandchild_group = FormRepeatableGroup.objects.create(
            section=self.section, parent_group=child_group,
            name="Parts", code="device_parts_child_delete_isolation", order=52,
        )
        grandchild_field = FormField.objects.create(
            section=self.section, repeatable_group=grandchild_group,
            name="Part Name", code="child_delete_part_name", label="Part Name",
            field_type=FormField.FieldType.TEXT, order=0,
        )

        device_type = DeviceType.objects.create(
            name="Child Delete Isolation Phone", code="CHILD_DELETE_ISOLATION_PHONE", is_active=True,
        )
        device_model = DeviceModel.objects.create(
            device_type=device_type, brand="Test",
            name="Child Delete Isolation Model", code="CHILD_DELETE_ISOLATION_MODEL", is_active=True,
        )

        for field in device_fields.values():
            self.grant_repeatable_write_permissions(device_group, field)
        self.grant_repeatable_write_permissions(child_group, child_field)
        self.grant_repeatable_write_permissions(grandchild_group, grandchild_field)

        first_save = self.call(
            submitted_data={
                "devices_child_delete_isolation": [
                    {
                        "child_delete_device_imei": "891000000000001",
                        "child_delete_device_type": device_type.pk,
                        "child_delete_device_model": device_model.pk,
                        "device_details_child_delete_isolation": [
                            {
                                "child_delete_name": "Child A1",
                                "device_parts_child_delete_isolation": [
                                    {"child_delete_part_name": "Part A1"},
                                ],
                            },
                            {
                                "child_delete_name": "Child A2",
                                "device_parts_child_delete_isolation": [
                                    {"child_delete_part_name": "Part A2"},
                                ],
                            },
                        ],
                    },
                    {
                        "child_delete_device_imei": "891000000000002",
                        "child_delete_device_type": device_type.pk,
                        "child_delete_device_model": device_model.pk,
                        "device_details_child_delete_isolation": [
                            {
                                "child_delete_name": "Child B1",
                                "device_parts_child_delete_isolation": [
                                    {"child_delete_part_name": "Part B1"},
                                ],
                            },
                        ],
                    },
                ],
            },
        )
        self.assertTrue(first_save.saved)

        device_rows = {
            row.instance_device.draft_imei: row
            for row in RepeatableRow.objects.filter(instance=self.instance, group=device_group)
        }
        child_rows = {
            row.values.get(field=child_field).text_value: row
            for row in RepeatableRow.objects.filter(instance=self.instance, group=child_group)
        }
        grandchild_rows = {
            row.values.get(field=grandchild_field).text_value: row
            for row in RepeatableRow.objects.filter(instance=self.instance, group=grandchild_group)
        }

        device_a = device_rows["891000000000001"]
        device_b = device_rows["891000000000002"]
        child_a1 = child_rows["Child A1"]
        child_a2 = child_rows["Child A2"]
        child_b1 = child_rows["Child B1"]
        grandchild_a1 = grandchild_rows["Part A1"]
        grandchild_a2 = grandchild_rows["Part A2"]
        grandchild_b1 = grandchild_rows["Part B1"]

        instance_device_a = device_a.instance_device
        instance_device_b = device_b.instance_device

        second_save = self.call(
            submitted_data={
                "devices_child_delete_isolation": [
                    {
                        "row_id": device_a.pk,
                        "child_delete_device_imei": "891000000000001",
                        "child_delete_device_type": device_type.pk,
                        "child_delete_device_model": device_model.pk,
                        "device_details_child_delete_isolation": [
                            {
                                "row_id": child_a2.pk,
                                "child_delete_name": "Child A2",
                                "device_parts_child_delete_isolation": [
                                    {
                                        "row_id": grandchild_a2.pk,
                                        "child_delete_part_name": "Part A2",
                                    },
                                ],
                            },
                        ],
                    },
                    {
                        "row_id": device_b.pk,
                        "child_delete_device_imei": "891000000000002",
                        "child_delete_device_type": device_type.pk,
                        "child_delete_device_model": device_model.pk,
                        "device_details_child_delete_isolation": [
                            {
                                "row_id": child_b1.pk,
                                "child_delete_name": "Child B1",
                                "device_parts_child_delete_isolation": [
                                    {
                                        "row_id": grandchild_b1.pk,
                                        "child_delete_part_name": "Part B1",
                                    },
                                ],
                            },
                        ],
                    },
                ],
            },
        )
        self.assertTrue(second_save.saved)

        self.assertEqual(
            RepeatableRow.objects.filter(instance=self.instance, group=device_group).count(), 2
        )
        self.assertEqual(
            RepeatableRow.objects.filter(instance=self.instance, group=child_group).count(), 2
        )
        self.assertEqual(
            RepeatableRow.objects.filter(instance=self.instance, group=grandchild_group).count(), 2
        )

        self.assertFalse(RepeatableRow.objects.filter(pk=child_a1.pk).exists())
        self.assertFalse(RepeatableRow.objects.filter(pk=grandchild_a1.pk).exists())
        self.assertTrue(RepeatableRow.objects.filter(pk=device_a.pk).exists())
        self.assertTrue(RepeatableRow.objects.filter(pk=child_a2.pk).exists())
        self.assertTrue(RepeatableRow.objects.filter(pk=grandchild_a2.pk).exists())
        self.assertTrue(RepeatableRow.objects.filter(pk=device_b.pk).exists())
        self.assertTrue(RepeatableRow.objects.filter(pk=child_b1.pk).exists())
        self.assertTrue(RepeatableRow.objects.filter(pk=grandchild_b1.pk).exists())

        instance_device_a.refresh_from_db()
        instance_device_b.refresh_from_db()
        self.assertTrue(instance_device_a.is_active)
        self.assertTrue(instance_device_b.is_active)
        self.assertEqual(child_a2.parent_row_id, device_a.pk)
        self.assertEqual(grandchild_a2.parent_row_id, child_a2.pk)
        self.assertEqual(child_b1.parent_row_id, device_b.pk)
        self.assertEqual(grandchild_b1.parent_row_id, child_b1.pk)

    def test_save_deletes_one_grandchild_inside_device_without_deleting_ancestors(self):
        device_group = FormRepeatableGroup.objects.create(
            section=self.section,
            name="Devices",
            code="devices_grandchild_delete_isolation",
            group_type=FormRepeatableGroup.GroupType.DEVICE,
            order=50,
        )
        device_fields = {}
        definitions = (
            (FormField.SystemKey.IMEI, "grandchild_delete_device_imei", FormField.FieldType.TEXT),
            (FormField.SystemKey.DEVICE_TYPE, "grandchild_delete_device_type", FormField.FieldType.SELECT),
            (FormField.SystemKey.DEVICE_MODEL, "grandchild_delete_device_model", FormField.FieldType.SELECT),
        )
        for field_order, (system_key, code, field_type) in enumerate(definitions):
            device_fields[system_key] = FormField.objects.create(
                section=self.section, repeatable_group=device_group,
                name=code, code=code, label=code, field_type=field_type,
                system_key=system_key, order=field_order,
            )

        child_group = FormRepeatableGroup.objects.create(
            section=self.section, parent_group=device_group,
            name="Device Details", code="device_details_grandchild_delete_isolation", order=51,
        )
        child_field = FormField.objects.create(
            section=self.section, repeatable_group=child_group,
            name="Child Name", code="grandchild_delete_name", label="Child Name",
            field_type=FormField.FieldType.TEXT, order=0,
        )
        grandchild_group = FormRepeatableGroup.objects.create(
            section=self.section, parent_group=child_group,
            name="Parts", code="device_parts_grandchild_delete_isolation", order=52,
        )
        grandchild_field = FormField.objects.create(
            section=self.section, repeatable_group=grandchild_group,
            name="Part Name", code="grandchild_delete_part_name", label="Part Name",
            field_type=FormField.FieldType.TEXT, order=0,
        )

        device_type = DeviceType.objects.create(
            name="Grandchild Delete Isolation Phone",
            code="GRANDCHILD_DELETE_ISOLATION_PHONE",
            is_active=True,
        )
        device_model = DeviceModel.objects.create(
            device_type=device_type, brand="Test",
            name="Grandchild Delete Isolation Model",
            code="GRANDCHILD_DELETE_ISOLATION_MODEL",
            is_active=True,
        )

        for field in device_fields.values():
            self.grant_repeatable_write_permissions(device_group, field)
        self.grant_repeatable_write_permissions(child_group, child_field)
        self.grant_repeatable_write_permissions(grandchild_group, grandchild_field)

        first_save = self.call(
            submitted_data={
                "devices_grandchild_delete_isolation": [
                    {
                        "grandchild_delete_device_imei": "892000000000001",
                        "grandchild_delete_device_type": device_type.pk,
                        "grandchild_delete_device_model": device_model.pk,
                        "device_details_grandchild_delete_isolation": [
                            {
                                "grandchild_delete_name": "Child A",
                                "device_parts_grandchild_delete_isolation": [
                                    {"grandchild_delete_part_name": "Part A1"},
                                    {"grandchild_delete_part_name": "Part A2"},
                                ],
                            },
                        ],
                    },
                    {
                        "grandchild_delete_device_imei": "892000000000002",
                        "grandchild_delete_device_type": device_type.pk,
                        "grandchild_delete_device_model": device_model.pk,
                        "device_details_grandchild_delete_isolation": [
                            {
                                "grandchild_delete_name": "Child B",
                                "device_parts_grandchild_delete_isolation": [
                                    {"grandchild_delete_part_name": "Part B1"},
                                ],
                            },
                        ],
                    },
                ],
            },
        )
        self.assertTrue(first_save.saved)

        device_rows = {
            row.instance_device.draft_imei: row
            for row in RepeatableRow.objects.filter(instance=self.instance, group=device_group)
        }
        child_rows = {
            row.values.get(field=child_field).text_value: row
            for row in RepeatableRow.objects.filter(instance=self.instance, group=child_group)
        }
        grandchild_rows = {
            row.values.get(field=grandchild_field).text_value: row
            for row in RepeatableRow.objects.filter(instance=self.instance, group=grandchild_group)
        }

        device_a = device_rows["892000000000001"]
        device_b = device_rows["892000000000002"]
        child_a = child_rows["Child A"]
        child_b = child_rows["Child B"]
        grandchild_a1 = grandchild_rows["Part A1"]
        grandchild_a2 = grandchild_rows["Part A2"]
        grandchild_b1 = grandchild_rows["Part B1"]

        instance_device_a = device_a.instance_device
        instance_device_b = device_b.instance_device

        second_save = self.call(
            submitted_data={
                "devices_grandchild_delete_isolation": [
                    {
                        "row_id": device_a.pk,
                        "grandchild_delete_device_imei": "892000000000001",
                        "grandchild_delete_device_type": device_type.pk,
                        "grandchild_delete_device_model": device_model.pk,
                        "device_details_grandchild_delete_isolation": [
                            {
                                "row_id": child_a.pk,
                                "grandchild_delete_name": "Child A",
                                "device_parts_grandchild_delete_isolation": [
                                    {
                                        "row_id": grandchild_a2.pk,
                                        "grandchild_delete_part_name": "Part A2",
                                    },
                                ],
                            },
                        ],
                    },
                    {
                        "row_id": device_b.pk,
                        "grandchild_delete_device_imei": "892000000000002",
                        "grandchild_delete_device_type": device_type.pk,
                        "grandchild_delete_device_model": device_model.pk,
                        "device_details_grandchild_delete_isolation": [
                            {
                                "row_id": child_b.pk,
                                "grandchild_delete_name": "Child B",
                                "device_parts_grandchild_delete_isolation": [
                                    {
                                        "row_id": grandchild_b1.pk,
                                        "grandchild_delete_part_name": "Part B1",
                                    },
                                ],
                            },
                        ],
                    },
                ],
            },
        )
        self.assertTrue(second_save.saved)

        self.assertEqual(
            RepeatableRow.objects.filter(instance=self.instance, group=device_group).count(), 2
        )
        self.assertEqual(
            RepeatableRow.objects.filter(instance=self.instance, group=child_group).count(), 2
        )
        self.assertEqual(
            RepeatableRow.objects.filter(instance=self.instance, group=grandchild_group).count(), 2
        )

        self.assertFalse(RepeatableRow.objects.filter(pk=grandchild_a1.pk).exists())
        self.assertTrue(RepeatableRow.objects.filter(pk=device_a.pk).exists())
        self.assertTrue(RepeatableRow.objects.filter(pk=child_a.pk).exists())
        self.assertTrue(RepeatableRow.objects.filter(pk=grandchild_a2.pk).exists())
        self.assertTrue(RepeatableRow.objects.filter(pk=device_b.pk).exists())
        self.assertTrue(RepeatableRow.objects.filter(pk=child_b.pk).exists())
        self.assertTrue(RepeatableRow.objects.filter(pk=grandchild_b1.pk).exists())

        instance_device_a.refresh_from_db()
        instance_device_b.refresh_from_db()
        self.assertTrue(instance_device_a.is_active)
        self.assertTrue(instance_device_b.is_active)
        self.assertEqual(child_a.parent_row_id, device_a.pk)
        self.assertEqual(grandchild_a2.parent_row_id, child_a.pk)
        self.assertEqual(child_b.parent_row_id, device_b.pk)
        self.assertEqual(grandchild_b1.parent_row_id, child_b.pk)

    def test_save_combines_nested_device_create_update_delete_without_cross_linking(self):
        device_group = FormRepeatableGroup.objects.create(
            section=self.section, name="Devices",
            code="devices_combined_nested_reconciliation",
            group_type=FormRepeatableGroup.GroupType.DEVICE, order=50,
        )
        device_fields = {}
        definitions = (
            (FormField.SystemKey.IMEI, "combined_device_imei", FormField.FieldType.TEXT),
            (FormField.SystemKey.DEVICE_TYPE, "combined_device_type", FormField.FieldType.SELECT),
            (FormField.SystemKey.DEVICE_MODEL, "combined_device_model", FormField.FieldType.SELECT),
        )
        for field_order, (system_key, code, field_type) in enumerate(definitions):
            device_fields[system_key] = FormField.objects.create(
                section=self.section, repeatable_group=device_group,
                name=code, code=code, label=code, field_type=field_type,
                system_key=system_key, order=field_order,
            )
        child_group = FormRepeatableGroup.objects.create(
            section=self.section, parent_group=device_group,
            name="Device Details", code="device_details_combined_nested_reconciliation", order=51,
        )
        child_field = FormField.objects.create(
            section=self.section, repeatable_group=child_group,
            name="Child Name", code="combined_child_name", label="Child Name",
            field_type=FormField.FieldType.TEXT, order=0,
        )
        grandchild_group = FormRepeatableGroup.objects.create(
            section=self.section, parent_group=child_group,
            name="Parts", code="device_parts_combined_nested_reconciliation", order=52,
        )
        grandchild_field = FormField.objects.create(
            section=self.section, repeatable_group=grandchild_group,
            name="Part Name", code="combined_part_name", label="Part Name",
            field_type=FormField.FieldType.TEXT, order=0,
        )

        device_type = DeviceType.objects.create(
            name="Combined Nested Reconciliation Phone",
            code="COMBINED_NESTED_RECONCILIATION_PHONE", is_active=True,
        )
        device_model = DeviceModel.objects.create(
            device_type=device_type, brand="Test",
            name="Combined Nested Reconciliation Model",
            code="COMBINED_NESTED_RECONCILIATION_MODEL", is_active=True,
        )
        for field in device_fields.values():
            self.grant_repeatable_write_permissions(device_group, field)
        self.grant_repeatable_write_permissions(child_group, child_field)
        self.grant_repeatable_write_permissions(grandchild_group, grandchild_field)

        first_save = self.call(
            submitted_data={
                "devices_combined_nested_reconciliation": [
                    {
                        "combined_device_imei": "893000000000001",
                        "combined_device_type": device_type.pk,
                        "combined_device_model": device_model.pk,
                        "device_details_combined_nested_reconciliation": [
                            {
                                "combined_child_name": "Child A1",
                                "device_parts_combined_nested_reconciliation": [
                                    {"combined_part_name": "Part A1"},
                                ],
                            },
                            {
                                "combined_child_name": "Child A2",
                                "device_parts_combined_nested_reconciliation": [
                                    {"combined_part_name": "Part A2"},
                                ],
                            },
                        ],
                    },
                    {
                        "combined_device_imei": "893000000000002",
                        "combined_device_type": device_type.pk,
                        "combined_device_model": device_model.pk,
                        "device_details_combined_nested_reconciliation": [
                            {
                                "combined_child_name": "Child B1",
                                "device_parts_combined_nested_reconciliation": [
                                    {"combined_part_name": "Part B1"},
                                ],
                            },
                        ],
                    },
                ],
            },
        )
        self.assertTrue(first_save.saved)

        device_rows = {
            row.instance_device.draft_imei: row
            for row in RepeatableRow.objects.filter(instance=self.instance, group=device_group)
        }
        child_rows = {
            row.values.get(field=child_field).text_value: row
            for row in RepeatableRow.objects.filter(instance=self.instance, group=child_group)
        }
        grandchild_rows = {
            row.values.get(field=grandchild_field).text_value: row
            for row in RepeatableRow.objects.filter(instance=self.instance, group=grandchild_group)
        }
        device_a = device_rows["893000000000001"]
        device_b = device_rows["893000000000002"]
        child_a1 = child_rows["Child A1"]
        child_a2 = child_rows["Child A2"]
        child_b1 = child_rows["Child B1"]
        part_a1 = grandchild_rows["Part A1"]
        part_a2 = grandchild_rows["Part A2"]
        part_b1 = grandchild_rows["Part B1"]

        second_save = self.call(
            submitted_data={
                "devices_combined_nested_reconciliation": [
                    {
                        "row_id": device_a.pk,
                        "combined_device_imei": "893000000000001",
                        "combined_device_type": device_type.pk,
                        "combined_device_model": device_model.pk,
                        "device_details_combined_nested_reconciliation": [
                            {
                                "row_id": child_a2.pk,
                                "combined_child_name": "Child A2 updated",
                                "device_parts_combined_nested_reconciliation": [
                                    {
                                        "row_id": part_a2.pk,
                                        "combined_part_name": "Part A2 updated",
                                    },
                                ],
                            },
                        ],
                    },
                    {
                        "row_id": device_b.pk,
                        "combined_device_imei": "893000000000002",
                        "combined_device_type": device_type.pk,
                        "combined_device_model": device_model.pk,
                        "device_details_combined_nested_reconciliation": [
                            {
                                "row_id": child_b1.pk,
                                "combined_child_name": "Child B1",
                                "device_parts_combined_nested_reconciliation": [
                                    {
                                        "row_id": part_b1.pk,
                                        "combined_part_name": "Part B1",
                                    },
                                ],
                            },
                            {
                                "combined_child_name": "Child B2",
                                "device_parts_combined_nested_reconciliation": [
                                    {"combined_part_name": "Part B2"},
                                ],
                            },
                        ],
                    },
                    {
                        "combined_device_imei": "893000000000003",
                        "combined_device_type": device_type.pk,
                        "combined_device_model": device_model.pk,
                        "device_details_combined_nested_reconciliation": [
                            {
                                "combined_child_name": "Child C1",
                                "device_parts_combined_nested_reconciliation": [
                                    {"combined_part_name": "Part C1"},
                                ],
                            },
                        ],
                    },
                ],
            },
        )
        self.assertTrue(second_save.saved)

        self.assertEqual(
            RepeatableRow.objects.filter(instance=self.instance, group=device_group).count(), 3
        )
        self.assertEqual(
            RepeatableRow.objects.filter(instance=self.instance, group=child_group).count(), 4
        )
        self.assertEqual(
            RepeatableRow.objects.filter(instance=self.instance, group=grandchild_group).count(), 4
        )

        self.assertFalse(RepeatableRow.objects.filter(pk=child_a1.pk).exists())
        self.assertFalse(RepeatableRow.objects.filter(pk=part_a1.pk).exists())

        updated_a2 = RepeatableRow.objects.get(pk=child_a2.pk)
        updated_part_a2 = RepeatableRow.objects.get(pk=part_a2.pk)
        self.assertEqual(
            updated_a2.values.get(field=child_field).text_value, "Child A2 updated"
        )
        self.assertEqual(
            updated_part_a2.values.get(field=grandchild_field).text_value, "Part A2 updated"
        )

        child_b2 = RepeatableRow.objects.get(
            instance=self.instance, group=child_group,
            values__field=child_field, values__text_value="Child B2",
        )
        part_b2 = RepeatableRow.objects.get(
            instance=self.instance, group=grandchild_group,
            values__field=grandchild_field, values__text_value="Part B2",
        )
        device_c = RepeatableRow.objects.get(
            instance=self.instance, group=device_group,
            instance_device__draft_imei="893000000000003",
        )
        child_c1 = RepeatableRow.objects.get(
            instance=self.instance, group=child_group,
            values__field=child_field, values__text_value="Child C1",
        )
        part_c1 = RepeatableRow.objects.get(
            instance=self.instance, group=grandchild_group,
            values__field=grandchild_field, values__text_value="Part C1",
        )

        self.assertEqual(updated_a2.parent_row_id, device_a.pk)
        self.assertEqual(updated_part_a2.parent_row_id, updated_a2.pk)
        self.assertEqual(child_b1.parent_row_id, device_b.pk)
        self.assertEqual(part_b1.parent_row_id, child_b1.pk)
        self.assertEqual(child_b2.parent_row_id, device_b.pk)
        self.assertEqual(part_b2.parent_row_id, child_b2.pk)
        self.assertEqual(child_c1.parent_row_id, device_c.pk)
        self.assertEqual(part_c1.parent_row_id, child_c1.pk)

    def test_save_applies_device_update(self):
        device_group = FormRepeatableGroup.objects.create(
            section=self.section,
            name="Devices",
            code="devices_update_integration",
            group_type=FormRepeatableGroup.GroupType.DEVICE,
            order=1,
        )
        device_fields = {}
        definitions = (
            (FormField.SystemKey.IMEI, "device_update_imei", FormField.FieldType.TEXT),
            (FormField.SystemKey.DEVICE_TYPE, "device_update_type", FormField.FieldType.SELECT),
            (FormField.SystemKey.DEVICE_MODEL, "device_update_model", FormField.FieldType.SELECT),
            (FormField.SystemKey.REPORTED_PROBLEM, "device_update_problem", FormField.FieldType.TEXTAREA),
            (FormField.SystemKey.DESCRIPTION, "device_update_description", FormField.FieldType.TEXTAREA),
        )
        for field_order, (system_key, code, field_type) in enumerate(definitions):
            device_fields[system_key] = FormField.objects.create(
                section=self.section,
                repeatable_group=device_group,
                name=code,
                code=code,
                label=code,
                field_type=field_type,
                system_key=system_key,
                order=field_order,
            )

        device_type = DeviceType.objects.create(
            name="Phone",
            code="PHONE_UPDATE_INTEGRATION",
            is_active=True,
        )
        device_model = DeviceModel.objects.create(
            device_type=device_type,
            brand="Test",
            name="Phone X",
            code="PHONE_X_UPDATE_INTEGRATION",
            is_active=True,
        )
        device = Device.objects.create(
            device_model=device_model,
        )
        DeviceIdentifier.objects.create(
            device=device,
            identifier_type=DeviceIdentifier.IdentifierType.IMEI,
            value="777777777777777",
        )
        instance_device = InstanceDevice.objects.create(
            instance=self.instance,
            device=device,
            reported_problem="Old",
        )
        row = RepeatableRow.objects.create(
            instance=self.instance,
            group=device_group,
            row_order=0,
            instance_device=instance_device,
        )

        for field in device_fields.values():
            self.grant_repeatable_write_permissions(device_group, field)

        result = self.call(
            submitted_data={
                "devices_update_integration": [
                    {
                        "row_id": row.pk,
                        "device_update_imei": "777777777777777",
                        "device_update_type": device_type.pk,
                        "device_update_model": device_model.pk,
                        "device_update_problem": "New problem",
                        "device_update_description": "New description",
                    },
                ],
            },
        )

        instance_device.refresh_from_db()
        self.assertEqual(instance_device.reported_problem, "New problem")
        self.assertEqual(instance_device.description, "New description")
        self.assertTrue(result.saved)

    def test_save_rolls_back_all_repeatable_changes_when_apply_fails(self):
        group = FormRepeatableGroup.objects.create(section=self.section, name="Items", code="items_atomic", order=1)
        field = FormField.objects.create(section=self.section, repeatable_group=group, name="Item Name", code="item_name_atomic", label="Item Name", field_type=FormField.FieldType.TEXT)
        self.grant_repeatable_write_permissions(group, field)
        existing_row = RepeatableRow.objects.create(instance=self.instance, group=group, row_order=0)

        with patch(
            "workflow.form_draft_save_services.FormDraftDeleteApplyService.apply",
            side_effect=ValidationError("forced failure"),
        ):
            with self.assertRaises(ValidationError):
                self.call(submitted_data={
                    "items_atomic": [
                        {"row_id": existing_row.pk, "item_name_atomic": "Updated"},
                        {"row_id": None, "item_name_atomic": "New"},
                    ],
                })

        existing_row.refresh_from_db()
        self.assertFalse(existing_row.values.filter(field=field).exists())
        self.assertEqual(
            RepeatableRow.objects.filter(instance=self.instance, group=group).count(),
            1,
        )
    def test_changed_normal_field_is_rejected_before_persistence_without_edit_permission(self):
        FormData.objects.create(
            instance=self.instance,
            data={"customer_name": "Original"},
        )
        FieldAccess.objects.filter(
            field=self.form_field,
            step=self.step,
            user=self.user,
        ).update(can_edit=False)

        with self.assertRaises(ValidationError):
            self.call(
                submitted_data={"customer_name": "Changed"},
            )

        form_data = FormData.objects.get(instance=self.instance)
        self.assertEqual(form_data.data, {"customer_name": "Original"})

    def test_unchanged_normal_field_is_allowed_without_edit_permission(self):
        FormData.objects.create(
            instance=self.instance,
            data={"customer_name": "Original"},
        )
        FieldAccess.objects.filter(
            field=self.form_field,
            step=self.step,
            user=self.user,
        ).update(can_edit=False)

        result = self.call(
            submitted_data={"customer_name": "Original"},
        )

        self.assertTrue(result.saved)
        form_data = FormData.objects.get(instance=self.instance)
        self.assertEqual(form_data.data, {"customer_name": "Original"})

    def test_repeatable_row_update_is_rejected_before_persistence_without_group_edit_permission(self):
        group = FormRepeatableGroup.objects.create(
            section=self.section,
            name="Items Row Edit Permission",
            code="items_row_edit_permission",
            order=10,
        )
        field = FormField.objects.create(
            section=self.section,
            repeatable_group=group,
            name="Item Name",
            code="item_name_row_edit_permission",
            label="Item Name",
            field_type=FormField.FieldType.TEXT,
        )
        row = RepeatableRow.objects.create(
            instance=self.instance,
            group=group,
            row_order=0,
        )
        RepeatableRowValue.objects.create(
            row=row,
            field=field,
            text_value="Original",
        )
        RepeatableGroupAccess.objects.create(
            group=group,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=False,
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

        with self.assertRaises(ValidationError):
            self.call(
                submitted_data={
                    "items_row_edit_permission": [
                        {
                            "row_id": row.pk,
                            "item_name_row_edit_permission": "Changed",
                        },
                    ],
                },
            )

        row.refresh_from_db()
        self.assertEqual(
            row.values.get(field=field).text_value,
            "Original",
        )

    def test_repeatable_row_create_is_rejected_without_group_add_permission(self):
        group = FormRepeatableGroup.objects.create(
            section=self.section,
            name="Items Row Add Permission",
            code="items_row_add_permission",
            order=11,
        )
        field = FormField.objects.create(
            section=self.section,
            repeatable_group=group,
            name="Item Name",
            code="item_name_row_add_permission",
            label="Item Name",
            field_type=FormField.FieldType.TEXT,
        )
        RepeatableGroupAccess.objects.create(
            group=group,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
            can_add=False,
            can_delete=True,
        )
        FieldAccess.objects.create(
            field=field,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
        )

        with self.assertRaises(ValidationError):
            self.call(
                submitted_data={
                    "items_row_add_permission": [
                        {
                            "row_id": None,
                            "item_name_row_add_permission": "New",
                        },
                    ],
                },
            )

        self.assertFalse(
            RepeatableRow.objects.filter(
                instance=self.instance,
                group=group,
            ).exists()
        )

    def test_repeatable_row_delete_is_rejected_without_group_delete_permission(self):
        group = FormRepeatableGroup.objects.create(
            section=self.section,
            name="Items Row Delete Permission",
            code="items_row_delete_permission",
            order=12,
        )
        field = FormField.objects.create(
            section=self.section,
            repeatable_group=group,
            name="Item Name",
            code="item_name_row_delete_permission",
            label="Item Name",
            field_type=FormField.FieldType.TEXT,
        )
        row = RepeatableRow.objects.create(
            instance=self.instance,
            group=group,
            row_order=0,
        )
        RepeatableGroupAccess.objects.create(
            group=group,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
            can_add=True,
            can_delete=False,
        )
        FieldAccess.objects.create(
            field=field,
            step=self.step,
            user=self.user,
            can_view=True,
            can_edit=True,
        )

        with self.assertRaises(ValidationError):
            self.call(
                submitted_data={
                    "items_row_delete_permission": [],
                },
            )

        self.assertTrue(
            RepeatableRow.objects.filter(pk=row.pk).exists()
        )

    def test_save_requires_edit_mode(self):
        with self.assertRaises(ValidationError):
            self.call(edit_mode=False)

    def test_save_rejects_submitted_step(self):
        self.execution.is_submitted = True
        self.execution.save(update_fields=["is_submitted"])

        with self.assertRaises(ValidationError):
            self.call()

    def test_save_rejects_step_from_another_workflow(self):
        other_workflow = Workflow.objects.create(
            name="Other Workflow",
            code="OTHER_DRAFT_WF",
        )
        other_step = WorkflowStep.objects.create(
            workflow=other_workflow,
            name="Other Step",
            code="OTHER_STEP",
            order=1,
        )

        with self.assertRaises(ValidationError):
            self.call(step=other_step)

    def test_save_rejects_non_current_step(self):
        another_step = WorkflowStep.objects.create(
            workflow=self.workflow,
            name="Another Step",
            code="ANOTHER_STEP",
            order=2,
        )

        with self.assertRaises(ValidationError):
            self.call(step=another_step)

    def test_save_requires_step_execution(self):
        self.execution.delete()

        with self.assertRaises(ValidationError):
            self.call()

    def test_missing_form_is_rejected(self):
        self.form.is_active = False
        self.form.save(update_fields=["is_active"])

        with self.assertRaises(ValidationError):
            self.call()

    def test_repeatable_payload_is_normalized_with_stable_row_identity(self):
        group = FormRepeatableGroup.objects.create(
            section=self.section,
            name="Items",
            code="items",
            order=1,
        )
        field = FormField.objects.create(
            section=self.section,
            repeatable_group=group,
            name="Item Name",
            code="item_name",
            label="Item Name",
            field_type=FormField.FieldType.TEXT,
        )
        self.grant_repeatable_write_permissions(group, field)

        existing_row = RepeatableRow.objects.create(
            instance=self.instance,
            group=group,
            row_order=0,
        )

        result = self.call(
            submitted_data={
                "customer_name": "Ehsan",
                "items": [
                    {
                        "row_id": existing_row.pk,
                        "item_name": "First",
                    },
                    {
                        "row_id": None,
                        "item_name": "Second",
                    },
                ],
            },
        )

        rows = result.normalized_payload.repeatable_groups["items"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].row_id, existing_row.pk)
        self.assertEqual(rows[0].fields, {"item_name": "First"})
        self.assertIsNone(rows[1].row_id)
        self.assertEqual(rows[1].fields, {"item_name": "Second"})
        self.assertEqual(
            result.normalized_payload.normal_fields,
            {"customer_name": "Ehsan"},
        )
        self.assertEqual(field.repeatable_group_id, group.pk)

    def test_invalid_repeatable_payload_shape_is_rejected(self):
        FormRepeatableGroup.objects.create(
            section=self.section,
            name="Items",
            code="items",
            order=1,
        )

        with self.assertRaises(ValidationError):
            self.call(
                submitted_data={
                    "items": {"row_id": 1},
                },
            )

    def test_invalid_row_identity_is_rejected(self):
        FormRepeatableGroup.objects.create(
            section=self.section,
            name="Items",
            code="items",
            order=1,
        )

        with self.assertRaises(ValidationError):
            self.call(
                submitted_data={
                    "items": [
                        {
                            "row_id": "12",
                        },
                    ],
                },
            )

    def test_nested_repeatable_groups_are_normalized_recursively(self):
        parent = FormRepeatableGroup.objects.create(
            section=self.section,
            name="Parents",
            code="parents",
            order=1,
        )
        child = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=parent,
            name="Children",
            code="children",
            order=2,
        )
        parent_field = FormField.objects.create(
            section=self.section,
            repeatable_group=parent,
            name="Parent Name",
            code="parent_name",
            label="Parent Name",
            field_type=FormField.FieldType.TEXT,
        )
        child_field = FormField.objects.create(
            section=self.section,
            repeatable_group=child,
            name="Child Name",
            code="child_name",
            label="Child Name",
            field_type=FormField.FieldType.TEXT,
        )
        self.grant_repeatable_write_permissions(parent, parent_field)
        self.grant_repeatable_write_permissions(child, child_field)

        parent_row_db = RepeatableRow.objects.create(
            instance=self.instance,
            group=parent,
            row_order=0,
        )
        child_row_db = RepeatableRow.objects.create(
            instance=self.instance,
            group=child,
            parent_row=parent_row_db,
            row_order=0,
        )

        result = self.call(
            submitted_data={
                "parents": [
                    {
                        "row_id": parent_row_db.pk,
                        "parent_name": "Parent",
                        "children": [
                            {
                                "row_id": child_row_db.pk,
                                "child_name": "Child",
                            },
                        ],
                    },
                ],
            },
        )

        parent_row = result.normalized_payload.repeatable_groups["parents"][0]
        child_row = parent_row.child_groups["children"][0]

        self.assertEqual(parent_row.row_id, parent_row_db.pk)
        self.assertEqual(parent_row.fields, {"parent_name": "Parent"})
        self.assertEqual(child_row.row_id, child_row_db.pk)
        self.assertEqual(child_row.fields, {"child_name": "Child"})

    def test_existing_row_id_must_belong_to_same_instance_and_group(self):
        group = FormRepeatableGroup.objects.create(
            section=self.section, name="Items", code="items_identity", order=1,
        )
        other_group = FormRepeatableGroup.objects.create(
            section=self.section, name="Other", code="other_identity", order=2,
        )
        FormField.objects.create(
            section=self.section, repeatable_group=group,
            name="Item", code="item_name", label="Item",
            field_type=FormField.FieldType.TEXT,
        )
        row = RepeatableRow.objects.create(
            instance=self.instance, group=other_group, row_order=0,
        )
        with self.assertRaises(ValidationError):
            self.call(submitted_data={"items_identity": [{"row_id": row.pk, "item_name": "x"}]})

    def test_existing_row_id_from_another_instance_is_rejected(self):
        group = FormRepeatableGroup.objects.create(
            section=self.section, name="Items", code="items_other_instance", order=1,
        )
        FormField.objects.create(
            section=self.section, repeatable_group=group,
            name="Item", code="item_name", label="Item",
            field_type=FormField.FieldType.TEXT,
        )
        other_instance = WorkflowInstance.objects.create(
            workflow=self.workflow, current_step=self.step, started_by=self.user,
        )
        row = RepeatableRow.objects.create(
            instance=other_instance, group=group, row_order=0,
        )
        with self.assertRaises(ValidationError):
            self.call(submitted_data={"items_other_instance": [{"row_id": row.pk}]})

    def test_unknown_existing_row_id_is_rejected(self):
        FormRepeatableGroup.objects.create(
            section=self.section, name="Items", code="items_unknown", order=1,
        )
        with self.assertRaises(ValidationError):
            self.call(submitted_data={"items_unknown": [{"row_id": 999999}]})

    def test_duplicate_row_id_in_payload_is_rejected(self):
        group = FormRepeatableGroup.objects.create(
            section=self.section, name="Items", code="items_duplicate", order=1,
        )
        FormField.objects.create(
            section=self.section, repeatable_group=group,
            name="Item", code="item_name", label="Item",
            field_type=FormField.FieldType.TEXT,
        )
        row = RepeatableRow.objects.create(
            instance=self.instance, group=group, row_order=0,
        )
        with self.assertRaises(ValidationError):
            self.call(submitted_data={"items_duplicate": [
                {"row_id": row.pk, "item_name": "a"},
                {"row_id": row.pk, "item_name": "b"},
            ]})

    def test_existing_nested_row_must_have_submitted_parent(self):
        parent = FormRepeatableGroup.objects.create(
            section=self.section, name="Parents", code="parents_identity", order=1,
        )
        child = FormRepeatableGroup.objects.create(
            section=self.section, parent_group=parent,
            name="Children", code="children_identity", order=2,
        )
        parent_row = RepeatableRow.objects.create(
            instance=self.instance, group=parent, row_order=0,
        )
        other_parent_row = RepeatableRow.objects.create(
            instance=self.instance, group=parent, row_order=1,
        )
        child_row = RepeatableRow.objects.create(
            instance=self.instance, group=child,
            parent_row=other_parent_row, row_order=0,
        )
        with self.assertRaises(ValidationError):
            self.call(submitted_data={"parents_identity": [{
                "row_id": parent_row.pk,
                "children_identity": [{"row_id": child_row.pk}],
            }]})


    def _create_device_system_fields_for_identity_tests(self, code_prefix):
        group = FormRepeatableGroup.objects.create(
            section=self.section,
            name=f"Devices {code_prefix}",
            code=f"devices_{code_prefix.lower()}",
            group_type=FormRepeatableGroup.GroupType.DEVICE,
            order=20,
        )
        fields = {}
        definitions = (
            (FormField.SystemKey.IMEI, "imei", FormField.FieldType.TEXT),
            (FormField.SystemKey.DEVICE_TYPE, "device_type", FormField.FieldType.SELECT),
            (FormField.SystemKey.DEVICE_MODEL, "device_model", FormField.FieldType.SELECT),
        )
        for order, (system_key, suffix, field_type) in enumerate(definitions):
            field = FormField.objects.create(
                section=self.section,
                repeatable_group=group,
                name=f"{code_prefix} {suffix}",
                code=f"{code_prefix.lower()}_{suffix}",
                label=f"{code_prefix} {suffix}",
                field_type=field_type,
                system_key=system_key,
                order=order,
            )
            fields[system_key] = field
            self.grant_repeatable_write_permissions(group, field)
        return group, fields

    def test_save_reuses_existing_device_on_create_by_imei(self):
        group, fields = self._create_device_system_fields_for_identity_tests(
            "CREATE_REUSE",
        )
        device_type = DeviceType.objects.create(
            name="Create Reuse Type",
            code="DRAFT_CREATE_REUSE_TYPE",
        )
        device_model = DeviceModel.objects.create(
            device_type=device_type,
            brand="Test",
            name="Create Reuse Model",
            code="DRAFT_CREATE_REUSE_MODEL",
        )
        device = Device.objects.create(device_model=device_model)
        DeviceIdentifier.objects.create(
            device=device,
            identifier_type=DeviceIdentifier.IdentifierType.IMEI,
            value="810000000000001",
        )

        result = self.call(
            submitted_data={
                group.code: [
                    {
                        "create_reuse_imei": "810000000000001",
                        "create_reuse_device_type": device_type.pk,
                        "create_reuse_device_model": device_model.pk,
                    },
                ],
            },
        )

        instance_device = InstanceDevice.objects.get(instance=self.instance)
        self.assertEqual(instance_device.device_id, device.pk)
        self.assertEqual(instance_device.draft_imei, "")
        self.assertIsNone(instance_device.draft_device_model_id)
        self.assertIsNone(instance_device.draft_device_type_id)
        self.assertTrue(result.saved)

    def test_save_resolves_unresolved_device_by_existing_imei(self):
        group, fields = self._create_device_system_fields_for_identity_tests(
            "RESOLVE",
        )
        device_type = DeviceType.objects.create(
            name="Resolve Type",
            code="DRAFT_RESOLVE_TYPE",
        )
        device_model = DeviceModel.objects.create(
            device_type=device_type,
            brand="Test",
            name="Resolve Model",
            code="DRAFT_RESOLVE_MODEL",
        )
        device = Device.objects.create(device_model=device_model)
        DeviceIdentifier.objects.create(
            device=device,
            identifier_type=DeviceIdentifier.IdentifierType.IMEI,
            value="820000000000002",
        )
        instance_device = InstanceDevice.objects.create(
            instance=self.instance,
            device=None,
            draft_imei="820000000000099",
            draft_device_model=device_model,
            draft_device_type=device_type,
        )
        row = RepeatableRow.objects.create(
            instance=self.instance,
            group=group,
            instance_device=instance_device,
            row_order=0,
        )

        result = self.call(
            submitted_data={
                group.code: [
                    {
                        "row_id": row.pk,
                        "resolve_imei": "820000000000002",
                        "resolve_device_type": device_type.pk,
                        "resolve_device_model": device_model.pk,
                    },
                ],
            },
        )

        instance_device.refresh_from_db()
        self.assertEqual(instance_device.device_id, device.pk)
        self.assertEqual(instance_device.draft_imei, "")
        self.assertIsNone(instance_device.draft_device_model_id)
        self.assertIsNone(instance_device.draft_device_type_id)
        self.assertTrue(result.saved)

    def test_save_allows_resolved_device_model_change(self):
        group, fields = self._create_device_system_fields_for_identity_tests(
            "MODEL_CHANGE",
        )
        device_type = DeviceType.objects.create(
            name="Model Change Type",
            code="DRAFT_MODEL_CHANGE_TYPE",
        )
        original_model = DeviceModel.objects.create(
            device_type=device_type,
            brand="Test",
            name="Original Model",
            code="DRAFT_MODEL_CHANGE_ORIGINAL",
        )
        target_model = DeviceModel.objects.create(
            device_type=device_type,
            brand="Test",
            name="Target Model",
            code="DRAFT_MODEL_CHANGE_TARGET",
        )
        device = Device.objects.create(device_model=original_model)
        DeviceIdentifier.objects.create(
            device=device,
            identifier_type=DeviceIdentifier.IdentifierType.IMEI,
            value="830000000000003",
        )
        instance_device = InstanceDevice.objects.create(
            instance=self.instance,
            device=device,
        )
        row = RepeatableRow.objects.create(
            instance=self.instance,
            group=group,
            instance_device=instance_device,
            row_order=0,
        )

        result = self.call(
            submitted_data={
                group.code: [
                    {
                        "row_id": row.pk,
                        "model_change_imei": "830000000000003",
                        "model_change_device_type": device_type.pk,
                        "model_change_device_model": target_model.pk,
                    },
                ],
            },
        )

        device.refresh_from_db()
        self.assertEqual(device.device_model_id, target_model.pk)
        self.assertTrue(result.saved)

    def test_save_rejects_imei_change_on_resolved_device(self):
        group, fields = self._create_device_system_fields_for_identity_tests(
            "IMEI_CHANGE",
        )
        device_type = DeviceType.objects.create(
            name="IMEI Change Type",
            code="DRAFT_IMEI_CHANGE_TYPE",
        )
        device_model = DeviceModel.objects.create(
            device_type=device_type,
            brand="Test",
            name="IMEI Change Model",
            code="DRAFT_IMEI_CHANGE_MODEL",
        )
        device = Device.objects.create(device_model=device_model)
        DeviceIdentifier.objects.create(
            device=device,
            identifier_type=DeviceIdentifier.IdentifierType.IMEI,
            value="840000000000004",
        )
        instance_device = InstanceDevice.objects.create(
            instance=self.instance,
            device=device,
        )
        row = RepeatableRow.objects.create(
            instance=self.instance,
            group=group,
            instance_device=instance_device,
            row_order=0,
        )

        with self.assertRaises(ValidationError):
            self.call(
                submitted_data={
                    group.code: [
                        {
                            "row_id": row.pk,
                            "imei_change_imei": "840000000000005",
                            "imei_change_device_type": device_type.pk,
                            "imei_change_device_model": device_model.pk,
                        },
                    ],
                },
            )

        self.assertEqual(
            DeviceIdentifier.objects.get(device=device).value,
            "840000000000004",
        )

    def test_save_rejects_device_model_type_mismatch(self):
        group, fields = self._create_device_system_fields_for_identity_tests(
            "MISMATCH",
        )
        first_type = DeviceType.objects.create(
            name="Mismatch Type A",
            code="DRAFT_MISMATCH_TYPE_A",
        )
        second_type = DeviceType.objects.create(
            name="Mismatch Type B",
            code="DRAFT_MISMATCH_TYPE_B",
        )
        model = DeviceModel.objects.create(
            device_type=first_type,
            brand="Test",
            name="Mismatch Model",
            code="DRAFT_MISMATCH_MODEL",
        )

        with self.assertRaises(ValidationError):
            self.call(
                submitted_data={
                    group.code: [
                        {
                            "row_id": None,
                            "mismatch_device_type": second_type.pk,
                            "mismatch_device_model": model.pk,
                        },
                    ],
                },
            )

        self.assertFalse(
            InstanceDevice.objects.filter(instance=self.instance).exists()
        )

    def test_save_rejects_duplicate_existing_device_in_same_instance(self):
        group, fields = self._create_device_system_fields_for_identity_tests(
            "DUPLICATE",
        )
        device_type = DeviceType.objects.create(
            name="Duplicate Type",
            code="DRAFT_DUPLICATE_TYPE",
        )
        device_model = DeviceModel.objects.create(
            device_type=device_type,
            brand="Test",
            name="Duplicate Model",
            code="DRAFT_DUPLICATE_MODEL",
        )
        device = Device.objects.create(device_model=device_model)
        DeviceIdentifier.objects.create(
            device=device,
            identifier_type=DeviceIdentifier.IdentifierType.IMEI,
            value="850000000000006",
        )
        existing_instance_device = InstanceDevice.objects.create(
            instance=self.instance,
            device=device,
        )
        RepeatableRow.objects.create(
            instance=self.instance,
            group=group,
            instance_device=existing_instance_device,
            row_order=0,
        )

        with self.assertRaises(ValidationError):
            self.call(
                submitted_data={
                    group.code: [
                        {
                            "row_id": None,
                            "duplicate_imei": "850000000000006",
                            "duplicate_device_type": device_type.pk,
                            "duplicate_device_model": device_model.pk,
                        },
                    ],
                },
            )

        self.assertEqual(
            InstanceDevice.objects.filter(instance=self.instance, is_active=True).count(),
            1,
        )



    def test_real_post_adapter_to_save_preserves_two_root_trees(self):
        parent_group = FormRepeatableGroup.objects.create(
            section=self.section,
            name="Parents",
            code="parents_post_to_save",
            order=10,
        )
        parent_field = FormField.objects.create(
            section=self.section,
            repeatable_group=parent_group,
            name="Address",
            code="address_post_to_save",
            label="Address",
            field_type=FormField.FieldType.TEXTAREA,
            order=0,
        )
        child_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=parent_group,
            name="Children",
            code="children_post_to_save",
            order=11,
        )
        child_field = FormField.objects.create(
            section=self.section,
            repeatable_group=child_group,
            name="Child Name",
            code="child_name_post_to_save",
            label="Child Name",
            field_type=FormField.FieldType.TEXT,
            order=0,
        )
        self.grant_repeatable_write_permissions(parent_group, parent_field)
        self.grant_repeatable_write_permissions(child_group, child_field)

        post = QueryDict("", mutable=True)
        post.update({
            "parents_post_to_save_0_address_post_to_save": "آقایی",
            "parents_post_to_save_0_children_post_to_save_0_child_name_post_to_save": "فرزند آقایی",
            "parents_post_to_save_1_address_post_to_save": "صمدی",
            "parents_post_to_save_1_children_post_to_save_0_child_name_post_to_save": "فرزند صمدی",
        })

        payload = OperatorPanelFormPostAdapter.adapt(
            form=self.form,
            submitted_data=post,
            instance=self.instance,
        )
        self.assertEqual(
            payload["parents_post_to_save"],
            [
                {
                    "address_post_to_save": "آقایی",
                    "children_post_to_save": [
                        {"child_name_post_to_save": "فرزند آقایی"},
                    ],
                },
                {
                    "address_post_to_save": "صمدی",
                    "children_post_to_save": [
                        {"child_name_post_to_save": "فرزند صمدی"},
                    ],
                },
            ],
        )

        result = self.call(submitted_data=payload)
        self.assertTrue(result.saved)

        parent_rows = list(
            RepeatableRow.objects.filter(
                instance=self.instance,
                group=parent_group,
            ).order_by("row_order", "pk")
        )
        self.assertEqual(len(parent_rows), 2)
        self.assertEqual(
            [row.values.get(field=parent_field).text_value for row in parent_rows],
            ["آقایی", "صمدی"],
        )

        child_rows = list(
            RepeatableRow.objects.filter(
                instance=self.instance,
                group=child_group,
            ).order_by("parent_row_id", "row_order", "pk")
        )
        self.assertEqual(len(child_rows), 2)
        self.assertEqual(
            [row.parent_row_id for row in child_rows],
            [parent_rows[0].pk, parent_rows[1].pk],
        )
        self.assertEqual(
            [row.values.get(field=child_field).text_value for row in child_rows],
            ["فرزند آقایی", "فرزند صمدی"],
        )

        post = QueryDict("", mutable=True)
        post.update({
            "parents_post_to_save_0_address_post_to_save": "آقایی تغییرکرده",
            "parents_post_to_save_0_children_post_to_save_0_child_name_post_to_save": "فرزند آقایی جدید",
            "parents_post_to_save_1_address_post_to_save": "صمدی تغییرکرده",
            "parents_post_to_save_1_children_post_to_save_0_child_name_post_to_save": "فرزند صمدی جدید",
        })
        post["parents_post_to_save_0__id"] = str(parent_rows[0].pk)
        post["parents_post_to_save_0_children_post_to_save_0__id"] = str(child_rows[0].pk)
        post["parents_post_to_save_1__id"] = str(parent_rows[1].pk)
        post["parents_post_to_save_1_children_post_to_save_0__id"] = str(child_rows[1].pk)

        payload = OperatorPanelFormPostAdapter.adapt(
            form=self.form,
            submitted_data=post,
            instance=self.instance,
        )
        result = self.call(submitted_data=payload)
        self.assertTrue(result.saved)

        parent_rows = list(
            RepeatableRow.objects.filter(
                instance=self.instance,
                group=parent_group,
            ).order_by("row_order", "pk")
        )
        self.assertEqual(
            [row.values.get(field=parent_field).text_value for row in parent_rows],
            ["آقایی تغییرکرده", "صمدی تغییرکرده"],
        )
        child_rows = list(
            RepeatableRow.objects.filter(
                instance=self.instance,
                group=child_group,
            ).order_by("parent_row_id", "row_order", "pk")
        )
        self.assertEqual(
            [row.parent_row_id for row in child_rows],
            [parent_rows[0].pk, parent_rows[1].pk],
        )
        self.assertEqual(
            [row.values.get(field=child_field).text_value for row in child_rows],
            ["فرزند آقایی جدید", "فرزند صمدی جدید"],
        )

    def test_adding_children_to_both_root_rows_preserves_each_root_and_child(self):
        parent_group = FormRepeatableGroup.objects.create(
            section=self.section,
            name="Parents",
            code="parents_child_regression",
            order=10,
        )
        parent_field = FormField.objects.create(
            section=self.section,
            repeatable_group=parent_group,
            name="Address",
            code="address_child_regression",
            label="Address",
            field_type=FormField.FieldType.TEXTAREA,
            order=0,
        )
        child_group = FormRepeatableGroup.objects.create(
            section=self.section,
            parent_group=parent_group,
            name="Children",
            code="children_child_regression",
            order=11,
        )
        child_field = FormField.objects.create(
            section=self.section,
            repeatable_group=child_group,
            name="Child Name",
            code="child_name_regression",
            label="Child Name",
            field_type=FormField.FieldType.TEXT,
            order=0,
        )
        self.grant_repeatable_write_permissions(parent_group, parent_field)
        self.grant_repeatable_write_permissions(child_group, child_field)

        first_save = self.call(
            submitted_data={
                "parents_child_regression": [
                    {
                        "row_id": None,
                        "address_child_regression": "آقایی",
                    },
                    {
                        "row_id": None,
                        "address_child_regression": "صمدی",
                    },
                ],
            },
        )
        self.assertTrue(first_save.saved)

        parent_rows = list(
            RepeatableRow.objects.filter(
                instance=self.instance,
                group=parent_group,
            ).order_by("row_order", "pk")
        )
        self.assertEqual(
            [row.values.get(field=parent_field).text_value for row in parent_rows],
            ["آقایی", "صمدی"],
        )

        second_save = self.call(
            submitted_data={
                "parents_child_regression": [
                    {
                        "row_id": parent_rows[0].pk,
                        "address_child_regression": "آقایی",
                        "children_child_regression": [
                            {
                                "row_id": None,
                                "child_name_regression": "فرزند آقایی",
                            },
                        ],
                    },
                    {
                        "row_id": parent_rows[1].pk,
                        "address_child_regression": "صمدی",
                        "children_child_regression": [
                            {
                                "row_id": None,
                                "child_name_regression": "فرزند صمدی",
                            },
                        ],
                    },
                ],
            },
        )
        self.assertTrue(second_save.saved)

        parent_rows = list(
            RepeatableRow.objects.filter(
                instance=self.instance,
                group=parent_group,
            ).order_by("row_order", "pk")
        )
        self.assertEqual(
            [row.values.get(field=parent_field).text_value for row in parent_rows],
            ["آقایی", "صمدی"],
        )

        child_rows = list(
            RepeatableRow.objects.filter(
                instance=self.instance,
                group=child_group,
            ).order_by("parent_row_id", "row_order", "pk")
        )
        self.assertEqual(child_rows.__len__(), 2)
        self.assertEqual(
            [row.parent_row_id for row in child_rows],
            [parent_rows[0].pk, parent_rows[1].pk],
        )
        self.assertEqual(
            [
                row.values.get(field=child_field).text_value
                for row in child_rows
            ],
            ["فرزند آقایی", "فرزند صمدی"],
        )

    def test_ten_device_lifecycle_round_trip_is_idempotent(self):
        """Exercise mixed device identities through create, edit, delete and resave."""
        group, fields = self._create_device_system_fields_for_identity_tests(
            "TEN_DEVICE_LIFECYCLE",
        )
        device_type = DeviceType.objects.create(
            name="Ten Device Lifecycle Type",
            code="TEN_DEVICE_LIFECYCLE_TYPE",
            is_active=True,
        )
        device_model = DeviceModel.objects.create(
            device_type=device_type,
            brand="Test",
            name="Ten Device Lifecycle Model",
            code="TEN_DEVICE_LIFECYCLE_MODEL",
            is_active=True,
        )

        problem_field = FormField.objects.create(
            section=self.section,
            repeatable_group=group,
            name="Lifecycle Problem",
            code="ten_device_lifecycle_problem",
            label="Lifecycle Problem",
            field_type=FormField.FieldType.TEXT,
            system_key=FormField.SystemKey.REPORTED_PROBLEM,
            order=3,
        )
        color_field = FormField.objects.create(
            section=self.section,
            repeatable_group=group,
            name="Lifecycle Marker",
            code="ten_device_lifecycle_marker",
            label="Lifecycle Marker",
            field_type=FormField.FieldType.TEXT,
            system_key=FormField.SystemKey.NONE,
            order=4,
        )
        self.grant_repeatable_write_permissions(group, problem_field)
        self.grant_repeatable_write_permissions(group, color_field)

        existing_imeis = {
            "existing-keep": "810000000000001",
            "existing-delete": "810000000000002",
        }
        existing_devices = {}
        for marker, imei in existing_imeis.items():
            device = Device.objects.create(device_model=device_model)
            DeviceIdentifier.objects.create(
                device=device,
                identifier_type=DeviceIdentifier.IdentifierType.IMEI,
                value=imei,
            )
            existing_devices[marker] = device

        def payload_row(marker, imei, *, has_model=True, row_id=None, problem=None):
            row = {
                "ten_device_lifecycle_imei": imei,
                "ten_device_lifecycle_device_type": device_type.pk,
                "ten_device_lifecycle_device_model": (
                    device_model.pk if has_model else ""
                ),
                "ten_device_lifecycle_problem": problem or f"Problem {marker}",
                "ten_device_lifecycle_marker": marker,
            }
            if row_id is not None:
                row["row_id"] = row_id
            return row

        initial_rows = [
            payload_row("existing-keep", existing_imeis["existing-keep"]),
            payload_row("existing-delete", existing_imeis["existing-delete"]),
            payload_row("new-imei-keep", "820000000000001"),
            payload_row("new-imei-delete", "820000000000002"),
            payload_row("new-blank-keep", ""),
            payload_row("new-blank-delete", ""),
            payload_row(
                "unresolved-imei-keep",
                "830000000000001",
                has_model=False,
            ),
            payload_row(
                "unresolved-imei-delete",
                "830000000000002",
                has_model=False,
            ),
            payload_row(
                "unresolved-blank-keep",
                "",
                has_model=False,
            ),
            payload_row(
                "unresolved-blank-delete",
                "",
                has_model=False,
            ),
        ]
        first_result = self.call(
            submitted_data={group.code: initial_rows},
        )
        self.assertTrue(first_result.saved)

        def rows_by_marker():
            result = {}
            rows = (
                RepeatableRow.objects.filter(
                    instance=self.instance,
                    group=group,
                )
                .select_related("instance_device")
                .order_by("row_order", "pk")
            )
            for row in rows:
                marker_value = row.values.get(field=color_field)
                result[marker_value.text_value] = row
            return result

        first_rows = rows_by_marker()
        self.assertEqual(set(first_rows), {
            "existing-keep",
            "existing-delete",
            "new-imei-keep",
            "new-imei-delete",
            "new-blank-keep",
            "new-blank-delete",
            "unresolved-imei-keep",
            "unresolved-imei-delete",
            "unresolved-blank-keep",
            "unresolved-blank-delete",
        })
        self.assertEqual(
            first_rows["existing-keep"].instance_device.device_id,
            existing_devices["existing-keep"].pk,
        )
        self.assertEqual(
            first_rows["existing-delete"].instance_device.device_id,
            existing_devices["existing-delete"].pk,
        )
        for marker in ("new-imei-keep", "new-imei-delete",
                       "new-blank-keep", "new-blank-delete"):
            self.assertIsNotNone(first_rows[marker].instance_device.device_id)
            self.assertEqual(
                first_rows[marker].instance_device.device_origin,
                InstanceDevice.DeviceOrigin.NEW,
            )
        for marker in (
            "unresolved-imei-keep",
            "unresolved-imei-delete",
            "unresolved-blank-keep",
            "unresolved-blank-delete",
        ):
            self.assertIsNone(first_rows[marker].instance_device.device_id)

        # Return to edit mode: keep one representative of every identity
        # category, edit it, and omit its paired row to exercise deletion.
        second_rows = [
            payload_row(
                "existing-keep",
                existing_imeis["existing-keep"],
                row_id=first_rows["existing-keep"].pk,
                problem="Updated existing device",
            ),
            payload_row(
                "new-imei-keep",
                "820000000000101",
                row_id=first_rows["new-imei-keep"].pk,
                problem="Updated new IMEI device",
            ),
            payload_row(
                "new-blank-keep",
                "820000000000102",
                row_id=first_rows["new-blank-keep"].pk,
                problem="Updated formerly blank-IMEI device",
            ),
            payload_row(
                "unresolved-imei-keep",
                "830000000000101",
                has_model=False,
                row_id=first_rows["unresolved-imei-keep"].pk,
                problem="Updated unresolved IMEI device",
            ),
            payload_row(
                "unresolved-blank-keep",
                "",
                has_model=False,
                row_id=first_rows["unresolved-blank-keep"].pk,
                problem="Updated unresolved blank-IMEI device",
            ),
        ]
        second_result = self.call(
            submitted_data={group.code: second_rows},
            edit_mode=True,
        )
        self.assertTrue(second_result.saved)

        retained_rows = rows_by_marker()
        self.assertEqual(
            set(retained_rows),
            {
                "existing-keep",
                "new-imei-keep",
                "new-blank-keep",
                "unresolved-imei-keep",
                "unresolved-blank-keep",
            },
        )
        self.assertEqual(
            RepeatableRow.objects.filter(instance=self.instance, group=group).count(),
            5,
        )
        self.assertEqual(
            InstanceDevice.objects.filter(instance=self.instance, is_active=True).count(),
            5,
        )
        self.assertEqual(
            InstanceDevice.objects.filter(instance=self.instance, is_active=False).count(),
            5,
        )

        for marker in (
            "existing-delete",
            "new-imei-delete",
            "new-blank-delete",
            "unresolved-imei-delete",
            "unresolved-blank-delete",
        ):
            self.assertFalse(
                RepeatableRow.objects.filter(pk=first_rows[marker].pk).exists(),
                marker,
            )
            deleted_instance_device = InstanceDevice.objects.get(
                pk=first_rows[marker].instance_device_id,
            )
            self.assertFalse(deleted_instance_device.is_active, marker)

        existing_keep = retained_rows["existing-keep"].instance_device
        self.assertEqual(existing_keep.device_id, existing_devices["existing-keep"].pk)
        self.assertEqual(
            existing_keep.device.identifiers.get(
                identifier_type=DeviceIdentifier.IdentifierType.IMEI,
            ).value,
            existing_imeis["existing-keep"],
        )
        self.assertEqual(existing_keep.reported_problem, "Updated existing device")

        new_imei_keep = retained_rows["new-imei-keep"].instance_device
        self.assertEqual(new_imei_keep.device_origin, InstanceDevice.DeviceOrigin.NEW)
        self.assertEqual(
            new_imei_keep.device.identifiers.get(
                identifier_type=DeviceIdentifier.IdentifierType.IMEI,
            ).value,
            "820000000000101",
        )
        self.assertEqual(new_imei_keep.reported_problem, "Updated new IMEI device")

        new_blank_keep = retained_rows["new-blank-keep"].instance_device
        self.assertEqual(new_blank_keep.device_origin, InstanceDevice.DeviceOrigin.NEW)
        self.assertEqual(
            new_blank_keep.device.identifiers.get(
                identifier_type=DeviceIdentifier.IdentifierType.IMEI,
            ).value,
            "820000000000102",
        )
        self.assertEqual(
            new_blank_keep.reported_problem,
            "Updated formerly blank-IMEI device",
        )

        unresolved_imei_keep = retained_rows["unresolved-imei-keep"].instance_device
        self.assertIsNone(unresolved_imei_keep.device_id)
        self.assertEqual(unresolved_imei_keep.draft_imei, "830000000000101")
        self.assertEqual(
            unresolved_imei_keep.draft_device_type_id,
            device_type.pk,
        )
        self.assertEqual(unresolved_imei_keep.draft_device_model_id, None)
        self.assertEqual(
            unresolved_imei_keep.reported_problem,
            "Updated unresolved IMEI device",
        )

        unresolved_blank_keep = retained_rows["unresolved-blank-keep"].instance_device
        self.assertIsNone(unresolved_blank_keep.device_id)
        self.assertEqual(unresolved_blank_keep.draft_imei, "")
        self.assertEqual(
            unresolved_blank_keep.draft_device_type_id,
            device_type.pk,
        )
        self.assertEqual(unresolved_blank_keep.draft_device_model_id, None)
        self.assertEqual(
            unresolved_blank_keep.reported_problem,
            "Updated unresolved blank-IMEI device",
        )

        # Re-submit the exact edit payload. The second save must be idempotent:
        # no duplicate rows/devices/identifiers and no changes to persisted values.
        def snapshot():
            instance_devices = list(
                InstanceDevice.objects.filter(instance=self.instance)
                .order_by("pk")
                .values_list(
                    "pk", "device_id", "device_origin", "draft_imei",
                    "draft_device_model_id", "draft_device_type_id", "is_active",
                    "reported_problem", "description", "warranty_status", "status",
                )
            )
            device_ids = {
                device_id
                for _, device_id, *_ in instance_devices
                if device_id is not None
            }
            devices = list(
                Device.objects.filter(pk__in=device_ids)
                .order_by("pk")
                .values_list("pk", "device_model_id", "description")
            )
            identifiers = list(
                DeviceIdentifier.objects.filter(device_id__in=device_ids)
                .order_by("pk")
                .values_list("pk", "device_id", "identifier_type", "value")
            )
            rows = list(
                RepeatableRow.objects.filter(instance=self.instance, group=group)
                .order_by("pk")
                .values_list("pk", "instance_device_id", "parent_row_id", "row_order")
            )
            values = list(
                RepeatableRowValue.objects.filter(row__in=[
                    row[0] for row in rows
                ])
                .order_by("pk")
                .values_list("pk", "row_id", "field_id", "text_value")
            )
            return instance_devices, devices, identifiers, rows, values

        before_resave = snapshot()
        third_result = self.call(
            submitted_data={group.code: second_rows},
            edit_mode=True,
        )
        self.assertTrue(third_result.saved)
        self.assertEqual(snapshot(), before_resave)



    def test_only_active_execution_assignee_can_save_draft(self):
        other_user = get_user_model().objects.create_user(
            username="draft-save-other-user",
            password="password",
        )

        with self.assertRaises(ValidationError):
            self.call(
                user=other_user,
                submitted_data={"customer_name": "Unauthorized"},
            )

        self.assertFalse(
            FormData.objects.filter(instance=self.instance).exists()
        )

    def test_execution_without_assignee_cannot_save_draft(self):
        self.execution.assigned_to = None
        self.execution.save(update_fields=["assigned_to"])

        with self.assertRaises(ValidationError):
            self.call(
                submitted_data={"customer_name": "Unassigned"},
            )

        self.assertFalse(
            FormData.objects.filter(instance=self.instance).exists()
        )

    def test_previous_execution_assignee_cannot_save_after_reassignment(self):
        other_user = get_user_model().objects.create_user(
            username="draft-save-new-assignee",
            password="password",
        )
        WorkflowStepExecution.objects.create(
            instance=self.instance,
            workflow_step=self.step,
            performed_by=other_user,
            assigned_to=other_user,
        )

        with self.assertRaises(ValidationError):
            self.call(
                submitted_data={"customer_name": "Stale assignee"},
            )

        self.assertFalse(
            FormData.objects.filter(instance=self.instance).exists()
        )


    def test_user_without_execute_permission_cannot_save_draft(self):
        self.execute_permission.delete()

        with self.assertRaises(ValidationError):
            self.call(submitted_data={"customer_name": "No execute permission"})

        self.assertFalse(
            FormData.objects.filter(instance=self.instance).exists()
        )

    def test_explicit_execute_deny_overrides_allow_for_draft_save(self):
        WorkflowPermission.objects.create(
            workflow=self.workflow,
            step=self.step,
            user=self.user,
            action=WorkflowPermission.Action.EXECUTE,
            effect=WorkflowPermission.Effect.DENY,
        )

        with self.assertRaises(ValidationError):
            self.call(submitted_data={"customer_name": "Explicit deny"})

        self.assertFalse(
            FormData.objects.filter(instance=self.instance).exists()
        )

    def test_inactive_membership_cannot_save_draft(self):
        self.membership.is_active = False
        self.membership.save(update_fields=["is_active"])

        with self.assertRaises(ValidationError):
            self.call(submitted_data={"customer_name": "Inactive membership"})

        self.assertFalse(
            FormData.objects.filter(instance=self.instance).exists()
        )

    def test_non_active_instance_cannot_save_draft(self):
        self.instance.status = WorkflowInstance.Status.SUSPENDED
        self.instance.save(update_fields=["status"])

        with self.assertRaises(ValidationError):
            self.call(submitted_data={"customer_name": "Suspended instance"})

        self.assertFalse(
            FormData.objects.filter(instance=self.instance).exists()
        )
