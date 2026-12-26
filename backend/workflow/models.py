import re
from contextlib import contextmanager
from contextvars import ContextVar
import uuid
from django.conf import settings
from django.db import models, transaction
from django.db.models import Q
from django.core.exceptions import ValidationError


class Workflow(models.Model):
    name = models.CharField(
        max_length=150,
        unique=True,
    )

    code = models.CharField(
        max_length=50,
        unique=True,
    )

    description = models.TextField(
        blank=True,
    )

    is_active = models.BooleanField(
        default=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = f"WF_{uuid.uuid4().hex[:8].upper()}"

        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class WorkflowMembership(models.Model):

    class Role(models.TextChoices):
        VIEWER = "VIEWER", "مشاهده‌کننده"
        EXECUTOR = "EXECUTOR", "مجری"
        MANAGER = "MANAGER", "مدیر"


    workflow = models.ForeignKey(
        Workflow,
        on_delete=models.PROTECT,
        related_name="memberships",
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="workflow_memberships",
    )

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.EXECUTOR,
    )    

    is_active = models.BooleanField(
        default=True,
    )

    joined_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workflow", "user"],
                name="unique_workflow_membership",
            ),
        ]
        ordering = ["workflow", "user"]

    def __str__(self):
        return (
            f"{self.workflow.name} - "
            f"{self.user} - "
            f"{self.get_role_display()}"
        )
class WorkflowStep(models.Model):
    class AssignmentPolicy(models.TextChoices):
        FIXED = "FIXED", "مسئول ثابت"
        INSTANCE_STARTER = "INSTANCE_STARTER", "شروع‌کننده فرآیند"
        STEP_COMPLETER = "STEP_COMPLETER", "تکمیل‌کننده مرحله مرجع"
        PREVIOUS_COMPLETER_SELECTS = "PREVIOUS_COMPLETER_SELECTS", "انتخاب توسط تکمیل‌کننده مرحله قبل"
        AUTO_SINGLE = "AUTO_SINGLE", "تخصیص خودکار در صورت وجود یک نامزد"

    workflow = models.ForeignKey(
        Workflow,
        on_delete=models.PROTECT,
        related_name="steps",
    )

    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="assigned_workflow_steps",
    )

    assignment_policy = models.CharField(
        max_length=32,
        choices=AssignmentPolicy.choices,
        default=AssignmentPolicy.FIXED,
        verbose_name="سیاست تخصیص مسئول",
    )

    assignment_source_step = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="dependent_assignment_steps",
        verbose_name="مرحله مرجع تخصیص",
    )

    name = models.CharField(
        max_length=150,
    )

    code = models.CharField(
        max_length=50,
        editable=False,
    )

    description = models.TextField(
        blank=True,
    )

    order = models.PositiveIntegerField(
        default=0,
    )

    is_active = models.BooleanField(
        default=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = ["workflow", "order"]

        constraints = [
            models.UniqueConstraint(
                fields=["workflow", "code"],
                name="unique_workflow_step_code",
            ),
            models.UniqueConstraint(
                fields=["workflow", "order"],
                name="unique_workflow_step_order",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = f"STEP_{uuid.uuid4().hex[:8].upper()}"

        super().save(*args, **kwargs)


    def __str__(self):
        return f"{self.workflow.name} - {self.name}"


class WorkflowInstance(models.Model):

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "پیش‌نویس"
        ACTIVE = "ACTIVE", "فعال"
        COMPLETED = "COMPLETED", "تکمیل شده"
        CANCELLED = "CANCELLED", "لغو شده"
        SUSPENDED = "SUSPENDED", "معلق"


    workflow = models.ForeignKey(
        Workflow,
        on_delete=models.PROTECT,
        related_name="instances",
    )

    current_step = models.ForeignKey(
        WorkflowStep,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="current_instances",
    )


    started_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="started_workflow_instances",
        null=True,
        blank=True,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
    )    

    started_at = models.DateTimeField(
        auto_now_add=True,
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True,
    )    

    class Meta:
        ordering = ["-started_at"]
        permissions = [
            (
                "view_all_workflowinstance_timelines",
                "Can view all workflow instance timelines",
            ),
        ]

    def __str__(self):
        return (
            f"{self.workflow.name} - "
            f"#{self.pk}"
        )


class DeviceType(models.Model):
    name = models.CharField(
        max_length=100,
        unique=True,
    )

    code = models.CharField(
        max_length=50,
        unique=True,
    )

    description = models.TextField(
        blank=True,
    )

    is_active = models.BooleanField(
        default=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    
    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = f"TYPE_{uuid.uuid4().hex[:8].upper()}"
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name

class DeviceModel(models.Model):
    device_type = models.ForeignKey(
        DeviceType,
        on_delete=models.PROTECT,
        related_name="models",
    )

    brand = models.CharField(
        max_length=100,
    )

    name = models.CharField(
        max_length=150,
    )

    code = models.CharField(
        max_length=50,
    )

    description = models.TextField(
        blank=True,
    )

    is_active = models.BooleanField(
        default=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = ["brand", "name"]

        constraints = [
            models.UniqueConstraint(
                fields=["device_type", "code"],
                name="unique_device_model_code",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = f"MODEL_{uuid.uuid4().hex[:8].upper()}"

        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.brand} {self.name}"

class Device(models.Model):
    device_model = models.ForeignKey(
        DeviceModel,
        on_delete=models.PROTECT,
        related_name="devices",
    )

    description = models.TextField(
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.device_model}"

class DeviceIdentifier(models.Model):

    class IdentifierType(models.TextChoices):
        IMEI = "IMEI", "IMEI"
        SERIAL_NUMBER = "SERIAL_NUMBER", "شماره سریال"
        MAC_ADDRESS = "MAC_ADDRESS", "MAC Address"

    device = models.ForeignKey(
        Device,
        on_delete=models.PROTECT,
        related_name="identifiers",
    )

    identifier_type = models.CharField(
        max_length=30,
        choices=IdentifierType.choices,
    )

    value = models.CharField(
        max_length=150,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = ["identifier_type", "value"]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "identifier_type",
                    "value",
                ],
                name="unique_device_identifier",
            ),
        ]

    def __str__(self):
        return f"{self.get_identifier_type_display()}: {self.value}"

class InstanceDevice(models.Model):
    class DeviceOrigin(models.TextChoices):
        EXISTING = "EXISTING", "دستگاه موجود"
        NEW = "NEW", "دستگاه جدید"

    instance = models.ForeignKey(
        WorkflowInstance,
        on_delete=models.PROTECT,
        related_name="instance_devices",
    )

    device = models.ForeignKey(
        Device,
        on_delete=models.PROTECT,
        related_name="workflow_instances",
        null=True,
        blank=True,
    )

    device_origin = models.CharField(
        max_length=20,
        choices=DeviceOrigin.choices,
        null=True,
        blank=True,
    )

    draft_imei = models.CharField(
        max_length=150,
        blank=True,
    )

    draft_device_model = models.ForeignKey(
        DeviceModel,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="draft_instance_devices",
    )

    draft_device_type = models.ForeignKey(
        DeviceType,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="draft_instance_devices",
    )

    reported_problem = models.TextField(
        blank=True,
    )

    description = models.TextField(
        blank=True,
    )

    warranty_status = models.CharField(
        max_length=30,
        blank=True,
    )

    status = models.CharField(
        max_length=30,
        blank=True,
    )
    is_active = models.BooleanField(
        default=True,
    )
    received_at = models.DateTimeField(
        auto_now_add=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = ["-received_at"]

        constraints = [
            models.UniqueConstraint(
                fields=["instance", "device"],
                name="unique_instance_device",
            ),
        ]

class WorkflowStepExecution(models.Model):
    instance = models.ForeignKey(
        WorkflowInstance,
        on_delete=models.PROTECT,
        related_name="step_executions",
        null=True,
        blank=True,
    )

    workflow_step = models.ForeignKey(
        WorkflowStep,
        on_delete=models.PROTECT,
        related_name="executions",
    )

    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="workflow_step_executions",
    )

    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="assigned_step_executions",
        verbose_name="مسئول این نوبت اجرا",
    )

    entered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="entered_step_executions",
        verbose_name="ایجادکننده ورود به مرحله",
    )

    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="completed_step_executions",
        verbose_name="تکمیل‌کننده این نوبت اجرا",
    )

    assigned_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="زمان تخصیص مسئول",
    )

    performed_at = models.DateTimeField(
        auto_now_add=True,
    )

    notes = models.TextField(
        blank=True,
    )

    data = models.JSONField(
        default=dict,
        blank=True,
    )

    field_styles = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="سبک نمایشی فیلدهای عادی",
    )

    is_submitted = models.BooleanField(
        default=False,
    )

    submitted_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    sla_started_at = models.DateTimeField(
    null=True,
    blank=True,
    )

    sla_due_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    sla_warning_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    sla_warning_sent_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    sla_completed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    sla_breached_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["performed_at"]

    def __str__(self):
        return (
            f"{self.workflow_step.workflow.name} - "
            f"{self.workflow_step.name} - "
            f"{self.performed_by}"
        )

class WorkflowStepAssignmentHistory(models.Model):
    class Source(models.TextChoices):
        INITIAL = "INITIAL", "تخصیص اولیه"
        POLICY = "POLICY", "سیاست تخصیص"
        MANUAL = "MANUAL", "تغییر دستی"
        ACCEPTANCE = "ACCEPTANCE", "پذیرش مرحله"
        REJECTION = "REJECTION", "تخصیص هنگام رد انتقال"
        OVERRIDE = "OVERRIDE", "تغییر توسط مدیر"
        MIGRATION = "MIGRATION", "بازیابی داده‌های قدیمی"

    step_execution = models.ForeignKey(
        WorkflowStepExecution,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assignment_history",
        verbose_name="نوبت اجرا (در صورت وجود)",
    )

    instance = models.ForeignKey(
        WorkflowInstance,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="assignment_history",
        verbose_name="نمونه فرآیند",
    )

    workflow_step = models.ForeignKey(
        WorkflowStep,
        on_delete=models.PROTECT,
        related_name="assignment_history",
        verbose_name="مرحله",
    )

    previous_assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="previous_step_assignments",
        verbose_name="مسئول قبلی",
    )

    new_assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="new_step_assignments",
        verbose_name="مسئول جدید",
    )

    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="changed_step_assignments",
        verbose_name="ثبت‌کننده تغییر",
    )

    source = models.CharField(
        max_length=20,
        choices=Source.choices,
        verbose_name="منشأ تخصیص",
    )

    reason = models.TextField(
        blank=True,
        default="",
        verbose_name="علت تغییر",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="زمان ثبت",
    )

    class Meta:
        ordering = ["created_at", "pk"]
        verbose_name = "تاریخچه تخصیص مسئول مرحله"
        verbose_name_plural = "تاریخچه تخصیص مسئولان مراحل"

    def __str__(self):
        target = self.step_execution or self.workflow_step or "—"
        return (
            f"{target} - "
            f"{self.previous_assignee or '—'} → "
            f"{self.new_assignee or '—'}"
        )


