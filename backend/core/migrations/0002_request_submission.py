from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="request",
            name="version",
            field=models.PositiveIntegerField(default=0, verbose_name="версия подачи"),
        ),
        migrations.AlterField(
            model_name="request",
            name="kind",
            field=models.CharField(
                choices=[
                    ("annual", "Годовая"),
                    ("operational", "Оперативная"),
                    ("release", "Освобождение"),
                ],
                default="annual",
                max_length=16,
                verbose_name="вид обращения",
            ),
        ),
        migrations.AlterField(
            model_name="requestevent",
            name="action",
            field=models.CharField(
                choices=[
                    ("created", "Создана"),
                    ("edited", "Черновик изменён"),
                    ("submitted", "Подана"),
                    ("returned", "Возвращена на доработку"),
                    ("sent_to_approval", "Направлена на согласование"),
                    ("approved", "Согласована"),
                    ("rejected", "Отклонена"),
                    ("started", "Передана в исполнение"),
                    ("fulfilled", "Факт зафиксирован"),
                    ("confirmed", "Получение подтверждено"),
                    ("closed", "Закрыта"),
                    ("cancelled", "Отменена"),
                    ("released", "Освобождена"),
                ],
                max_length=32,
                verbose_name="действие",
            ),
        ),
    ]
