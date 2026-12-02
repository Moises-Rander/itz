"""Cargo do membro da equipe passa de texto livre para uma lista fixa (TextChoices).

Converte os textos já cadastrados ("Professor", "reitor", "Secretária"...) para os
códigos novos. Se houver algum cargo que não dá para converter, a migration para e
lista os valores, para que sejam corrigidos no admin antes de rodá-la de novo.
"""
import unicodedata

from django.db import migrations, models

CODIGOS = {
    'reitor': 'REITOR',
    'reitora': 'REITOR',
    'vice-reitor': 'VICE_REITOR',
    'vice-reitora': 'VICE_REITOR',
    'vice reitor': 'VICE_REITOR',
    'vice reitora': 'VICE_REITOR',
    'diretor': 'DIRETOR',
    'diretora': 'DIRETOR',
    'coordenador': 'COORDENADOR',
    'coordenadora': 'COORDENADOR',
    'secretario': 'SECRETARIO',
    'secretaria': 'SECRETARIO',
    'professor': 'PROFESSOR',
    'professora': 'PROFESSOR',
    'prof.': 'PROFESSOR',
}


def _normalizar(texto):
    sem_acento = unicodedata.normalize('NFKD', texto).encode('ascii', 'ignore').decode()
    return ' '.join(sem_acento.lower().split())


def texto_para_codigo(apps, schema_editor):
    MembroEquipe = apps.get_model('cms', 'MembroEquipe')
    desconhecidos = set()
    for membro in MembroEquipe.objects.all():
        codigo = CODIGOS.get(_normalizar(membro.cargo))
        if codigo is None:
            desconhecidos.add(membro.cargo)
            continue
        membro.cargo = codigo
        membro.save(update_fields=['cargo'])
    if desconhecidos:
        raise RuntimeError(
            'Cargos sem correspondência na nova lista: '
            + ', '.join(sorted(repr(c) for c in desconhecidos))
            + '. Ajuste-os no admin (ou acrescente-os em CODIGOS) e rode a migration de novo.'
        )


def codigo_para_texto(apps, schema_editor):
    MembroEquipe = apps.get_model('cms', 'MembroEquipe')
    rotulos = dict(MembroEquipe._meta.get_field('cargo').choices)
    for membro in MembroEquipe.objects.all():
        membro.cargo = rotulos.get(membro.cargo, membro.cargo)
        membro.save(update_fields=['cargo'])


class Migration(migrations.Migration):

    dependencies = [
        ('cms', '0002_membro_professor'),
        # 0005 cria membros com cargo "Professor"; a conversão precisa rodar depois dela.
        ('cursos', '0005_converter_modulos_e_professores'),
    ]

    operations = [
        migrations.AlterField(
            model_name='membroequipe',
            name='cargo',
            field=models.CharField(
                choices=[
                    ('REITOR', 'Reitor'),
                    ('VICE_REITOR', 'Vice-reitor'),
                    ('DIRETOR', 'Diretor'),
                    ('COORDENADOR', 'Coordenador'),
                    ('SECRETARIO', 'Secretário'),
                    ('PROFESSOR', 'Professor'),
                ],
                max_length=120,
                verbose_name='cargo',
            ),
        ),
        migrations.RunPython(texto_para_codigo, codigo_para_texto),
        migrations.AlterField(
            model_name='membroequipe',
            name='cargo',
            field=models.CharField(
                choices=[
                    ('REITOR', 'Reitor'),
                    ('VICE_REITOR', 'Vice-reitor'),
                    ('DIRETOR', 'Diretor'),
                    ('COORDENADOR', 'Coordenador'),
                    ('SECRETARIO', 'Secretário'),
                    ('PROFESSOR', 'Professor'),
                ],
                max_length=20,
                verbose_name='cargo',
            ),
        ),
    ]