class WorkflowInstanceEvent(models.Model):
    class EventType(models.TextChoices):
        STEP_ENTERED = "STEP_ENTERED", "ورود به مرحله"
        OVERRIDE = "OVERRIDE", "اصلاح مسیر توسط مدیر"

    instance = models.ForeignKey(
        WorkflowInstance,
        on_delete=models.PROTECT,
        related_name="audit_events",
        verbose_name="نمونه فرآیند",
    )

    workflow_step = models.ForeignKey(
        WorkflowStep,
        on_delete=models.PROTECT,
        related_name="instance_events",
        verbose_name="مرحله",
    )

    event_type = models.CharField(
        max_length=20,
        choices=EventType.choices,
        verbose_name="نوع رویداد",
    )

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="workflow_instance_events",
        verbose_name="عامل ثبت رویداد",
    )

    actor_label = models.CharField(
        max_length=255,
        blank=True,
        verbose_name="نام ثبت‌شده عامل در زمان رویداد",
    )

    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="workflow_instance_event_assignments",
        verbose_name="مسئول ثبت‌شده در زمان ورود",
    )

    assigned_to_label = models.CharField(
        max_length=255,
        blank=True,
        verbose_name="نام ثبت‌شده مسئول در زمان ورود",
    )

    # Deliberately not a ForeignKey: the source execution may later be deleted.
    execution_id = models.PositiveBigIntegerField(
        null=True,
        blank=True,
        verbose_name="شناسه تاریخی نوبت اجرا",
    )

    occurred_at = models.DateTimeField(
        db_index=True,
        verbose_name="زمان وقوع رویداد",
    )

    details = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="جزئیات و snapshot رویداد",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = ["occurred_at", "pk"]
        verbose_name = "رویداد فرآیند"
        verbose_name_plural = "رویدادهای فرآیند"
        constraints = [
            models.UniqueConstraint(
                fields=["instance", "execution_id"],
                condition=models.Q(execution_id__isnull=False),
                name="uniq_wf_event_instance_execution",
            ),
        ]

    def __str__(self):
        return (
            f"{self.instance} - {self.get_event_type_display()} - "
            f"{self.workflow_step}"
        )


class WorkflowTransition(models.Model):

    class NotificationRecipientPolicy(models.TextChoices):
        SOURCE_COMPLETER = "SOURCE_COMPLETER", "تکمیل‌کننده اجرای مبدأ"
        FIXED_USER = "FIXED_USER", "کاربر ثابت"
        RETURN_STEP_ASSIGNEE = "RETURN_STEP_ASSIGNEE", "مسئول مرحله مقصد/بازگشت"
        WORKFLOW_STARTER = "WORKFLOW_STARTER", "شروع‌کننده فرآیند"

    workflow = models.ForeignKey(
        Workflow,
        on_delete=models.PROTECT,
        related_name="transitions",
    )

    from_step = models.ForeignKey(
        WorkflowStep,
        on_delete=models.PROTECT,
        related_name="outgoing_transitions",
    )

    to_step = models.ForeignKey(
        WorkflowStep,
        on_delete=models.PROTECT,
        related_name="incoming_transitions",
        null=True,
        blank=True,
    )

    name = models.CharField(
        max_length=150,
    )

    code = models.CharField(
        max_length=50,
        blank=True,
        editable=False,
    )

    description = models.TextField(
        blank=True,
    )

    is_active = models.BooleanField(
        default=True,
    )

    requires_acceptance = models.BooleanField(
        default=False,
    )

    reject_to_step = models.ForeignKey(
        "WorkflowStep",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="acceptance_reject_target_transitions",
    )

    accept_notification_policy = models.CharField(
        max_length=32,
        choices=NotificationRecipientPolicy.choices,
        default=NotificationRecipientPolicy.SOURCE_COMPLETER,
        verbose_name="سیاست گیرنده اعلان پذیرش",
    )

    accept_notification_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="workflow_transition_accept_notification_targets",
        verbose_name="گیرنده ثابت اعلان پذیرش",
    )

    reject_notification_policy = models.CharField(
        max_length=32,
        choices=NotificationRecipientPolicy.choices,
        default=NotificationRecipientPolicy.SOURCE_COMPLETER,
        verbose_name="سیاست گیرنده اعلان رد",
    )

    reject_notification_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="workflow_transition_reject_notification_targets",
        verbose_name="گیرنده ثابت اعلان رد",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = ["workflow", "from_step", "to_step"]

        constraints = [
            models.UniqueConstraint(
                fields=["workflow", "code"],
                name="unique_workflow_transition_code",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        accept_notification_policy="FIXED_USER",
                        accept_notification_user__isnull=False,
                    )
                    | (
                        ~models.Q(accept_notification_policy="FIXED_USER")
                        & models.Q(accept_notification_user__isnull=True)
                    )
                ),
                name="wf_trans_accept_notif_user_ck",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        reject_notification_policy="FIXED_USER",
                        reject_notification_user__isnull=False,
                    )
                    | (
                        ~models.Q(reject_notification_policy="FIXED_USER")
                        & models.Q(reject_notification_user__isnull=True)
                    )
                ),
                name="wf_trans_reject_notif_user_ck",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = f"TRANS_{uuid.uuid4().hex[:8].upper()}"

        super().save(*args, **kwargs)

    def __str__(self):
        if self.to_step:
            return (
                f"{self.workflow.name}: "
                f"{self.from_step.name} → {self.to_step.name}"
            )
        return (
            f"{self.workflow.name}: "
            f"{self.from_step.name} → [FINISH]"
        )

class WorkflowTransitionExecution(models.Model):

    class Status(models.TextChoices):
        PENDING = "PENDING", "در انتظار تأیید"
        ACCEPTED = "ACCEPTED", "تأیید شده"
        REJECTED = "REJECTED", "رد شده"
        SUPERSEDED = "SUPERSEDED", "منسوخ‌شده بر اثر اصلاح مسیر"

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACCEPTED,
    )

    instance = models.ForeignKey(
        WorkflowInstance,
        on_delete=models.PROTECT,
        related_name="transition_executions",
    )

    transition = models.ForeignKey(
        WorkflowTransition,
        on_delete=models.PROTECT,
        related_name="executions",
    )

    proposed_assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="proposed_workflow_transition_executions",
        verbose_name="مسئول پیشنهادی مرحله مقصد",
    )

    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="workflow_transition_executions",
    )

    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="accepted_workflow_transition_executions",
    )

    rejected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="rejected_workflow_transition_executions",
    )

    performed_at = models.DateTimeField(
        auto_now_add=True,
    )

    resolved_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="زمان تعیین تکلیف",
    )

    notes = models.TextField(
        blank=True,
    )

    data = models.JSONField(
        default=dict,
        blank=True,
    )

    class Meta:
        ordering = ["performed_at"]

    def __str__(self):
        return (
            f"{self.instance} - "
            f"{self.transition.name} - "
            f"{self.performed_by}"
        )

class WorkflowTransitionNotificationIssue(models.Model):

    class Outcome(models.TextChoices):
        ACCEPT = "ACCEPT", "پذیرش"
        REJECT = "REJECT", "رد"

    transition_execution = models.ForeignKey(
        WorkflowTransitionExecution,
        on_delete=models.PROTECT,
        related_name="notification_issues",
        verbose_name="اجرای انتقال",
    )

    outcome = models.CharField(
        max_length=10,
        choices=Outcome.choices,
        verbose_name="نتیجه انتقال",
    )

    policy = models.CharField(
        max_length=32,
        choices=WorkflowTransition.NotificationRecipientPolicy.choices,
        verbose_name="سیاست گیرنده",
    )

    error_code = models.CharField(
        max_length=64,
        verbose_name="کد خطا",
    )

    details = models.TextField(
        verbose_name="شرح خطا",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="زمان ثبت",
    )

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "خطای تعیین گیرنده اعلان انتقال"
        verbose_name_plural = "خطاهای تعیین گیرنده اعلان انتقال"

    def __str__(self):
        return (
            f"{self.transition_execution} - "
            f"{self.get_outcome_display()} - "
            f"{self.error_code}"
        )


class WorkflowPermission(models.Model):
    class Action(models.TextChoices):
        VIEW = "VIEW", "مشاهده"
        EXECUTE = "EXECUTE", "اجرا"
        START = "START", "شروع فرآیند"
        TRANSITION = "TRANSITION", "تغییر مرحله"
        MANAGE = "MANAGE", "مدیریت"
        STEP_ACTION = "STEP_ACTION", "عملیات مرحله"
        SHARE_FILES = "SHARE_FILES", "اشتراک‌گذاری فایل"
        HISTORY = "HISTORY", "سوابق"

    class Effect(models.TextChoices):
        ALLOW = "ALLOW", "مجاز"
        DENY = "DENY", "ممنوع"

    workflow = models.ForeignKey(
        Workflow,
        on_delete=models.PROTECT,
        related_name="permissions",
    )

    step = models.ForeignKey(
        WorkflowStep,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="permissions",
    )

    transition = models.ForeignKey(
        WorkflowTransition,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="permissions",
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="workflow_permissions",
    )

    role = models.CharField(
        max_length=30,
        choices=WorkflowMembership.Role.choices,
        null=True,
        blank=True,
    )

    action = models.CharField(
        max_length=20,
        choices=Action.choices,
    )

    action_code = models.CharField(
        max_length=50,
        null=True,
        blank=True,
    )

    effect = models.CharField(
        max_length=10,
        choices=Effect.choices,
        default=Effect.ALLOW,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = ["workflow", "action"]

        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        action="STEP_ACTION",
                        action_code__isnull=False,
                    )
                    | models.Q(
                        ~models.Q(action="STEP_ACTION"),
                        action_code__isnull=True,
                    )
                ),
                name="workflow_permission_step_action_code",
            ),
        ]

    def __str__(self):
        subject = self.user or self.role or "GLOBAL"

        target = (
            self.step
            or self.transition
            or self.workflow
        )

        return (
            f"{self.workflow.name} - "
            f"{subject} - "
            f"{target} - "
            f"{self.action} - "
            f"{self.effect}"
        )

