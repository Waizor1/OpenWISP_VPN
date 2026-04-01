import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("openwisp_vpn_plugin", "0020_passwall2profileapplyjob"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Passwall2ProfileRolloutJob",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("pending", "Pending"),
                            ("running", "Running"),
                            ("halted", "Halted"),
                            ("completed", "Completed"),
                            ("blocked", "Blocked"),
                            ("error", "Error"),
                        ],
                        default="pending",
                        max_length=16,
                    ),
                ),
                (
                    "halt_requested",
                    models.BooleanField(
                        default=False,
                        help_text="Operator-controlled halt flag. Execution stops before the next pending device job.",
                    ),
                ),
                (
                    "status_message",
                    models.TextField(
                        blank=True,
                        default="",
                        help_text="Latest operator-facing status detail for this rollout job.",
                    ),
                ),
                (
                    "status_context",
                    models.JSONField(
                        blank=True,
                        default=dict,
                        help_text="Structured rollout execution details captured for auditing and resume decisions.",
                    ),
                ),
                ("started_at", models.DateTimeField(blank=True, null=True)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("created", models.DateTimeField(auto_now_add=True)),
                ("modified", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        help_text="User who created the rollout job.",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "executed_by",
                    models.ForeignKey(
                        blank=True,
                        help_text="User who last triggered rollout execution or resume.",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "halted_by",
                    models.ForeignKey(
                        blank=True,
                        help_text="User who requested the latest rollout halt, when available.",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "Passwall2 profile rollout job",
                "verbose_name_plural": "Passwall2 profile rollout jobs",
                "ordering": ("-created", "-pk"),
            },
        ),
        migrations.CreateModel(
            name="Passwall2ProfileRolloutResult",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "position",
                    models.PositiveIntegerField(
                        help_text="Caller-supplied rollout order for the explicit staged apply job."
                    ),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("pending", "Pending"),
                            ("running", "Running"),
                            ("applied", "Applied"),
                            ("blocked", "Blocked"),
                            ("error", "Error"),
                        ],
                        default="pending",
                        max_length=16,
                    ),
                ),
                (
                    "status_message",
                    models.TextField(
                        blank=True,
                        default="",
                        help_text="Latest operator-facing status detail for this rollout result.",
                    ),
                ),
                (
                    "status_context",
                    models.JSONField(
                        blank=True,
                        default=dict,
                        help_text="Structured per-device rollout result details captured for auditing and resume decisions.",
                    ),
                ),
                ("started_at", models.DateTimeField(blank=True, null=True)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("created", models.DateTimeField(auto_now_add=True)),
                ("modified", models.DateTimeField(auto_now=True)),
                (
                    "apply_job",
                    models.OneToOneField(
                        help_text="Explicit staged apply job that this rollout result tracks.",
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="rollout_result",
                        to="openwisp_vpn_plugin.passwall2profileapplyjob",
                    ),
                ),
                (
                    "rollout_job",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="results",
                        to="openwisp_vpn_plugin.passwall2profilerolloutjob",
                    ),
                ),
            ],
            options={
                "verbose_name": "Passwall2 profile rollout result",
                "verbose_name_plural": "Passwall2 profile rollout results",
                "ordering": ("position", "pk"),
            },
        ),
        migrations.AddConstraint(
            model_name="passwall2profilerolloutresult",
            constraint=models.UniqueConstraint(
                fields=("rollout_job", "position"),
                name="unique_passwall2_rollout_job_position",
            ),
        ),
    ]
