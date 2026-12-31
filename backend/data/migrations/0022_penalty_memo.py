from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('data', '0021_graph_analysis')]
    operations = [
        migrations.AddField(model_name='lessonpenalty', name='in_memo',
                            field=models.BooleanField(default=False, db_default=False, editable=False)),
    ]