class Notification(models.Model):

    class NotificationType(models.TextChoices):
        WORKFLOW_STARTED = (
            "WORKFLOW_STARTED",
            "شروع فرآیند",
        )
        STEP_ENTERED = (
            "STEP_ENTERED",
            "ورود به مرحله",
        )
        TRANSITION_EXECUTED = (
            "TRANSITION_EXECUTED",
            "تغییر مرحله",
        )
        ACTION_REQUIRED = (
            "ACTION_REQUIRED",
            "نیاز به اقدام",
        )
        WORKFLOW_COMPLETED = (
            "WORKFLOW_COMPLETED",
            "تکمیل فرآیند",
        )
        WORKFLOW_CANCELLED = (
            "WORKFLOW_CANCELLED",
            "لغو فرآیند",
        )
        SLA_WARNING = (
            "SLA_WARNING",
            "هشدار SLA",
        )
        SLA_BREACHED = (
            "SLA_BREACHED",
            "نقض SLA",
        )
        FILE_SHARE_MESSAGE = (
            "FILE_SHARE_MESSAGE",
            "پیام اشتراک‌گذاری فایل",
        )

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="notifications",
    )

    notification_type = models.CharField(
        max_length=30,
        choices=NotificationType.choices,
    )

    title = models.CharField(
        max_length=200,
    )

    message = models.TextField()

    workflow_instance = models.ForeignKey(
        WorkflowInstance,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="notifications",
    )

    workflow_step = models.ForeignKey(
        WorkflowStep,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="notifications",
    )

    transition_execution = models.ForeignKey(
        WorkflowTransitionExecution,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="notifications",
    )

    file_share_message = models.ForeignKey(
        "workflow.FileShareMessage",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="notifications",
    )

    is_read = models.BooleanField(
        default=False,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    read_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return (
            f"{self.recipient} - "
            f"{self.title}"
        )


class WorkflowStepSMSRule(models.Model):
    """
    Per-step, per-notification-type SMS delivery configuration.
    Missing rules are treated as disabled by the SMS dispatcher.
    """

    step = models.ForeignKey(
        WorkflowStep,
        on_delete=models.CASCADE,
        related_name="sms_rules",
        verbose_name="مرحله",
    )
    notification_type = models.CharField(
        max_length=30,
        choices=Notification.NotificationType.choices,
        verbose_name="نوع اعلان",
    )
    sms_enabled = models.BooleanField(
        default=False,
        verbose_name="ارسال پیامک فعال باشد",
    )

    class Meta:
        verbose_name = "تنظیم پیامک مرحله"
        verbose_name_plural = "تنظیمات پیامک مرحله"
        ordering = ("notification_type",)
        constraints = [
            models.UniqueConstraint(
                fields=("step", "notification_type"),
                name="unique_step_sms_notification_rule",
            ),
        ]

    def __str__(self):
        return (
            f"{self.step} · "
            f"{self.get_notification_type_display()} · "
            f"{'فعال' if self.sms_enabled else 'غیرفعال'}"
        )



class SMSProviderConfiguration(models.Model):
    code = models.SlugField(max_length=50, unique=True)
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=False)
    last_connection_test_at = models.DateTimeField(
        null=True, blank=True, verbose_name="زمان آخرین آزمایش اتصال"
    )
    last_connection_test_success = models.BooleanField(
        null=True, blank=True, verbose_name="نتیجه آخرین آزمایش اتصال"
    )
    last_connection_test_message = models.TextField(
        blank=True, default="", verbose_name="شرح امن نتیجه آزمایش"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "اپراتور پیامکی"
        verbose_name_plural = "اپراتورهای پیامکی"
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(
                fields=("is_active",),
                condition=models.Q(is_active=True),
                name="sms_only_one_active_provider",
            ),
        ]

    def __str__(self):
        return self.name


_sms_revision_mutation_allowed = ContextVar(
    "sms_revision_mutation_allowed",
    default=False,
)


@contextmanager
def allow_sms_revision_mutation():
    token = _sms_revision_mutation_allowed.set(True)
    try:
        yield
    finally:
        _sms_revision_mutation_allowed.reset(token)


class SMSProviderConfigRevisionQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("تغییر گروهی نسخه‌های تنظیمات مجاز نیست.")

    def bulk_create(self, objs, *args, **kwargs):
        raise ValidationError("ساخت گروهی نسخه‌های تنظیمات مجاز نیست.")

    def bulk_update(self, objs, fields, *args, **kwargs):
        raise ValidationError("ویرایش گروهی نسخه‌های تنظیمات مجاز نیست.")

    def delete(self):
        raise ValidationError("حذف گروهی نسخه‌های تنظیمات مجاز نیست.")


class SMSProviderConfigRevisionManager(
    models.Manager.from_queryset(SMSProviderConfigRevisionQuerySet)
):
    pass


class SMSProviderConfigRevision(models.Model):
    objects = SMSProviderConfigRevisionManager()
    provider = models.ForeignKey(
        SMSProviderConfiguration,
        on_delete=models.PROTECT,
        related_name="revisions",
    )
    version = models.PositiveIntegerField()
    credentials_ciphertext = models.TextField()
    connection_options = models.JSONField(default=dict, blank=True)
    is_current = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_sms_provider_revisions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "نسخه تنظیمات اپراتور پیامکی"
        verbose_name_plural = "نسخه‌های تنظیمات اپراتور پیامکی"
        ordering = ("provider", "-version")
        constraints = [
            models.UniqueConstraint(
                fields=("provider", "version"),
                name="unique_sms_provider_revision",
            ),
            models.UniqueConstraint(
                fields=("provider",),
                condition=models.Q(is_current=True),
                name="sms_one_current_revision_per_provider",
            ),
        ]

    def save(self, *args, **kwargs):
        if not _sms_revision_mutation_allowed.get():
            raise ValidationError(
                "ساخت یا تغییر نسخه تنظیمات فقط از طریق Registry مجاز است."
            )
        if self.pk:
            if not _sms_revision_mutation_allowed.get():
                raise ValidationError(
                    "نسخه ثبت‌شده تنظیمات اپراتور قابل ویرایش نیست."
                )
            original = type(self).objects.filter(pk=self.pk).first()
            if original is None:
                raise ValidationError("نسخه تنظیمات موردنظر وجود ندارد.")
            immutable_fields = (
                "provider_id",
                "version",
                "credentials_ciphertext",
                "connection_options",
                "created_by_id",
                "created_at",
            )
            if any(
                getattr(self, field) != getattr(original, field)
                for field in immutable_fields
            ):
                raise ValidationError(
                    "اطلاعات اصلی نسخه تنظیمات قابل تغییر نیست."
                )
            if self.is_current == original.is_current:
                raise ValidationError(
                    "تغییر نسخه فقط برای تغییر وضعیت جاری مجاز است."
                )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("حذف نسخه‌های تنظیمات اپراتور مجاز نیست.")

    def __str__(self):
        return f"{self.provider.code} · v{self.version}"


class SMSTemplate(models.Model):
    step = models.ForeignKey(
        WorkflowStep,
        on_delete=models.CASCADE,
        related_name="sms_templates",
        null=True,
        blank=True,
        verbose_name="مرحله (خالی = همه مراحل)",
    )
    notification_type = models.CharField(
        max_length=30,
        choices=Notification.NotificationType.choices,
        verbose_name="نوع اعلان",
    )
    title_template = models.TextField(blank=True, verbose_name="عنوان پیامک")
    body_template = models.TextField(verbose_name="متن پیامک")
    legacy_format = models.BooleanField(default=False, editable=False)
    is_active = models.BooleanField(default=True, verbose_name="فعال")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_sms_templates",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_sms_templates",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "قالب پیامک"
        verbose_name_plural = "قالب‌های پیامک"
        ordering = ("notification_type", "step")
        constraints = [
            models.UniqueConstraint(
                fields=("step", "notification_type"),
                name="unique_step_sms_template",
            ),
            models.UniqueConstraint(
                fields=("notification_type",),
                condition=Q(step__isnull=True),
                name="uniq_global_sms_tpl_type",
            ),
        ]

    def clean(self):
        super().clean()
        from .sms_services import validate_sms_template_source, SMS_TEMPLATE_VARIABLES_BY_TYPE
        allowed_variables = SMS_TEMPLATE_VARIABLES_BY_TYPE.get(self.notification_type, ())
        for field_name in ("title_template", "body_template"):
            source = getattr(self, field_name)
            if source:
                try:
                    validate_sms_template_source(source, allowed_variables)
                except ValueError as exc:
                    raise ValidationError({field_name: str(exc)}) from exc

    def __str__(self):
        scope = str(self.step) if self.step_id else "همه مراحل"
        return f"{scope} · {self.get_notification_type_display()}"


