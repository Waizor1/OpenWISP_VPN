from django.db import migrations, models
import django.db.models.deletion
import swapper


class Migration(migrations.Migration):
    dependencies = [
        swapper.dependency("config", "DeviceGroup"),
        ("openwisp_vpn_plugin", "0017_passwall2baselinematerializationaudit"),
    ]

    operations = [
        migrations.AddField(
            model_name="passwall2baselinerevision",
            name="device_group",
            field=models.ForeignKey(
                blank=True,
                help_text=(
                    "Optional explicit-list allow-list for target devices. "
                    "Only caller-supplied profiles already pinned to this device group are allowed."
                ),
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="passwall2_baseline_revisions",
                to=swapper.get_model_name("config", "DeviceGroup"),
            ),
        ),
    ]
