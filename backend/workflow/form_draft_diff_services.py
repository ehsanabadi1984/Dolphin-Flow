from dataclasses import dataclass
from enum import StrEnum
from uuid import uuid4

from .form_draft_payloads import NormalizedFormPayload, NormalizedRow
from decimal import Decimal, InvalidOperation

from .models import FormData, FormField, FormRepeatableGroup, RepeatableRow
from .repeatable_row_read_services import RepeatableRowReadService


class RowChangeAction(StrEnum):
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"


class RowReferenceKind(StrEnum):
    EXISTING = "existing"
    CREATE = "create"


@dataclass(frozen=True)
class RowReference:
    kind: RowReferenceKind
    value: int | str


@dataclass(frozen=True)
class RowChange:
    action: RowChangeAction
    group: FormRepeatableGroup
    row_id: int | None
    desired_row: NormalizedRow | None
    row_reference: RowReference
    parent_reference: RowReference | None


@dataclass(frozen=True)
class RepeatableGroupDiff:
    group: FormRepeatableGroup
    changes: tuple[RowChange, ...]


@dataclass(frozen=True)
class NormalFieldChange:
    field: FormField
    submitted_value: object
    persisted_value: object
    submitted_style: str
    persisted_style: str
    changed: bool


@dataclass(frozen=True)
class FormDraftDiff:
    normal_fields: tuple[NormalFieldChange, ...]
    groups: tuple[RepeatableGroupDiff, ...]