class WorkflowSMSSettings(models.Model):
    """Singleton switch for the SMS channel; provider secrets stay in env."""

    is_enabled = models.BooleanField(
        default=False,
        verbose_name="ارسال پیامک فعال باشد",
    )
    file_share_sms_enabled = models.BooleanField(
        default=False,
        verbose_name="ارسال پیامک اشتراک‌گذاری فایل فعال باشد",
        help_text="این قانون مستقل از تنظیمات پیامک مراحل است و فقط به دریافت‌کنندگان انتخاب‌شده در File Sharing پیامک می‌فرستد.",
    )
    sms_verification_template = models.TextField(
        default="کد تأیید شماره موبایل شما در Dolphin-Flow: {{ code }}",
        verbose_name="متن پیامک تأیید شماره موبایل",
        help_text="متغیر الزامی و ثابت: {{ code }}",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "تنظیم سراسری پیامک"
        verbose_name_plural = "تنظیمات سراسری پیامک"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def __str__(self):
        return "تنظیمات سراسری پیامک"


class SMSDelivery(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "در صف"
        SENDING = "SENDING", "در حال ارسال"
        SENT = "SENT", "پذیرفته‌شده توسط درگاه"
        UNKNOWN = "UNKNOWN", "وضعیت نامشخص؛ نیازمند بررسی"
        FAILED = "FAILED", "ناموفق"
        SKIPPED = "SKIPPED", "ارسال نشد"

    notification = models.OneToOneField(
        Notification,
        on_delete=models.CASCADE,
        related_name="sms_delivery",
        verbose_name="اعلان",
    )
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    provider_uid = models.PositiveBigIntegerField(null=True, blank=True)
    provider_message_id = models.CharField(max_length=64, blank=True)
    last_queued_at = models.DateTimeField(null=True, blank=True, db_index=True)
    provider_revision = models.ForeignKey(
        SMSProviderConfigRevision,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="deliveries",
    )
    provider_code_snapshot = models.CharField(max_length=50, blank=True, default="")
    template = models.ForeignKey(
        SMSTemplate,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="deliveries",
    )
    rendered_message = models.TextField(blank=True, default="")
    message_source = models.CharField(
        max_length=20,
        choices=[
            ("TEMPLATE", "قالب اختصاصی"),
            ("NOTIFICATION", "عنوان و متن اعلان"),
            ("LENGTH_FALLBACK", "متن جایگزین محدودیت طول"),
        ],
        default="NOTIFICATION",
    )
    attempt_count = models.PositiveSmallIntegerField(default=0)
    last_error = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "ارسال پیامک"
        verbose_name_plural = "سوابق فنی ارسال پیامک"
        ordering = ("-created_at",)

    def __str__(self):
        return f"SMS · notification #{self.notification_id} · {self.get_status_display()}"

class FileShareMessage(models.Model):
    class InteractionType(models.TextChoices):
        VIEW = "VIEW", "اشتراک‌گذاری برای مشاهده"
        RESPONSE = "RESPONSE", "درخواست پاسخ یا دریافت اطلاعات"
        ACTION = "ACTION", "درخواست انجام اقدام"
        REVIEW = "REVIEW", "درخواست بررسی یا تأیید فایل"

    class Status(models.TextChoices):
        PENDING = "PENDING", "در انتظار"
        READ = "READ", "مشاهده شده"
        RESPONDED = "RESPONDED", "پاسخ داده شده"
        COMPLETED = "COMPLETED", "تکمیل شده"
        CANCELLED = "CANCELLED", "لغو شده"
        EXPIRED = "EXPIRED", "منقضی شده"

    asset = models.ForeignKey("workflow.SharedFileAsset", on_delete=models.PROTECT, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sent_file_share_messages")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="received_file_share_messages")
    workflow_instance = models.ForeignKey(WorkflowInstance, on_delete=models.PROTECT, related_name="file_share_messages")
    workflow_step = models.ForeignKey(WorkflowStep, on_delete=models.PROTECT, null=True, blank=True, related_name="file_share_messages")
    transition_execution = models.ForeignKey(WorkflowTransitionExecution, on_delete=models.PROTECT, null=True, blank=True, related_name="file_share_messages")
    interaction_type = models.CharField(max_length=20, choices=InteractionType.choices, default=InteractionType.VIEW)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    subject = models.CharField(max_length=200, blank=True, default="")
    body = models.TextField(blank=True, default="")
    form_snapshot = models.JSONField(default=dict, blank=True)
    sent_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-sent_at", "-pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=["PENDING", "READ", "RESPONDED", "COMPLETED", "CANCELLED", "EXPIRED"]), name="fshare_msg_status_valid"),
            models.CheckConstraint(condition=(models.Q(status="CANCELLED", cancelled_at__isnull=False) | (~models.Q(status="CANCELLED") & models.Q(cancelled_at__isnull=True))), name="fshare_msg_cancel_date"),
            models.CheckConstraint(condition=(models.Q(completed_at__isnull=True) | models.Q(status="COMPLETED")), name="fshare_msg_complete_date"),
            models.CheckConstraint(condition=(models.Q(responded_at__isnull=True) | models.Q(status__in=["RESPONDED", "COMPLETED"])), name="fshare_msg_response_date"),
            models.CheckConstraint(condition=(models.Q(read_at__isnull=True) | ~models.Q(status="PENDING")), name="fshare_msg_read_date"),
            models.CheckConstraint(condition=(models.Q(read_at__isnull=True) | models.Q(read_at__gte=models.F("sent_at"))), name="fshare_msg_read_after_sent"),
            models.CheckConstraint(condition=(models.Q(responded_at__isnull=True) | models.Q(responded_at__gte=models.F("sent_at"))), name="fshare_msg_response_after_sent"),
            models.CheckConstraint(condition=(models.Q(completed_at__isnull=True) | models.Q(completed_at__gte=models.F("sent_at"))), name="fshare_msg_complete_after_sent"),
            models.CheckConstraint(condition=(models.Q(cancelled_at__isnull=True) | models.Q(cancelled_at__gte=models.F("sent_at"))), name="fshare_msg_cancel_after_sent"),
        ]

    def save(self, *args, **kwargs):
        from .form_file_models import SharedFileAsset
        from .file_lifecycle_services import (
            ACTIVE_SHARE_STATUSES,
            FileLifecycleService,
        )

        previous_status = None

        with transaction.atomic():
            # Serialize all lifecycle transitions for this message. Read the
            # previous status only after acquiring the row lock; otherwise two
            # concurrent saves can both make decisions from the same stale
            # status and schedule cleanup incorrectly.
            if self.pk:
                locked_message = (
                    type(self).objects.select_for_update()
                    .only("status", "asset_id")
                    .get(pk=self.pk)
                )
                previous_status = locked_message.status

            if self.asset_id:
                locked_asset = SharedFileAsset.objects.select_for_update().get(pk=self.asset_id)
                if (
                    self.status in ACTIVE_SHARE_STATUSES
                    and (
                        locked_asset.cleanup_pending
                        or locked_asset.storage_deleted_at is not None
                    )
                ):
                    raise ValidationError({
                        "asset": "فایل در حال پاک‌سازی است و امکان فعال‌کردن پیام آن وجود ندارد."
                    })

            # A terminal message must never become active again: its storage
            # dependency may already have been released and the file deleted.
            terminal_statuses = {
                self.Status.CANCELLED,
                self.Status.EXPIRED,
            }
            if (
                previous_status in terminal_statuses
                and self.status in ACTIVE_SHARE_STATUSES
            ):
                raise ValidationError({
                    "status": "پیام لغو یا منقضی‌شده قابل فعال‌سازی مجدد نیست."
                })

            super().save(*args, **kwargs)

            if (
                previous_status in ACTIVE_SHARE_STATUSES
                and self.status not in ACTIVE_SHARE_STATUSES
            ):
                FileLifecycleService.schedule_asset_cleanup(self.asset_id)

    def __str__(self):
        return f"{self.sender} → {self.recipient} - {self.get_interaction_type_display()}"


class FileShareMessageEvent(models.Model):
    class EventType(models.TextChoices):
        CREATED = "CREATED", "ایجاد"
        SENT = "SENT", "ارسال"
        READ = "READ", "مشاهده"
        RESPONDED = "RESPONDED", "پاسخ"
        COMPLETED = "COMPLETED", "تکمیل"
        CANCELLED = "CANCELLED", "لغو"
        EXPIRED = "EXPIRED", "انقضا"
        DOWNLOADED = "DOWNLOADED", "دریافت فایل"

    message = models.ForeignKey(FileShareMessage, on_delete=models.PROTECT, related_name="events")
    event_type = models.CharField(max_length=20, choices=EventType.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="file_share_message_events")
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        indexes = [models.Index(fields=["message", "created_at"], name="fshare_event_msg_date_idx")]

    def __str__(self):
        return f"{self.message_id} - {self.get_event_type_display()}"


class FileShareDraft(models.Model):
    """Sender-owned pre-submit intent; converted rows remain as audit history."""
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "پیش‌نویس"
        CONVERTED = "CONVERTED", "تبدیل‌شده به پیام"

    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="file_share_drafts_sent")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="file_share_drafts_received")
    workflow_instance = models.ForeignKey(WorkflowInstance, on_delete=models.PROTECT, related_name="file_share_drafts")
    workflow_step = models.ForeignKey(WorkflowStep, on_delete=models.PROTECT, related_name="file_share_drafts")
    form_file = models.ForeignKey("workflow.FormFile", on_delete=models.CASCADE, null=True, blank=True, related_name="share_drafts")
    file_share_message = models.OneToOneField(FileShareMessage, on_delete=models.PROTECT, null=True, blank=True, related_name="source_draft")
    interaction_type = models.CharField(max_length=20, choices=FileShareMessage.InteractionType.choices, default=FileShareMessage.InteractionType.VIEW)
    subject = models.CharField(max_length=200, blank=True, default="")
    body = models.TextField(blank=True, default="")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    converted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(status="DRAFT", form_file__isnull=False, file_share_message__isnull=True, converted_at__isnull=True)
                    | models.Q(status="CONVERTED", form_file__isnull=True, file_share_message__isnull=False, converted_at__isnull=False)
                ),
                name="fshare_draft_state_consistent",
            ),
            models.CheckConstraint(
                condition=~models.Q(sender=models.F("recipient")),
                name="fshare_draft_sender_diff",
            ),
        ]

    def clean(self):
        super().clean()
        if self.sender_id and self.recipient_id and self.sender_id == self.recipient_id:
            raise ValidationError({"recipient": "فرستنده و گیرنده نمی‌توانند یک نفر باشند."})

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(
            pk=self.pk, status=self.Status.CONVERTED
        ).exists():
            raise ValidationError("پیش‌نویس تبدیل‌شده به پیام قابل ویرایش نیست.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(
            pk=self.pk, status=self.Status.CONVERTED
        ).exists():
            raise ValidationError("سابقه پیش‌نویس تبدیل‌شده قابل حذف نیست.")
        return super().delete(*args, **kwargs)

    def __str__(self):
        return f"{self.sender} → {self.recipient} - {self.get_status_display()}"


