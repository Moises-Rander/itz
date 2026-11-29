"""1/3 — estrutura nova ao lado da antiga (módulos como cursos, professor no curso,
turmas de módulo na turma da formação). Nada é apagado aqui."""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('cms', '0002_membro_professor'),
        ('cursos', '0003_pagamento'),
    ]

    operations = [
        migrations.CreateModel(
            name='ModuloFormacao',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('ordem', models.PositiveIntegerField(default=1, verbose_name='ordem')),
                ('curso', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='modulos_em', to='cursos.curso', verbose_name='curso')),
                ('formacao', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='modulos_novos', to='cursos.formacao', verbose_name='formação')),
            ],
            options={
                'verbose_name': 'módulo',
                'verbose_name_plural': 'módulos (cursos da formação)',
                'ordering': ['formacao', 'ordem', 'id'],
                'constraints': [models.UniqueConstraint(fields=('formacao', 'curso'), name='curso_uma_vez_por_formacao')],
            },
        ),
        migrations.AddField(
            model_name='curso', name='professor',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='cursos', to='cms.membroequipe', verbose_name='professor'),
        ),
        migrations.AddField(
            model_name='turma', name='turmas_modulos',
            field=models.ManyToManyField(blank=True, related_name='turmas_formacao', to='cursos.turma', verbose_name='turmas dos módulos', help_text='Só formação: as turmas dos cursos (módulos) em que o aluno da formação estuda. Ele ocupa uma vaga em cada uma.'),
        ),
    ]