class FormDraftDiffService:
    """
    Compare the persisted RepeatableRow tree with the submitted desired state.

    This service is intentionally side-effect free:
    - no permissions
    - no validation beyond the identity contract already enforced by
      FormDraftSaveService
    - no persistence
    - normal-field and repeatable-row changes are represented only as
      immutable diff objects

    A repeatable group that is absent from the payload is untouched.
    A group explicitly present with [] means that all persisted rows in
    that group are part of the DELETE diff.
    """

    @classmethod
    def build(
        cls,
        *,
        instance,
        form,
        normalized_payload: NormalizedFormPayload,
    ) -> FormDraftDiff:
        groups_by_code = {
            group.code: group
            for section in form.sections.filter(is_active=True)
            for group in section.repeatable_groups.filter(
                is_active=True,
                parent_group__isnull=True,
            )
        }

        normal_field_changes = cls._diff_normal_fields(
            instance=instance,
            form=form,
            normalized_payload=normalized_payload,
        )

        group_diffs = []

        for group_code, desired_rows in normalized_payload.repeatable_groups.items():
            group = groups_by_code[group_code]
            changes = []
            cls._diff_group(
                instance=instance,
                group=group,
                desired_rows=desired_rows,
                parent_reference=None,
                changes=changes,
            )
            group_diffs.append(
                RepeatableGroupDiff(
                    group=group,
                    changes=tuple(changes),
                )
            )

        return FormDraftDiff(
            normal_fields=tuple(normal_field_changes),
            groups=tuple(group_diffs),
        )

    @classmethod
    def _diff_normal_fields(
        cls,
        *,
        instance,
        form,
        normalized_payload,
    ):
        form_data = (
            FormData.objects
            .filter(instance=instance)
            .first()
        )
        persisted_data = (
            form_data.data
            if form_data is not None and isinstance(form_data.data, dict)
            else {}
        )
        persisted_styles = (
            form_data.field_styles
            if form_data is not None and isinstance(form_data.field_styles, dict)
            else {}
        )

        fields = [
            field
            for section in form.sections.filter(is_active=True)
            for field in section.fields.filter(
                is_active=True,
                repeatable_group__isnull=True,
            )
        ]

        changes = []
        for field in fields:
            if (
                field.code not in normalized_payload.normal_fields
                and field.code not in normalized_payload.field_styles
            ):
                continue

            persisted_value = persisted_data.get(field.code)
            submitted_value = normalized_payload.normal_fields.get(
                field.code,
                persisted_value,
            )
            style_supported = field.field_type in (
                FormField.FieldType.TEXT,
                FormField.FieldType.TEXTAREA,
            )
            submitted_style = (
                normalized_payload.field_styles.get(
                    field.code,
                    persisted_styles.get(field.code, ""),
                )
                if style_supported
                else ""
            )
            persisted_style = (
                persisted_styles.get(field.code, "")
                if style_supported
                else ""
            )
            value_changed = cls._values_equal(
                field=field,
                submitted_value=submitted_value,
                persisted_value=persisted_value,
            ) is False
            changes.append(
                NormalFieldChange(
                    field=field,
                    submitted_value=submitted_value,
                    persisted_value=persisted_value,
                    submitted_style=submitted_style,
                    persisted_style=persisted_style,
                    changed=(
                        value_changed
                        or submitted_style != persisted_style
                    ),
                )
            )

        return changes

    @staticmethod
    def _values_equal(*, field, submitted_value, persisted_value):
        if submitted_value in ("", None) and persisted_value in ("", None):
            return True

        if field.field_type == FormField.FieldType.NUMBER:
            try:
                return Decimal(str(submitted_value)) == Decimal(
                    str(persisted_value)
                )
            except (InvalidOperation, TypeError, ValueError):
                return str(submitted_value) == str(persisted_value)

        if field.field_type == FormField.FieldType.BOOLEAN:
            if isinstance(submitted_value, bool):
                submitted_bool = submitted_value
            elif submitted_value is None or submitted_value == "":
                submitted_bool = None
            elif isinstance(submitted_value, str):
                normalized = submitted_value.strip().lower()
                submitted_bool = (
                    True
                    if normalized in {"true", "1", "yes", "on"}
                    else False
                    if normalized in {"false", "0", "no", "off"}
                    else submitted_value
                )
            else:
                submitted_bool = submitted_value

            if isinstance(persisted_value, bool):
                persisted_bool = persisted_value
            elif persisted_value is None or persisted_value == "":
                persisted_bool = None
            elif isinstance(persisted_value, str):
                normalized = persisted_value.strip().lower()
                persisted_bool = (
                    True
                    if normalized in {"true", "1", "yes", "on"}
                    else False
                    if normalized in {"false", "0", "no", "off"}
                    else persisted_value
                )
            else:
                persisted_bool = persisted_value

            return submitted_bool == persisted_bool

        if field.field_type in (
            FormField.FieldType.DATE,
            FormField.FieldType.DATETIME,
            FormField.FieldType.SELECT,
        ):
            return str(submitted_value) == str(persisted_value)

        return submitted_value == persisted_value

    @classmethod
    def _diff_group(
        cls,
        *,
        instance,
        group,
        desired_rows,
        parent_reference,
        changes,
    ):
        persisted_rows = cls._get_sibling_rows(
            instance=instance,
            group=group,
            parent_reference=parent_reference,
        )
        persisted_by_id = {row.pk: row for row in persisted_rows}
        desired_existing_ids = {
            row.row_id
            for row in desired_rows
            if row.row_id is not None
        }

        for desired_row in desired_rows:
            if desired_row.row_id is None:
                create_reference = RowReference(
                    kind=RowReferenceKind.CREATE,
                    value=str(uuid4()),
                )
                changes.append(
                    RowChange(
                        action=RowChangeAction.CREATE,
                        group=group,
                        row_id=None,
                        desired_row=desired_row,
                        row_reference=create_reference,
                        parent_reference=parent_reference,
                    )
                )
                cls._diff_child_groups(
                    instance=instance,
                    group=group,
                    desired_row=desired_row,
                    parent_reference=create_reference,
                    changes=changes,
                )
                continue

            persisted_row = persisted_by_id[desired_row.row_id]
            existing_reference = RowReference(
                kind=RowReferenceKind.EXISTING,
                value=persisted_row.pk,
            )
            if cls._row_fields_changed(
                row=persisted_row,
                desired_row=desired_row,
            ):
                changes.append(
                    RowChange(
                        action=RowChangeAction.UPDATE,
                        group=group,
                        row_id=persisted_row.pk,
                        desired_row=desired_row,
                        row_reference=existing_reference,
                        parent_reference=parent_reference,
                    )
                )

            cls._diff_child_groups(
                instance=instance,
                group=group,
                desired_row=desired_row,
                parent_reference=existing_reference,
                changes=changes,
            )

        for persisted_row in persisted_rows:
            if persisted_row.pk in desired_existing_ids:
                continue
            cls._append_delete_subtree(
                instance=instance,
                row=persisted_row,
                changes=changes,
            )

    @classmethod
    def _row_fields_changed(cls, *, row, desired_row):
        if not desired_row.fields:
            return False

        persisted_row = RepeatableRowReadService.reconstruct_row(row=row)
        persisted_values = {
            field["code"]: field["value"]
            for field in persisted_row["fields"]
        }
        fields_by_code = {
            field.code: field
            for field in row.group.fields.filter(is_active=True)
        }

        for field_code, submitted_value in desired_row.fields.items():
            field = fields_by_code.get(field_code)
            if field is None:
                continue

            persisted_value = persisted_values.get(field_code)
            if not cls._values_equal(
                field=field,
                submitted_value=submitted_value,
                persisted_value=persisted_value,
            ):
                return True

        return False

    @classmethod
    def _diff_child_groups(
        cls,
        *,
        instance,
        group,
        desired_row,
        parent_reference,
        changes,
    ):
        for child_group_code, child_rows in desired_row.child_groups.items():
            child_group = group.child_groups.get(
                code=child_group_code,
                is_active=True,
            )
            cls._diff_group(
                instance=instance,
                group=child_group,
                desired_rows=child_rows,
                parent_reference=parent_reference,
                changes=changes,
            )

    @classmethod
    def _append_delete_subtree(
        cls,
        *,
        instance,
        row,
        changes,
    ):
        child_groups = row.group.child_groups.filter(is_active=True)

        for child_group in child_groups:
            child_rows = (
                RepeatableRow.objects
                .filter(
                    instance=instance,
                    group=child_group,
                    parent_row=row,
                )
                .order_by("row_order", "id")
            )
            for child_row in child_rows:
                cls._append_delete_subtree(
                    instance=instance,
                    row=child_row,
                    changes=changes,
                )

        existing_reference = RowReference(
            kind=RowReferenceKind.EXISTING,
            value=row.pk,
        )
        parent_reference = None
        if row.parent_row_id is not None:
            parent_reference = RowReference(
                kind=RowReferenceKind.EXISTING,
                value=row.parent_row_id,
            )

        changes.append(
            RowChange(
                action=RowChangeAction.DELETE,
                group=row.group,
                row_id=row.pk,
                desired_row=None,
                row_reference=existing_reference,
                parent_reference=parent_reference,
            )
        )

    @staticmethod
    def _get_sibling_rows(*, instance, group, parent_reference):
        queryset = (
            RepeatableRow.objects
            .filter(
                instance=instance,
                group=group,
            )
            .order_by("row_order", "id")
        )

        if parent_reference is None:
            return queryset.filter(parent_row__isnull=True)

        if parent_reference.kind == RowReferenceKind.EXISTING:
            return queryset.filter(parent_row_id=parent_reference.value)

        # A newly-created parent cannot have persisted children.
        return queryset.none()