class FormDefinition(models.Model):
    workflow = models.OneToOneField(
        Workflow,
        on_delete=models.PROTECT,
        related_name="form_definition",
    )

    name = models.CharField(
        max_length=150,
    )

    is_active = models.BooleanField(
        default=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    def __str__(self):
        return self.name


class FormSection(models.Model):
    form = models.ForeignKey(
        FormDefinition,
        on_delete=models.PROTECT,
        related_name="sections",
    )

    name = models.CharField(
        max_length=150,
    )

    code = models.CharField(
        max_length=50,
    )

    description = models.TextField(
        blank=True,
    )

    order = models.PositiveIntegerField(
        default=0,
    )

    is_active = models.BooleanField(
        default=True,
    )

    class Meta:
        ordering = ["order"]

        constraints = [
            models.UniqueConstraint(
                fields=["form", "code"],
                name="unique_form_section_code",
            ),
            models.UniqueConstraint(
                fields=["form", "order"],
                name="unique_form_section_order",
            ),
        ]

    def __str__(self):
        return f"{self.form.name} - {self.name}"

class FormRepeatableGroup(models.Model):

    class GroupType(models.TextChoices):
        NORMAL = "NORMAL", "گروه معمولی"
        DEVICE = "DEVICE", "گروه دستگاه‌ها"

    class DisplayType(models.TextChoices):
        LIST = "LIST", "لیست"
        TABLE = "TABLE", "جدول"

    section = models.ForeignKey(
        FormSection,
        on_delete=models.PROTECT,
        related_name="repeatable_groups",
    )

    parent_group = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="child_groups",
    )

    name = models.CharField(
        max_length=150,
    )

    label = models.CharField(
        max_length=200,
        default="",
    )

    code = models.CharField(
        max_length=50,
    )

    group_type = models.CharField(
        max_length=20,
        choices=GroupType.choices,
        default=GroupType.NORMAL,
    )

    display_type = models.CharField(
        max_length=20,
        choices=DisplayType.choices,
        default=DisplayType.LIST,
    )

    description = models.TextField(
        blank=True,
    )

    order = models.PositiveIntegerField(
        default=0,
    )

    # Top-level display position of the group within its section.
    # Independent of ``order`` (group ordering) and used only for
    # the mixed field/group layout. NULL means "not explicitly
    # positioned yet"; the service sorts NULLs deterministically
    # to the end.
    layout_order = models.PositiveIntegerField(
        null=True,
        blank=True,
    )

    is_required = models.BooleanField(
        default=False,
    )

    is_active = models.BooleanField(
        default=True,
    )

    class Meta:
        ordering = ["order"]

        constraints = [
            models.UniqueConstraint(
                fields=["section", "code"],
                name="unique_repeatable_group_code",
            ),
            models.UniqueConstraint(
                fields=["section", "order"],
                name="unique_repeatable_group_order",
            ),
        ]

    def clean(self):
        super().clean()

        if not self.parent_group_id:
            return

        if self.parent_group_id == self.pk:
            raise ValidationError({"parent_group": "یک گروه نمی‌تواند والد خودش باشد."})

        parent = self.parent_group

        if parent.section_id != self.section_id:
            raise ValidationError({"parent_group": "گروه والد باید متعلق به همان Section باشد."})

        current = parent
        visited = set()

        while current is not None:
            if current.pk in visited:
                raise ValidationError({"parent_group": "زنجیره گروه‌های تکرارشونده دارای چرخه است."})
            visited.add(current.pk)
            if current.pk == self.pk:
                raise ValidationError({"parent_group": "انتخاب این گروه باعث ایجاد چرخه می‌شود."})
            current = current.parent_group

    def __str__(self):
        return (
            f"{self.section.name} - "
            f"{self.label or self.name}"
        )

