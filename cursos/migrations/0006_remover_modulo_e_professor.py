"""3/3 — remove a estrutura antiga (Módulo, Professor, aulas de módulo, flags de
cobrança) depois que a 0005 copiou os dados."""
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('cursos', '0005_converter_modulos_e_professores'),
    ]

    operations = [
        # Aulas: só de curso
        migrations.RemoveConstraint(model_name='aula', name='aula_curso_xor_modulo'),
        migrations.RemoveField(model_name='aula', name='modulo'),
        migrations.AlterField(
            model_name='aula', name='curso',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='aulas', to='cursos.curso', verbose_name='curso'),
        ),
        # Módulo antigo sai; o novo assume o nome "modulos"
        migrations.DeleteModel(name='Modulo'),
        migrations.AlterField(
            model_name='moduloformacao', name='formacao',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='modulos', to='cursos.formacao', verbose_name='formação'),
        ),
        migrations.AddField(
            model_name='formacao', name='cursos',
            field=models.ManyToManyField(related_name='formacoes', through='cursos.ModuloFormacao', to='cursos.curso', verbose_name='módulos'),
        ),
        # Professor vira membro da equipe
        migrations.RemoveField(model_name='turma', name='professores'),
        migrations.DeleteModel(name='Professor'),
        # Cobrança: toda turma tem matrícula; mensalidade só na formação
        migrations.RemoveField(model_name='curso', name='possui_matricula'),
        migrations.RemoveField(model_name='curso', name='possui_mensalidade'),
        migrations.RemoveField(model_name='curso', name='valor_mensalidade_padrao'),
        migrations.RemoveField(model_name='formacao', name='possui_matricula'),
        migrations.RemoveField(model_name='formacao', name='possui_mensalidade'),
        migrations.AlterField(
            model_name='curso', name='valor_matricula_padrao',
            field=models.DecimalField(decimal_places=2, default=0, max_digits=10, verbose_name='taxa de matrícula (padrão)', help_text='Usada nas turmas que deixarem o valor em branco. Pode ser 0.'),
        ),
        migrations.AlterField(
            model_name='formacao', name='valor_matricula_padrao',
            field=models.DecimalField(decimal_places=2, default=0, max_digits=10, verbose_name='taxa de matrícula (padrão)', help_text='Usada nas turmas que deixarem o valor em branco. Pode ser 0.'),
        ),
        migrations.AlterField(
            model_name='formacao', name='valor_mensalidade_padrao',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True, verbose_name='mensalidade (padrão)', help_text='Usada nas turmas que deixarem o valor em branco.'),
        ),
        migrations.AlterField(
            model_name='curso', name='publicado',
            field=models.BooleanField(default=True, verbose_name='publicado', help_text='Desmarcado, some de todo o site (inclusive da grade das formações). A matrícula abre sozinha quando houver uma turma vigente.'),
        ),
        migrations.AlterField(
            model_name='formacao', name='publicado',
            field=models.BooleanField(default=True, verbose_name='publicado', help_text='Desmarcado, some de todo o site (inclusive da grade das formações). A matrícula abre sozinha quando houver uma turma vigente.'),
        ),
        migrations.AlterField(
            model_name='turma', name='valor_matricula',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True, verbose_name='taxa de matrícula (R$)', help_text='Em branco = valor padrão do curso/formação.'),
        ),
        migrations.AlterField(
            model_name='turma', name='valor_mensalidade',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True, verbose_name='mensalidade (R$)', help_text='Só formação. Em branco = valor padrão da formação.'),
        ),
    ]
