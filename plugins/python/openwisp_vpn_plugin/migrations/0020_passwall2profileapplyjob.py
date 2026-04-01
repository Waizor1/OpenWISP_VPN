import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("openwisp_vpn_plugin", "0019_passwall2profilerequest"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Passwall2ProfileApplyJob",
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
                            ("applied", "Applied"),
                            ("blocked", "Blocked"),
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
                        help_text="Latest operator-facing status detail for this staged apply job.",
                    ),
                ),
                (
                    "status_context",
                    models.JSONField(
                        blank=True,
                        default=dict,
                        help_text="Structured execution details captured for auditing and status reporting.",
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
                        help_text="User who created the staged apply job.",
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
                        help_text="User who triggered the staged apply execution.",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "request",
                    models.OneToOneField(
                        help_text="Accepted staged request that this per-device apply job executes.",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="apply_job",
                        to="openwisp_vpn_plugin.passwall2profilerequest",
                    ),
                ),
            ],
            options={
                "verbose_name": "Passwall2 profile apply job",
                "verbose_name_plural": "Passwall2 profile apply jobs",
                "ordering": ("-created", "-pk"),
            },
        ),
    ]
