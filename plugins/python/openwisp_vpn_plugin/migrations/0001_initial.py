import django.db.models.deletion
import swapper
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        swapper.dependency('config', 'Device'),
        swapper.dependency('connection', 'Command'),
    ]

    operations = [
        migrations.CreateModel(
            name='Passwall2Profile',
            fields=[
                (
                    'id',
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name='ID',
                    ),
                ),
                (
                    'enabled',
                    models.BooleanField(
                        db_index=True,
                        default=False,
                        help_text='Enable Passwall2 on this router after syncing the profile.',
                    ),
                ),
                ('remark', models.CharField(default='OpenWISP', max_length=64)),
                (
                    'subscription_url',
                    models.TextField(
                        blank=True,
                        help_text='Single Passwall2 subscription URL to import on the router.',
                    ),
                ),
                (
                    'allow_insecure',
                    models.BooleanField(
                        default=False,
                        help_text='Skip TLS certificate validation when importing the subscription.',
                    ),
                ),
                (
                    'access_mode',
                    models.CharField(
                        blank=True,
                        choices=[
                            ('', 'Auto'),
                            ('direct', 'Direct'),
                            ('proxy', 'Proxy'),
                        ],
                        default='',
                        help_text='How the router should fetch the subscription URL.',
                        max_length=16,
                    ),
                ),
                (
                    'user_agent',
                    models.CharField(blank=True, default='passwall2', max_length=255),
                ),
                (
                    'last_sync_status',
                    models.CharField(
                        choices=[
                            ('never-run', 'never run'),
                            ('in-progress', 'in progress'),
                            ('success', 'success'),
                            ('failed', 'failed'),
                        ],
                        db_index=True,
                        default='never-run',
                        max_length=16,
                    ),
                ),
                ('last_sync_at', models.DateTimeField(blank=True, null=True)),
                ('last_error', models.TextField(blank=True)),
                ('created', models.DateTimeField(auto_now_add=True)),
                ('modified', models.DateTimeField(auto_now=True)),
                (
                    'device',
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='passwall2_profile',
                        to=swapper.get_model_name('config', 'Device'),
                    ),
                ),
                (
                    'last_sync_command',
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name='passwall2_profiles',
                        to=swapper.get_model_name('connection', 'Command'),
                    ),
                ),
            ],
            options={
                'verbose_name': 'Passwall2 profile',
                'verbose_name_plural': 'Passwall2 profiles',
                'ordering': ('device__name',),
            },
        ),
    ]