class StaticChoiceSet(models.Model):

    name = models.CharField(
        max_length=150,
    )

    code = models.CharField(
        max_length=50,
        unique=True,
    )

    description = models.TextField(
        blank=True,
    )

    is_active = models.BooleanField(
        default=True,
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class StaticChoiceItem(models.Model):

    choice_set = models.ForeignKey(
        StaticChoiceSet,
        on_delete=models.PROTECT,
        related_name="items",
    )

    value = models.CharField(
        max_length=100,
    )

    label = models.CharField(
        max_length=200,
    )

    order = models.PositiveIntegerField(
        default=0,
    )

    is_active = models.BooleanField(
        default=True,
    )

    class Meta:
        ordering = ["order", "id"]

        constraints = [
            models.UniqueConstraint(
                fields=["choice_set", "value"],
                name="unique_static_choice_value",
            ),
        ]

    def __str__(self):
        return f"{self.choice_set.name} - {self.label}"


class LookupList(models.Model):

    name = models.CharField(
        max_length=150,
    )

    code = models.CharField(
        max_length=50,
        unique=True,
    )

    description = models.TextField(
        blank=True,
    )

    is_active = models.BooleanField(
        default=True,
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class LookupItem(models.Model):

    lookup_list = models.ForeignKey(
        LookupList,
        on_delete=models.PROTECT,
        related_name="items",
    )

    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children",
    )

    value = models.CharField(
        max_length=100,
    )

    label = models.CharField(
        max_length=200,
    )

    order = models.PositiveIntegerField(
        default=0,
    )

    is_active = models.BooleanField(
        default=True,
    )

    class Meta:
        ordering = ["order", "id"]

        constraints = [
            models.UniqueConstraint(
                fields=["lookup_list", "value"],
                name="unique_lookup_item_value",
            ),
        ]

    def __str__(self):
        return self.label

class FormField(models.Model):

    class FieldType(models.TextChoices):
        TEXT = "TEXT", "متن"
        TEXTAREA = "TEXTAREA", "متن چندخطی"
        NUMBER = "NUMBER", "عدد"
        DATE = "DATE", "تاریخ"
        DATETIME = "DATETIME", "تاریخ و زمان"
        BOOLEAN = "BOOLEAN", "بله/خیر"
        SELECT = "SELECT", "انتخابی"
        FORMULA = "FORMULA", "فرمول"
        FILE = "FILE", "بارگذاری فایل"

    class Calendar(models.TextChoices):
        GREGORIAN = "GREGORIAN", "میلادی"
        JALALI = "JALALI", "شمسی"

    class SystemKey(models.TextChoices):
        NONE = "NONE", "بدون اتصال سیستمی"

        DEVICE_TYPE = "DEVICE_TYPE", "نوع دستگاه"
        DEVICE_MODEL = "DEVICE_MODEL", "مدل دستگاه"
        IMEI = "IMEI", "IMEI"
        REPORTED_PROBLEM = "REPORTED_PROBLEM", "شرح مشکل"
        DESCRIPTION = "DESCRIPTION", "توضیحات تکمیلی"
        WARRANTY_STATUS = "WARRANTY_STATUS", "وضعیت گارانتی"
        STATUS = "STATUS", "وضعیت دستگاه"

    class ChoiceSource(models.TextChoices):
        NONE = "NONE", "بدون منبع"
        STATIC = "STATIC", "گزینه‌های ثابت"
        LOOKUP = "LOOKUP", "لیست داده‌ای"
        MODEL = "MODEL", "مدل سیستم"

    section = models.ForeignKey(
        FormSection,
        on_delete=models.PROTECT,
        related_name="fields",
    )

    repeatable_group = models.ForeignKey(
        FormRepeatableGroup,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="fields",
    )

    name = models.CharField(
        max_length=150,
    )

    code = models.CharField(
        max_length=50,
    )

    field_type = models.CharField(
        max_length=20,
        choices=FieldType.choices,
        default=FieldType.TEXT,
    )

    calendar = models.CharField(
        max_length=10,
        choices=Calendar.choices,
        default=Calendar.GREGORIAN,
    )

    choice_source = models.CharField(
        max_length=20,
        choices=ChoiceSource.choices,
        default=ChoiceSource.NONE,
    )

    choice_model = models.ForeignKey(
        "contenttypes.ContentType",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="form_fields",
    )

    choice_static_set = models.ForeignKey(
        "StaticChoiceSet",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="form_fields",
    )

    choice_lookup_list = models.ForeignKey(
        "LookupList",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="form_fields",
    )

    choice_label_field = models.CharField(
        max_length=100,
        blank=True,
    )

    choice_value_field = models.CharField(
        max_length=100,
        blank=True,
    )

    choice_parent_field = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="dependent_choice_fields",
    )

    choice_filter_field = models.CharField(
        max_length=100,
        blank=True,
    )

    label = models.CharField(
        max_length=200,
    )

    help_text = models.TextField(
        blank=True,
    )

    default_value = models.TextField(
        blank=True,
        default="",
        verbose_name="متن پیش‌فرض",
    )

    is_required = models.BooleanField(
        default=False,
    )

    allow_file_sharing = models.BooleanField(
        default=False,
        verbose_name="اجازه اشتراک‌گذاری فایل",
        help_text="فقط برای فیلدهای بارگذاری فایل قابل استفاده است.",
    )

    show_in_process_summary = models.BooleanField(
        default=False,
    )

    # Number fields store up to six decimal places, while each form field
    # controls how many decimal places are presented/accepted in the UI.
    # Two places is the default so ordinary numeric fields do not render
    # artificial trailing zeros.
    decimal_places = models.PositiveSmallIntegerField(
        default=2,
    )

    order = models.PositiveIntegerField(
        default=0,
    )

    # Top-level display position of the field within its section.
    # Independent of ``order`` (field ordering / repeatable-group
    # ordering) and used only for the mixed field/group layout.
    # NULL means "not explicitly positioned yet"; the service sorts
    # NULLs deterministically to the end.
    layout_order = models.PositiveIntegerField(
        null=True,
        blank=True,
    )

    is_active = models.BooleanField(
        default=True,
    )

    choices = models.JSONField(
        default=list,
        blank=True,
    )

    system_key = models.CharField(
        max_length=30,
        choices=SystemKey.choices,
        default=SystemKey.NONE,
    )

    @property
    def number_step(self):
        if self.field_type != self.FieldType.NUMBER:
            return None
        return 1 / (10 ** self.decimal_places)

    def clean(self):
        super().clean()

        # File sharing is meaningful only for uploaded-file fields.
        if self.field_type != self.FieldType.FILE:
            self.allow_file_sharing = False

        # --------------------------------------------------
        # General Validation
        # --------------------------------------------------

        if self.repeatable_group:
            if self.repeatable_group.section_id != self.section_id:
                raise ValidationError(
                    "گروه تکرارشونده باید متعلق به همان Section فیلد باشد."
                )

        # --------------------------------------------------
        # Number Precision Validation
        # --------------------------------------------------

        if self.field_type == self.FieldType.NUMBER:
            if not 0 <= self.decimal_places <= 6:
                raise ValidationError({
                    "decimal_places": (
                        "تعداد ارقام اعشار باید بین ۰ تا ۶ باشد."
                    )
                })
        elif self.decimal_places != 2:
            self.decimal_places = 2

        # --------------------------------------------------
        # Choice Source Validation
        # --------------------------------------------------

        # NONE
        if self.choice_source == self.ChoiceSource.NONE:

            if self.choice_model_id:
                raise ValidationError(
                    {
                        "choice_model": (
                            "وقتی منبع گزینه‌ها «بدون منبع» است، "
                            "مدل سیستم نباید مشخص شود."
                        )
                    }
                )

            if self.choice_static_set_id:
                raise ValidationError(
                    {
                        "choice_static_set": (
                            "وقتی منبع گزینه‌ها «بدون منبع» است، "
                            "مجموعه گزینه‌های ثابت نباید مشخص شود."
                        )
                    }
                )

            if self.choice_lookup_list_id:
                raise ValidationError(
                    {
                        "choice_lookup_list": (
                            "وقتی منبع گزینه‌ها «بدون منبع» است، "
                            "لیست داده‌ای نباید مشخص شود."
                        )
                    }
                )

            if self.choice_label_field:
                raise ValidationError(
                    {
                        "choice_label_field": (
                            "فیلد نمایش فقط برای منبع «مدل سیستم» "
                            "قابل استفاده است."
                        )
                    }
                )

            if self.choice_value_field:
                raise ValidationError(
                    {
                        "choice_value_field": (
                            "فیلد مقدار فقط برای منبع «مدل سیستم» "
                            "قابل استفاده است."
                        )
                    }
                )

        # --------------------------------------------------
        # STATIC
        # --------------------------------------------------

        elif self.choice_source == self.ChoiceSource.STATIC:

            if not self.choice_static_set_id:
                raise ValidationError(
                    {
                        "choice_static_set": (
                            "برای منبع «گزینه‌های ثابت» "
                            "باید یک مجموعه گزینه انتخاب شود."
                        )
                    }
                )

            if self.choice_model_id:
                raise ValidationError(
                    {
                        "choice_model": (
                            "مدل سیستم فقط برای منبع "
                            "«مدل سیستم» قابل استفاده است."
                        )
                    }
                )

            if self.choice_lookup_list_id:
                raise ValidationError(
                    {
                        "choice_lookup_list": (
                            "لیست داده‌ای فقط برای منبع "
                            "«لیست داده‌ای» قابل استفاده است."
                        )
                    }
                )

            if self.choice_label_field:
                raise ValidationError(
                    {
                        "choice_label_field": (
                            "فیلد نمایش فقط برای منبع "
                            "«مدل سیستم» قابل استفاده است."
                        )
                    }
                )

            if self.choice_value_field:
                raise ValidationError(
                    {
                        "choice_value_field": (
                            "فیلد مقدار فقط برای منبع "
                            "«مدل سیستم» قابل استفاده است."
                        )
                    }
                )

            if self.choice_parent_field_id:
                raise ValidationError(
                    {
                        "choice_parent_field": (
                            "وابستگی والد/فرزند فعلاً برای "
                            "گزینه‌های ثابت پشتیبانی نمی‌شود."
                        )
                    }
                )

        # --------------------------------------------------
        # LOOKUP
        # --------------------------------------------------

        elif self.choice_source == self.ChoiceSource.LOOKUP:

            if not self.choice_lookup_list_id:
                raise ValidationError(
                    {
                        "choice_lookup_list": (
                            "برای منبع «لیست داده‌ای» "
                            "باید یک لیست داده‌ای انتخاب شود."
                        )
                    }
                )

            if self.choice_model_id:
                raise ValidationError(
                    {
                        "choice_model": (
                            "مدل سیستم فقط برای منبع "
                            "«مدل سیستم» قابل استفاده است."
                        )
                    }
                )

            if self.choice_static_set_id:
                raise ValidationError(
                    {
                        "choice_static_set": (
                            "مجموعه گزینه‌های ثابت فقط برای منبع "
                            "«گزینه‌های ثابت» قابل استفاده است."
                        )
                    }
                )

            if self.choice_label_field:
                raise ValidationError(
                    {
                        "choice_label_field": (
                            "فیلد نمایش فقط برای منبع "
                            "«مدل سیستم» قابل استفاده است."
                        )
                    }
                )

            if self.choice_value_field:
                raise ValidationError(
                    {
                        "choice_value_field": (
                            "فیلد مقدار فقط برای منبع "
                            "«مدل سیستم» قابل استفاده است."
                        )
                    }
                )

        # --------------------------------------------------
        # MODEL
        # --------------------------------------------------

        elif self.choice_source == self.ChoiceSource.MODEL:

            if not self.choice_model_id:
                raise ValidationError(
                    {
                        "choice_model": (
                            "برای منبع «مدل سیستم» "
                            "باید یک مدل انتخاب شود."
                        )
                    }
                )

            if not self.choice_label_field:
                raise ValidationError(
                    {
                        "choice_label_field": (
                            "فیلد نمایش برای منبع «مدل سیستم» "
                            "الزامی است."
                        )
                    }
                )

            if not self.choice_value_field:
                raise ValidationError(
                    {
                        "choice_value_field": (
                            "فیلد مقدار برای منبع «مدل سیستم» "
                            "الزامی است."
                        )
                    }
                )

            if self.choice_static_set_id:
                raise ValidationError(
                    {
                        "choice_static_set": (
                            "مجموعه گزینه‌های ثابت فقط برای منبع "
                            "«گزینه‌های ثابت» قابل استفاده است."
                        )
                    }
                )

            if self.choice_lookup_list_id:
                raise ValidationError(
                    {
                        "choice_lookup_list": (
                            "لیست داده‌ای فقط برای منبع "
                            "«لیست داده‌ای» قابل استفاده است."
                        )
                    }
                )

            model_class = self.choice_model.model_class()

            if not model_class:
                raise ValidationError(
                    {
                        "choice_model": (
                            "مدل انتخاب‌شده معتبر نیست."
                        )
                    }
                )

            available_fields = {
                field.name
                for field in model_class._meta.get_fields()
                if getattr(field, "concrete", False)
                and not getattr(field, "auto_created", False)
            }

            available_value_fields = available_fields | {"id"}

            if self.choice_label_field not in available_fields:
                raise ValidationError(
                    {
                        "choice_label_field": (
                            "فیلد نمایش انتخاب‌شده "
                            "در مدل وجود ندارد."
                        )
                    }
                )

            if self.choice_value_field not in available_value_fields:
                raise ValidationError(
                    {
                        "choice_value_field": (
                            "فیلد مقدار انتخاب‌شده "
                            "در مدل وجود ندارد."
                        )
                    }
                )

        # --------------------------------------------------
        # Parent / Dependency Validation
        # --------------------------------------------------

        if self.choice_parent_field_id:

            # یک فیلد نمی‌تواند والد خودش باشد.
            if self.choice_parent_field_id == self.pk:
                raise ValidationError(
                    {
                        "choice_parent_field": (
                            "یک فیلد نمی‌تواند والد خودش باشد."
                        )
                    }
                )

            parent = self.choice_parent_field

            # Parent باید متعلق به همان Form باشد.
            if parent.section.form_id != self.section.form_id:
                raise ValidationError(
                    {
                        "choice_parent_field": (
                            "فیلد والد باید متعلق به همان Form باشد."
                        )
                    }
                )

            # Parent باید SELECT باشد.
            if parent.field_type != self.FieldType.SELECT:
                raise ValidationError(
                    {
                        "choice_parent_field": (
                            "فیلد والد باید از نوع «انتخابی» باشد."
                        )
                    }
                )

            # --------------------------------------------------
            # MODEL → MODEL
            # --------------------------------------------------

            if self.choice_source == self.ChoiceSource.MODEL:

                if parent.choice_source != self.ChoiceSource.MODEL:
                    raise ValidationError(
                        {
                            "choice_parent_field": (
                                "فیلد والد برای وابستگی مدل باید "
                                "نیز از منبع «مدل سیستم» باشد."
                            )
                        }
                    )

                if not self.choice_filter_field:
                    raise ValidationError(
                        {
                            "choice_filter_field": (
                                "برای یک فیلد وابسته، "
                                "فیلد ارتباط با والد باید مشخص شود."
                            )
                        }
                    )

                if not self.choice_model_id:
                    raise ValidationError(
                        {
                            "choice_model": (
                                "برای بررسی وابستگی، "
                                "مدل گزینه‌ها باید مشخص باشد."
                            )
                        }
                    )

                model_class = self.choice_model.model_class()

                if not model_class:
                    raise ValidationError(
                        {
                            "choice_model": (
                                "مدل گزینه‌های انتخابی معتبر نیست."
                            )
                        }
                    )

                available_fields = {
                    field.name
                    for field in model_class._meta.get_fields()
                    if getattr(field, "concrete", False)
                    and not getattr(field, "auto_created", False)
                }

                if self.choice_filter_field not in available_fields:
                    raise ValidationError(
                        {
                            "choice_filter_field": (
                                "فیلد ارتباط با والد "
                                "در مدل گزینه‌ها وجود ندارد."
                            )
                        }
                    )

            # --------------------------------------------------
            # LOOKUP → LOOKUP
            # --------------------------------------------------

            elif self.choice_source == self.ChoiceSource.LOOKUP:

                if parent.choice_source != self.ChoiceSource.LOOKUP:
                    raise ValidationError(
                        {
                            "choice_parent_field": (
                                "فیلد والد برای وابستگی لیست داده‌ای "
                                "باید نیز از منبع «لیست داده‌ای» باشد."
                            )
                        }
                    )

                if (
                    parent.choice_lookup_list_id
                    != self.choice_lookup_list_id
                ):
                    raise ValidationError(
                        {
                            "choice_parent_field": (
                                "فیلد والد و فیلد فرزند باید "
                                "از یک لیست داده‌ای استفاده کنند."
                            )
                        }
                    )

            # STATIC و NONE نباید Parent داشته باشند.
            else:

                raise ValidationError(
                    {
                        "choice_parent_field": (
                            "وابستگی والد/فرزند فقط برای "
                            "منابع «مدل سیستم» و «لیست داده‌ای» "
                            "قابل استفاده است."
                        )
                    }
                )

            # --------------------------------------------------
            # Cycle Detection
            # --------------------------------------------------

            current = parent
            visited = set()

            while current:

                if current.pk in visited:
                    raise ValidationError(
                        {
                            "choice_parent_field": (
                                "زنجیره فیلدهای وابسته دارای چرخه است."
                            )
                        }
                    )

                visited.add(current.pk)

                if current.pk == self.pk:
                    raise ValidationError(
                        {
                            "choice_parent_field": (
                                "انتخاب این فیلد باعث ایجاد "
                                "چرخه در وابستگی می‌شود."
                            )
                        }
                    )

                current = current.choice_parent_field

    class Meta:
        ordering = ["order"]

        constraints = [
            models.UniqueConstraint(
                fields=["section", "code"],
                name="unique_form_field_code",
            ),
            models.UniqueConstraint(
                fields=["section", "order"],
                condition=models.Q(
                    repeatable_group__isnull=True,
                ),
                name="unique_form_field_order",
            ),
            models.UniqueConstraint(
                fields=["repeatable_group", "order"],
                condition=models.Q(
                    repeatable_group__isnull=False,
                ),
                name="unique_repeatable_field_order",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(field_type="FILE")
                    | models.Q(allow_file_sharing=False)
                ),
                name="formfield_share_only_file",
            ),
        ]

    def __str__(self):
        return f"{self.section.name} - {self.label}"


