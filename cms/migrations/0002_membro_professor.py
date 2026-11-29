from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('cms', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='membroequipe', name='titulacao',
            field=models.CharField('titulação', max_length=150, blank=True,
                                   help_text='Ex.: Mestre em Teologia.'),
        ),
        migrations.AddField(
            model_name='membroequipe', name='exibir_na_home',
            field=models.BooleanField('exibir na home', default=False,
                                      help_text='Aparece em "Nossos professores" na página inicial.'),
        ),
        migrations.AlterField(
            model_name='membroequipe', name='cargo',
            field=models.CharField('cargo', max_length=120, help_text='Ex.: Reitor, Professor.'),
        ),
        migrations.AlterField(
            model_name='membroequipe', name='is_ativo',
            field=models.BooleanField('ativo', default=True,
                                      help_text='Desmarcado, não aparece em nenhuma página.'),
        ),
    ]
