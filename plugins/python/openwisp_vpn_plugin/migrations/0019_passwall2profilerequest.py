from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("openwisp_vpn_plugin", "0018_passwall2baselinerevision_device_group"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Passwall2ProfileRequest",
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
                    "request_type",
                    models.CharField(
                        choices=[("staged", "Staged"), ("live", "Live")],
                        max_length=16,
                    ),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[("accepted", "Accepted"), ("blocked", "Blocked")],
                        max_length=16,
                    ),
                ),
                (
                    "profile_state_snapshot",
                    models.JSONField(
                        blank=True,
                        default=dict,
                        help_text="Current device profile state captured when the request record was created.",
                    ),
                ),
                (
                    "gate_outcome_snapshot",
                    models.JSONField(
                        blank=True,
                        default=dict,
                        help_text="Structured result of the existing device-level safety checks at request creation time.",
                    ),
                ),
                ("created", models.DateTimeField(auto_now_add=True)),
                (
                    "profile",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="request_records",
                        to="openwisp_vpn_plugin.passwall2profile",
                    ),
                ),
                (
                    "requested_by",
                    models.ForeignKey(
                        blank=True,
                        help_text="User who created the device-scoped staged/live request.",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "Passwall2 profile request",
                "verbose_name_plural": "Passwall2 profile requests",
                "ordering": ("-created", "-pk"),
            },
        ),
    ]