class RepeatableRow(models.Model):

    instance = models.ForeignKey(
        WorkflowInstance,
        on_delete=models.PROTECT,
        related_name="repeatable_rows",
    )

    group = models.ForeignKey(
        FormRepeatableGroup,
        on_delete=models.PROTECT,
        related_name="rows",
    )

    parent_row = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="child_rows",
    )

    row_order = models.PositiveIntegerField(default=0)

    instance_device = models.OneToOneField(
        InstanceDevice,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="repeatable_row",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        super().clean()

        if self.group_id and self.instance_id:
            if self.group.section.form.workflow_id != self.instance.workflow_id:
                raise ValidationError(
                    "گروه تکرارشونده و WorkflowInstance باید متعلق به یک Workflow باشند."
                )

        if self.parent_row_id:
            if self.parent_row_id == self.pk:
                raise ValidationError({"parent_row": "یک Row نمی‌تواند والد خودش باشد."})

            parent = self.parent_row
            if parent.instance_id != self.instance_id:
                raise ValidationError({"parent_row": "Row والد باید متعلق به همان WorkflowInstance باشد."})

            if not self.group.parent_group_id:
                raise ValidationError({"parent_row": "این گروه parent_group ندارد و نمی‌تواند زیر یک Row دیگر قرار بگیرد."})

            if parent.group_id != self.group.parent_group_id:
                raise ValidationError({"parent_row": "Row والد باید متعلق به parent_group همین گروه باشد."})

            current = parent
            visited = set()
            while current is not None:
                if current.pk in visited:
                    raise ValidationError({"parent_row": "زنجیره Rowهای والد دارای چرخه است."})
                visited.add(current.pk)
                if current.pk == self.pk:
                    raise ValidationError({"parent_row": "انتخاب این Row باعث ایجاد چرخه می‌شود."})
                current = current.parent_row

        if self.instance_device_id:
            if self.group.group_type != FormRepeatableGroup.GroupType.DEVICE:
                raise ValidationError({"instance_device": "InstanceDevice فقط می‌تواند به Row گروه DEVICE متصل شود."})
            if self.instance_device.instance_id != self.instance_id:
                raise ValidationError({"instance_device": "InstanceDevice باید متعلق به همان WorkflowInstance باشد."})

    class Meta:
        ordering = ["group", "row_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["instance", "group", "row_order"],
                condition=models.Q(parent_row__isnull=True),
                name="unique_repeatable_root_row_order",
            ),
            models.UniqueConstraint(
                fields=["instance", "group", "parent_row", "row_order"],
                condition=models.Q(parent_row__isnull=False),
                name="unique_repeatable_child_row_order",
            ),
        ]

    def __str__(self):
        return f"{self.group.name} - Row #{self.pk or 'new'}"


class RepeatableRowValue(models.Model):

    row = models.ForeignKey(
        RepeatableRow,
        on_delete=models.PROTECT,
        related_name="values",
    )

    field = models.ForeignKey(
        FormField,
        on_delete=models.PROTECT,
        related_name="repeatable_row_values",
    )

    text_value = models.TextField(null=True, blank=True)
    decimal_value = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    date_value = models.DateField(null=True, blank=True)
    datetime_value = models.DateTimeField(null=True, blank=True)
    boolean_value = models.BooleanField(null=True, blank=True)

    static_choice_item = models.ForeignKey(
        StaticChoiceItem,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="repeatable_row_values",
    )

    lookup_item = models.ForeignKey(
        LookupItem,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="repeatable_row_values",
    )

    reference_id = models.CharField(max_length=150, null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        super().clean()

        if not self.row_id or not self.field_id:
            return

        if self.field.repeatable_group_id != self.row.group_id:
            raise ValidationError({"field": "فیلد باید متعلق به همان RepeatableGroup ردیف باشد."})

        if self.field.system_key != FormField.SystemKey.NONE:
            raise ValidationError({"field": "فیلدهای سیستمی نباید به‌صورت RepeatableRowValue ذخیره شوند."})

        value_fields = {
            "text_value": self.text_value,
            "decimal_value": self.decimal_value,
            "date_value": self.date_value,
            "datetime_value": self.datetime_value,
            "boolean_value": self.boolean_value,
            "static_choice_item": self.static_choice_item_id,
            "lookup_item": self.lookup_item_id,
            "reference_id": self.reference_id,
        }

        if self.field.field_type in (FormField.FieldType.TEXT, FormField.FieldType.TEXTAREA):
            expected = ["text_value"]
        elif self.field.field_type == FormField.FieldType.NUMBER:
            expected = ["decimal_value"]
        elif self.field.field_type == FormField.FieldType.DATE:
            expected = ["date_value"]
        elif self.field.field_type == FormField.FieldType.DATETIME:
            expected = ["datetime_value"]
        elif self.field.field_type == FormField.FieldType.BOOLEAN:
            expected = ["boolean_value"]
        elif self.field.field_type == FormField.FieldType.SELECT:
            if self.field.choice_source == FormField.ChoiceSource.STATIC:
                expected = ["static_choice_item"]
                if self.static_choice_item_id and self.static_choice_item.choice_set_id != self.field.choice_static_set_id:
                    raise ValidationError({"static_choice_item": "گزینه انتخاب‌شده متعلق به مجموعه گزینه این فیلد نیست."})
            elif self.field.choice_source == FormField.ChoiceSource.LOOKUP:
                expected = ["lookup_item"]
                if self.lookup_item_id and self.lookup_item.lookup_list_id != self.field.choice_lookup_list_id:
                    raise ValidationError({"lookup_item": "گزینه انتخاب‌شده متعلق به لیست داده‌ای این فیلد نیست."})
            elif self.field.choice_source == FormField.ChoiceSource.MODEL:
                expected = ["reference_id"]

                if not self.field.choice_model_id:
                    raise ValidationError({"field": "برای SELECT با منبع MODEL باید مدل انتخاب شود."})
                if not self.field.choice_value_field:
                    raise ValidationError({"field": "برای SELECT با منبع MODEL باید فیلد مقدار مشخص شود."})

                model_class = self.field.choice_model.model_class()
                if model_class is None:
                    raise ValidationError({"field": "مدل انتخاب‌شده برای SELECT معتبر نیست."})

                try:
                    model_field = model_class._meta.get_field(
                        self.field.choice_value_field
                    )
                except Exception:
                    raise ValidationError({
                        "reference_id": "فیلد مقدار انتخاب‌شده برای مدل معتبر نیست."
                    })

                if not getattr(model_field, "concrete", False):
                    raise ValidationError({
                        "reference_id": "فیلد مقدار انتخاب‌شده باید یک فیلد concrete باشد."
                    })

                if not model_class.objects.filter(
                    **{self.field.choice_value_field: self.reference_id}
                ).exists():
                    raise ValidationError({
                        "reference_id": "مقدار انتخاب‌شده در مدل مقصد وجود ندارد."
                    })
            else:
                raise ValidationError({"field": "فیلد SELECT باید منبع گزینه معتبر داشته باشد."})
        else:
            raise ValidationError({"field": "این نوع FormField هنوز برای RepeatableRowValue پشتیبانی نمی‌شود."})

        for name, value in value_fields.items():
            if name in expected:
                if value is None:
                    raise ValidationError({name: "مقدار این فیلد باید مشخص شود."})
            elif value is not None:
                raise ValidationError({name: "برای این نوع FormField نباید مقدار ذخیره شود."})

    class Meta:
        ordering = ["field__order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["row", "field"],
                name="unique_repeatable_row_field_value",
            ),
        ]

    def __str__(self):
        return f"{self.row} - {self.field.label}"


class FieldAccess(models.Model):
    field = models.ForeignKey(
        FormField,
        on_delete=models.PROTECT,
        related_name="access_rules",
    )

    step = models.ForeignKey(
        WorkflowStep,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="field_access_rules",
    )

    role = models.CharField(
        max_length=20,
        choices=WorkflowMembership.Role.choices,
        null=True,
        blank=True,
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="field_access_rules",
    )

    can_view = models.BooleanField(
        default=True,
    )

    can_edit = models.BooleanField(
        default=False,
    )

    def clean(self):
        super().clean()

        if self.can_edit and not self.can_view:
            raise ValidationError(
                "برای ویرایش فیلد، دسترسی مشاهده نیز باید فعال باشد."
            )

        if not self.field_id or not self.step_id:
            return

        field_workflow_id = (
            self.field.section.form.workflow_id
        )

        if self.step.workflow_id != field_workflow_id:
            raise ValidationError(
                "مرحله انتخاب‌ شده باید متعلق به فرآیند همین فرم باشد."
            )

    class Meta:
        ordering = ["field"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(can_edit=False) | models.Q(can_view=True),
                name="field_access_edit_requires_view",
            ),
        ]

    def __str__(self):
        subject = self.user or self.role or "GLOBAL"
        return f"{self.field} - {subject}"


class RepeatableGroupAccess(models.Model):
    group = models.ForeignKey(
        FormRepeatableGroup,
        on_delete=models.PROTECT,
        related_name="access_rules",
    )

    step = models.ForeignKey(
        WorkflowStep,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="repeatable_group_access_rules",
    )

    role = models.CharField(
        max_length=20,
        choices=WorkflowMembership.Role.choices,
        null=True,
        blank=True,
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="repeatable_group_access_rules",
    )

    can_view = models.BooleanField(
        default=True,
    )

    can_edit = models.BooleanField(
        default=False,
    )

    can_add = models.BooleanField(
        default=False,
    )

    can_delete = models.BooleanField(
        default=False,
    )

    def clean(self):
        super().clean()

        if self.can_edit and not self.can_view:
            raise ValidationError(
                "برای ویرایش گروه، دسترسی مشاهده نیز باید فعال باشد."
            )

        if not self.group_id or not self.step_id:
            return

        group_workflow_id = (
            self.group.section.form.workflow_id
        )

        if self.step.workflow_id != group_workflow_id:
            raise ValidationError(
                "مرحله انتخاب‌شده باید متعلق به فرآیند همین فرم باشد."
            )

    class Meta:
        ordering = ["group"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(can_edit=False) | models.Q(can_view=True),
                name="repeatable_group_access_edit_requires_view",
            ),
        ]

    def __str__(self):
        subject = self.user or self.role or "GLOBAL"
        return f"{self.group} - {subject}"

