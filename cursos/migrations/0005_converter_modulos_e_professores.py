"""2/3 — dados.

- Cada Módulo de formação vira um Curso (com as mesmas aulas, na mesma ordem
  dentro da formação): publicado, taxa de matrícula 0 e sem turma (portanto sem
  matrícula aberta). Se já existir um curso com o mesmo nome, ele é reaproveitado.
- Cada Professor vira um Membro da equipe (cargo "Professor"), e o professor de
  cada curso passa a ser o primeiro professor das turmas dele.
- Taxa de matrícula padrão em branco vira 0.
"""
from django.db import migrations
from django.utils.text import slugify


def _slug_livre(Curso, nome):
    base = slugify(nome)[:200] or 'curso'
    slug, n = base, 2
    while Curso.objects.filter(slug=slug).exists():
        slug = f'{base}-{n}'
        n += 1
    return slug


def converter(apps, schema_editor):
    Curso = apps.get_model('cursos', 'Curso')
    Formacao = apps.get_model('cursos', 'Formacao')
    Modulo = apps.get_model('cursos', 'Modulo')
    ModuloFormacao = apps.get_model('cursos', 'ModuloFormacao')
    Aula = apps.get_model('cursos', 'Aula')
    Turma = apps.get_model('cursos', 'Turma')
    Professor = apps.get_model('cursos', 'Professor')
    MembroEquipe = apps.get_model('cms', 'MembroEquipe')

    # Módulos → cursos
    for modulo in Modulo.objects.order_by('formacao_id', 'ordem', 'id'):
        curso = Curso.objects.filter(nome__iexact=modulo.nome.strip()).first()
        if curso is None:
            curso = Curso.objects.create(
                nome=modulo.nome.strip(), slug=_slug_livre(Curso, modulo.nome),
                publicado=True, valor_matricula_padrao=0,
            )
        aulas = Aula.objects.filter(modulo=modulo)
        if Aula.objects.filter(curso=curso).exists():
            aulas.delete()  # curso reaproveitado já tem as próprias aulas
        else:
            aulas.update(curso=curso, modulo=None)
        ModuloFormacao.objects.get_or_create(
            formacao_id=modulo.formacao_id, curso=curso, defaults={'ordem': modulo.ordem})

    # Professores → membros da equipe
    novo_id = {}
    for p in Professor.objects.order_by('ordem', 'nome'):
        membro = MembroEquipe.objects.create(
            nome=p.nome, cargo='Professor', titulacao=p.titulacao, bio=p.bio,
            foto=p.foto.name if p.foto else None, exibir_na_home=p.exibir_na_home,
            ordem=p.ordem, is_ativo=True,
        )
        novo_id[p.pk] = membro.pk
    for curso in Curso.objects.filter(professor__isnull=True):
        prof = (Professor.objects.filter(turmas__curso=curso).order_by('turmas__id').first())
        if prof is not None:
            curso.professor_id = novo_id[prof.pk]
            curso.save(update_fields=['professor'])

    # Taxa de matrícula sempre definida (pode ser 0).
    for modelo in (Curso, Formacao):
        modelo.objects.filter(valor_matricula_padrao__isnull=True).update(valor_matricula_padrao=0)
    Turma.objects.filter(formacao__isnull=True).update(valor_mensalidade=None)


class Migration(migrations.Migration):

    dependencies = [
        ('cursos', '0004_modulos_sao_cursos'),
    ]

    operations = [
        migrations.RunPython(converter, migrations.RunPython.noop),
    ]
