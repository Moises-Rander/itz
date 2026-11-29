import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('matriculas', '0003_portal_mensalidades'),
    ]

    operations = [
        migrations.RemoveField(model_name='configuracaopagamento', name='dias_primeiro_vencimento'),
        migrations.AddField(
            model_name='configuracaopagamento', name='dia_vencimento',
            field=models.PositiveSmallIntegerField(
                default=10, verbose_name='dia de vencimento das mensalidades',
                validators=[django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(28)],
                help_text='Todas as mensalidades vencem neste dia do mês. A 1ª vence no 2º mês de '
                          'aula (o 1º mês não tem mensalidade).'),
        ),
        migrations.RemoveField(model_name='matricula', name='cobra_matricula'),
        migrations.AlterField(
            model_name='matricula', name='valor_original',
            field=models.DecimalField(decimal_places=2, max_digits=10, verbose_name='taxa de matrícula (tabela)'),
        ),
    ]