class FormData(models.Model):
    instance = models.OneToOneField(
        WorkflowInstance,
        on_delete=models.PROTECT,
        related_name="form_data",
    )

    data = models.JSONField(
        default=dict,
        blank=True,
    )

    is_submitted = models.BooleanField(
        default=False,
    )

    submitted_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="submitted_form_data",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    def __str__(self):
        return f"Form data - {self.instance}"

class BusinessCalendar(models.Model):
    name = models.CharField(
        max_length=150,
        unique=True,
    )

    timezone = models.CharField(
        max_length=64,
        default="Asia/Tehran",
    )

    is_active = models.BooleanField(
        default=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    def __str__(self):
        return self.name

class WeeklySchedule(models.Model):

    class Weekday(models.IntegerChoices):
        MONDAY = 0, "Monday"
        TUESDAY = 1, "Tuesday"
        WEDNESDAY = 2, "Wednesday"
        THURSDAY = 3, "Thursday"
        FRIDAY = 4, "Friday"
        SATURDAY = 5, "Saturday"
        SUNDAY = 6, "Sunday"

    calendar = models.ForeignKey(
        BusinessCalendar,
        on_delete=models.PROTECT,
        related_name="weekly_schedules",
    )

    weekday = models.PositiveSmallIntegerField(
        choices=Weekday.choices,
    )

    is_working = models.BooleanField(
        default=True,
    )

    class Meta:
        ordering = ["weekday"]

        constraints = [
            models.UniqueConstraint(
                fields=["calendar", "weekday"],
                name="unique_calendar_weekday",
            ),
        ]

    def __str__(self):
        return f"{self.calendar.name} - {self.get_weekday_display()}"

class WorkingInterval(models.Model):
    weekly_schedule = models.ForeignKey(
        WeeklySchedule,
        on_delete=models.CASCADE,
        related_name="intervals",
    )

    start_time = models.TimeField()
    end_time = models.TimeField()

    class Meta:
        ordering = ["start_time"]

    def clean(self):
        if self.start_time >= self.end_time:
            raise ValidationError(
                "زمان شروع باید قبل از زمان پایان باشد."
            )

        overlapping = WorkingInterval.objects.filter(
            weekly_schedule=self.weekly_schedule,
            start_time__lt=self.end_time,
            end_time__gt=self.start_time,
        )

        if self.pk:
            overlapping = overlapping.exclude(pk=self.pk)

        if overlapping.exists():
            raise ValidationError(
                "بازه زمانی با یک بازه دیگر هم‌پوشانی دارد."
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.start_time} - {self.end_time}"

class CalendarException(models.Model):

    class Status(models.TextChoices):
        WORKING = "WORKING", "Working"
        NON_WORKING = "NON_WORKING", "Non-working"

    calendar = models.ForeignKey(
        BusinessCalendar,
        on_delete=models.PROTECT,
        related_name="exceptions",
    )

    date = models.DateField()

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
    )

    title = models.CharField(
        max_length=150,
        blank=True,
    )

    description = models.TextField(
        blank=True,
    )

    class Meta:
        ordering = ["date"]

        constraints = [
            models.UniqueConstraint(
                fields=["calendar", "date"],
                name="unique_calendar_exception_date",
            ),
        ]

    def __str__(self):
        return (
            f"{self.calendar.name} - "
            f"{self.date} - "
            f"{self.status}"
        )

class CalendarExceptionInterval(models.Model):
    exception = models.ForeignKey(
        "CalendarException",
        on_delete=models.CASCADE,
        related_name="intervals",
    )

    start_time = models.TimeField()
    end_time = models.TimeField()

    class Meta:
        ordering = ["start_time"]

    def clean(self):
        if self.start_time >= self.end_time:
            raise ValidationError(
                "زمان شروع باید قبل از زمان پایان باشد."
            )

        if not self.exception_id:
            return

        if self.exception.status != CalendarException.Status.WORKING:
            raise ValidationError(
                "برای یک Exception غیرکاری نمی‌توان بازه زمانی تعریف کرد."
            )

        overlapping = CalendarExceptionInterval.objects.filter(
            exception=self.exception,
            start_time__lt=self.end_time,
            end_time__gt=self.start_time,
        )

        if self.pk:
            overlapping = overlapping.exclude(pk=self.pk)

        if overlapping.exists():
            raise ValidationError(
                "بازه زمانی با یک بازه دیگر هم‌پوشانی دارد."
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.start_time} - {self.end_time}"

class WorkflowStepSLA(models.Model):
    step = models.OneToOneField(
        WorkflowStep,
        on_delete=models.PROTECT,
        related_name="sla",
    )

    calendar = models.ForeignKey(
        BusinessCalendar,
        on_delete=models.PROTECT,
        related_name="step_slas",
    )

    duration = models.DurationField()

    warning_before = models.DurationField(
        null=True,
        blank=True,
    )

    is_active = models.BooleanField(
        default=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )


class FormPrintSettings(models.Model):
    """Document-level print settings, kept separate from the form definition."""

    class PageSize(models.TextChoices):
        A4 = "A4", "A4"
        A5 = "A5", "A5"

    class Orientation(models.TextChoices):
        PORTRAIT = "PORTRAIT", "عمودی"
        LANDSCAPE = "LANDSCAPE", "افقی"

    form = models.OneToOneField(
        FormDefinition,
        on_delete=models.CASCADE,
        related_name="print_settings",
        verbose_name="فرم",
    )
    document_title = models.CharField(
        max_length=200,
        blank=True,
        default="",
        verbose_name="عنوان سند چاپی",
    )
    subtitle = models.CharField(
        max_length=250,
        blank=True,
        default="",
        verbose_name="زیرعنوان سند",
    )
    header_text = models.TextField(
        blank=True,
        default="",
        verbose_name="متن سربرگ",
    )
    footer_text = models.TextField(
        blank=True,
        default="",
        verbose_name="متن پابرگ",
    )
    page_size = models.CharField(
        max_length=2,
        choices=PageSize.choices,
        default=PageSize.A4,
        verbose_name="اندازه کاغذ",
    )
    orientation = models.CharField(
        max_length=10,
        choices=Orientation.choices,
        default=Orientation.PORTRAIT,
        verbose_name="جهت صفحه",
    )
    show_workflow_name = models.BooleanField(
        default=True,
        verbose_name="نمایش نام فرایند",
    )
    show_instance_number = models.BooleanField(
        default=True,
        verbose_name="نمایش شماره فرایند",
    )
    show_created_at = models.BooleanField(
        default=True,
        verbose_name="نمایش تاریخ ایجاد",
    )
    show_empty_values = models.BooleanField(
        default=False,
        verbose_name="نمایش فیلدهای خالی",
    )
    show_signatures = models.BooleanField(
        default=False,
        verbose_name="نمایش محل امضا",
    )
    signature_count = models.PositiveSmallIntegerField(
        default=2,
        verbose_name="تعداد محل امضا",
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name="آخرین ویرایش",
    )

    class Meta:
        verbose_name = "تنظیمات چاپ فرم"
        verbose_name_plural = "تنظیمات چاپ فرم"

    def __str__(self):
        return f"تنظیمات چاپ - {self.form}"


class FormPrintSectionSettings(models.Model):
    """Print visibility, title and ordering for an individual form section."""

    section = models.OneToOneField(
        FormSection,
        on_delete=models.CASCADE,
        related_name="print_settings",
        verbose_name="بخش فرم",
    )
    is_enabled = models.BooleanField(
        default=True,
        verbose_name="چاپ این بخش",
    )
    title_override = models.CharField(
        max_length=200,
        blank=True,
        default="",
        verbose_name="عنوان جایگزین در چاپ",
    )
    print_order = models.PositiveIntegerField(
        default=0,
        verbose_name="ترتیب چاپ",
    )

    class Meta:
        ordering = ["print_order", "pk"]
        verbose_name = "تنظیمات چاپ بخش"
        verbose_name_plural = "تنظیمات چاپ بخش"

    def __str__(self):
        return f"تنظیمات چاپ بخش - {self.section}"


class FormPrintFieldSettings(models.Model):
    """Print settings for either one normal field or one repeatable group."""

    class GroupLayout(models.TextChoices):
        TABLE = "TABLE", "جدول"
        BLOCKS = "BLOCKS", "بلوک‌های جداگانه"

    field = models.ForeignKey(
        FormField,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="print_settings",
        verbose_name="فیلد",
    )
    repeatable_group = models.ForeignKey(
        FormRepeatableGroup,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="print_settings",
        verbose_name="گروه تکرارشونده",
    )
    is_enabled = models.BooleanField(
        default=True,
        verbose_name="چاپ شود",
    )
    title_override = models.CharField(
        max_length=200,
        blank=True,
        default="",
        verbose_name="عنوان جایگزین در چاپ",
    )
    print_order = models.PositiveIntegerField(
        default=0,
        verbose_name="ترتیب چاپ",
    )
    group_layout = models.CharField(
        max_length=10,
        choices=GroupLayout.choices,
        default=GroupLayout.TABLE,
        verbose_name="نحوه نمایش گروه",
    )

    class Meta:
        ordering = ["print_order", "pk"]
        verbose_name = "تنظیمات چاپ فیلد یا گروه"
        verbose_name_plural = "تنظیمات چاپ فیلدها و گروه‌ها"
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(field__isnull=False, repeatable_group__isnull=True)
                    | models.Q(field__isnull=True, repeatable_group__isnull=False)
                ),
                name="print_field_or_group_exactly_one",
            ),
            models.UniqueConstraint(
                fields=["field"],
                name="unique_print_settings_field",
            ),
            models.UniqueConstraint(
                fields=["repeatable_group"],
                name="unique_print_settings_group",
            ),
        ]

    def clean(self):
        super().clean()
        if (self.field_id is None) == (self.repeatable_group_id is None):
            raise ValidationError(
                "تنظیمات چاپ باید دقیقاً به یک فیلد یا یک گروه تکرارشونده متصل باشد."
            )

    def __str__(self):
        target = self.field or self.repeatable_group
        return f"تنظیمات چاپ - {target}"

