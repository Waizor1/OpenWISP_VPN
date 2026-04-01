from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("openwisp_users", "__first__"),
        ("openwisp_vpn_plugin", "0015_passwall2baselinerevision"),
    ]

    operations = [
        migrations.AddField(
            model_name="passwall2baselinerevision",
            name="organization",
            field=models.ForeignKey(
                blank=True,
                help_text="Required only for organization-scoped baseline revisions. Shared/global revisions must leave this empty.",
                null=True,
                on_delete=models.PROTECT,
                related_name="passwall2_baseline_revisions",
                to="openwisp_users.organization",
            ),
        ),
        migrations.AddField(
            model_name="passwall2baselinerevision",
            name="target_scope",
            field=models.CharField(
                choices=[
                    ("global", "Shared / global"),
                    ("organization", "Organization scoped"),
                ],
                default="organization",
                help_text="Fail-closed target scope for explicit-list draft materialization. Use organization scope unless wider shared/global use is intended explicitly.",
                max_length=32,
            ),
        ),
    ]
