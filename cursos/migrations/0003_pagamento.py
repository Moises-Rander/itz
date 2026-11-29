from django.db import migrations, models


def _campos_produto():
    return [
        ('possui_matricula', models.BooleanField(
            'possui matrícula', default=True,
            help_text='Cobra uma taxa de matrícula no ato da inscrição (pode ser parcelada no cartão).')),
        ('possui_mensalidade', models.BooleanField(
            'possui mensalidade', default=False,
            help_text='Cobra mensalidades durante a turma (quantidade calculada pelas datas da turma).')),
        ('valor_matricula_padrao', models.DecimalField(
            'valor da matrícula (padrão)', max_digits=10, decimal_places=2, null=True, blank=True,
            help_text='Usado nas turmas que deixarem o valor em branco.')),
        ('valor_mensalidade_padrao', models.DecimalField(
            'valor da mensalidade (padrão)', max_digits=10, decimal_places=2, null=True, blank=True,
            help_text='Usado nas turmas que deixarem o valor em branco.')),
    ]


class Migration(migrations.Migration):

    dependencies = [
        ('cursos', '0002_formacao_aulas'),
    ]

    operations = [
        *[migrations.AddField(model_name=m, name=n, field=f)
          for m in ('curso', 'formacao') for n, f in _campos_produto()],
        migrations.RenameField(model_name='turma', old_name='preco', new_name='valor_matricula'),
        migrations.AlterField(
            model_name='turma', name='valor_matricula',
            field=models.DecimalField(
                'valor da matrícula (R$)', max_digits=10, decimal_places=2, null=True, blank=True,
                help_text='Em branco = valor padrão do curso/formação.'),
        ),
        migrations.AddField(
            model_name='turma', name='valor_mensalidade',
            field=models.DecimalField(
                'valor da mensalidade (R$)', max_digits=10, decimal_places=2, null=True, blank=True,
                help_text='Em branco = valor padrão do curso/formação.'),
        ),
    ]
