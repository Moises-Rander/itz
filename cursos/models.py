"""Catálogo: Cursos, Formações, Aulas e Turmas.

- Curso: N aulas ordenadas e um professor (membro da equipe). Vendido avulso.
- Formação: N cursos ordenados (os "módulos"); um curso pode estar em várias
  formações e continua à venda avulso.
- Aula: a menor unidade (só o nome), sempre de um curso.
- Turma: oferta de um Curso OU de uma Formação, com datas, vagas e horários.
  A turma da formação aponta para as turmas dos cursos (módulos) que a compõem:
  o aluno da formação ocupa vaga em todas elas, disputando com o aluno avulso.

Matrícula aberta = existe turma vigente (publicada, antes do início, com vaga).
Sem turma vigente o curso publicado aparece no site sem preço e sem matrícula.

Pagamento: toda turma cobra a taxa de matrícula (pode ser 0); a de formação
também cobra mensalidades, uma por mês de aula a partir do 2º mês. O valor vem
da turma ou, em branco, do padrão do curso/formação.
"""
import calendar
from datetime import date

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.text import slugify


def _slug_unico(instancia, origem):
    base = slugify(origem)[:200] or 'item'
    slug, n = base, 2
    modelo = type(instancia)
    while modelo.objects.filter(slug=slug).exclude(pk=instancia.pk).exists():
        slug = f'{base}-{n}'
        n += 1
    return slug


class ProdutoBase(models.Model):
    """Campos comuns de Curso e Formação (o que aparece na vitrine)."""

    nome = models.CharField('nome', max_length=150)
    slug = models.SlugField(
        'endereço na URL', max_length=220, unique=True, blank=True,
        help_text='Gerado a partir do nome se ficar em branco.',
    )
    resumo = models.CharField(
        'resumo', max_length=300, blank=True, help_text='Texto curto exibido no card.'
    )
    descricao = models.TextField('descrição', blank=True)
    imagem = models.ImageField('imagem', upload_to='catalogo/', null=True, blank=True)
    carga_horaria = models.PositiveIntegerField('carga horária (horas)', default=0)
    publicado = models.BooleanField(
        'publicado', default=True,
        help_text='Desmarcado, some da home, da lista de cursos e da página própria. Como '
                  'módulo, continua na grade das formações (só com nome, professor e aulas). '
                  'A matrícula abre sozinha quando houver uma turma vigente.',
    )
    valor_matricula_padrao = models.DecimalField(
        'taxa de matrícula (padrão)', max_digits=10, decimal_places=2, default=0,
        help_text='Usada nas turmas que deixarem o valor em branco. Pode ser 0.',
    )
    # Formas de pagamento da taxa de matrícula (boleto não: a vaga fica reservada
    # só alguns minutos esperando o pagamento).
    matricula_pix = models.BooleanField('matrícula por PIX', default=True)
    matricula_cartao = models.BooleanField('matrícula no cartão de crédito', default=True)
    max_parcelas = models.PositiveSmallIntegerField(
        'máximo de parcelas no cartão', default=12,
        help_text='Parcelamento da taxa de matrícula. O acréscimo de cada parcela vem de '
                  '"Taxas de parcelamento".',
    )

    class Meta:
        abstract = True
        ordering = ['nome']

    def __str__(self):
        return self.nome

    def formas_matricula(self):
        return [m for m, ok in (('PIX', self.matricula_pix), ('CARTAO', self.matricula_cartao))
                if ok]

    def parcelas_maximas(self):
        return 1 if not self.matricula_cartao else max(
            1, min(self.max_parcelas or 1, settings.MAX_PARCELAS))

    def clean(self):
        super().clean()
        if not self.formas_matricula():
            raise ValidationError({'matricula_pix': 'Aceite ao menos uma forma de pagamento '
                                                    'para a matrícula.'})
        if not (1 <= (self.max_parcelas or 0) <= settings.MAX_PARCELAS):
            raise ValidationError(
                {'max_parcelas': f'Use de 1 a {settings.MAX_PARCELAS} parcelas.'})

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = _slug_unico(self, self.nome)
        super().save(*args, **kwargs)


class Curso(ProdutoBase):
    professor = models.ForeignKey(
        'cms.MembroEquipe', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='cursos', verbose_name='professor',
    )

    class Meta(ProdutoBase.Meta):
        verbose_name = 'curso'
        verbose_name_plural = 'cursos'


class Formacao(ProdutoBase):
    valor_mensalidade_padrao = models.DecimalField(
        'mensalidade (padrão)', max_digits=10, decimal_places=2, null=True, blank=True,
        help_text='Usada nas turmas que deixarem o valor em branco.',
    )
    mensalidade_pix = models.BooleanField('mensalidade por PIX', default=True)
    mensalidade_boleto = models.BooleanField('mensalidade por boleto', default=True)
    mensalidade_cartao = models.BooleanField(
        'mensalidade no cartão de crédito', default=True, help_text='Sempre à vista.')
    cursos = models.ManyToManyField(
        Curso, through='ModuloFormacao', related_name='formacoes', verbose_name='módulos',
    )

    class Meta(ProdutoBase.Meta):
        verbose_name = 'formação'
        verbose_name_plural = 'formações'

    def formas_mensalidade(self):
        return [m for m, ok in (('PIX', self.mensalidade_pix), ('BOLETO', self.mensalidade_boleto),
                                ('CARTAO', self.mensalidade_cartao)) if ok]

    def clean(self):
        super().clean()
        if not self.formas_mensalidade():
            raise ValidationError({'mensalidade_pix': 'Aceite ao menos uma forma de pagamento '
                                                      'para as mensalidades.'})

    def grade(self):
        """Módulos da grade, na ordem. Inclui cursos despublicados: eles aparecem
        na grade, só sem link para a página própria."""
        return self.modulos.select_related(
            'curso', 'curso__professor')


class ModuloFormacao(models.Model):
    """Um curso como módulo de uma formação, na ordem da grade."""

    formacao = models.ForeignKey(
        Formacao, on_delete=models.CASCADE, related_name='modulos', verbose_name='formação'
    )
    curso = models.ForeignKey(
        Curso, on_delete=models.PROTECT, related_name='modulos_em', verbose_name='curso'
    )
    ordem = models.PositiveIntegerField('ordem', default=1)

    class Meta:
        verbose_name = 'módulo'
        verbose_name_plural = 'módulos (cursos da formação)'
        ordering = ['formacao', 'ordem', 'id']
        constraints = [
            models.UniqueConstraint(fields=['formacao', 'curso'],
                                    name='curso_uma_vez_por_formacao'),
        ]

    def __str__(self):
        return f'{self.formacao} — {self.ordem}. {self.curso}'


class Aula(models.Model):
    curso = models.ForeignKey(
        Curso, on_delete=models.CASCADE, related_name='aulas', verbose_name='curso'
    )
    nome = models.CharField('nome', max_length=200)
    ordem = models.PositiveIntegerField('ordem', default=1)

    class Meta:
        verbose_name = 'aula'
        verbose_name_plural = 'aulas'
        ordering = ['ordem', 'id']

    def __str__(self):
        return self.nome


def meses_de_mensalidade(inicio, fim):
    """Mensalidades de uma turma: uma por mês de aula, sem o 1º mês.

    Ex.: fev/2027 a dez/2027 → 10 (mar a dez); início e fim no mesmo mês → 0.
    """
    return max((fim.year - inicio.year) * 12 + (fim.month - inicio.month), 0)


def somar_meses(dia, meses):
    """Mesmo dia ``meses`` depois; dia 31 vira o último dia do mês, se preciso."""
    total = dia.month - 1 + meses
    ano, mes = dia.year + total // 12, total % 12 + 1
    return date(ano, mes, min(dia.day, calendar.monthrange(ano, mes)[1]))


def vencimento_mensalidade(inicio, numero, dia):
    """Vencimento da mensalidade ``numero`` (1 = 2º mês de aula), no ``dia`` do mês."""
    base = somar_meses(date(inicio.year, inicio.month, 1), numero)
    return base.replace(day=min(dia, calendar.monthrange(base.year, base.month)[1]))


class Turma(models.Model):
    """Oferta de um Curso OU de uma Formação, com datas, vagas e horários."""

    class Status(models.TextChoices):
        RASCUNHO = 'RASCUNHO', 'Rascunho (não aparece no site)'
        PUBLICADA = 'PUBLICADA', 'Publicada'
        FECHADA = 'FECHADA', 'Fechada manualmente'

    curso = models.ForeignKey(
        Curso, on_delete=models.PROTECT, null=True, blank=True,
        related_name='turmas', verbose_name='curso',
    )
    formacao = models.ForeignKey(
        Formacao, on_delete=models.PROTECT, null=True, blank=True,
        related_name='turmas', verbose_name='formação',
    )
    codigo = models.CharField('código', max_length=40, help_text='Ex.: 2027.1')
    status = models.CharField(
        'status', max_length=12, choices=Status.choices, default=Status.RASCUNHO
    )
    valor_matricula = models.DecimalField(
        'taxa de matrícula (R$)', max_digits=10, decimal_places=2, null=True, blank=True,
        help_text='Em branco = valor padrão do curso/formação.',
    )
    valor_mensalidade = models.DecimalField(
        'mensalidade (R$)', max_digits=10, decimal_places=2, null=True, blank=True,
        help_text='Só formação. Em branco = valor padrão da formação.',
    )
    data_inicio = models.DateField('data de início', null=True, blank=True)
    data_fim = models.DateField('data de fim', null=True, blank=True)
    vagas = models.PositiveIntegerField('vagas', null=True, blank=True)
    turmas_modulos = models.ManyToManyField(
        'self', symmetrical=False, blank=True, related_name='turmas_formacao',
        verbose_name='turmas dos módulos',
        help_text='Só formação: as turmas dos cursos (módulos) em que o aluno da formação '
                  'estuda. Ele ocupa uma vaga em cada uma.',
    )

    class Meta:
        verbose_name = 'turma'
        verbose_name_plural = 'turmas'
        ordering = ['-id']
        constraints = [
            models.CheckConstraint(
                name='turma_curso_xor_formacao',
                condition=(
                    models.Q(curso__isnull=False, formacao__isnull=True)
                    | models.Q(curso__isnull=True, formacao__isnull=False)
                ),
            ),
        ]

    def __str__(self):
        return f'{self.produto} — {self.codigo}'

    # ------------------------------------------------------------------ tipo
    @property
    def is_formacao(self):
        return self.formacao_id is not None

    @property
    def produto(self):
        return self.formacao if self.is_formacao else self.curso

    @property
    def inicio(self):
        return self.data_inicio

    @property
    def fim(self):
        return self.data_fim

    # ------------------------------------------------------------- cobrança
    @property
    def valor_matricula_efetivo(self):
        if self.valor_matricula is not None:
            return self.valor_matricula
        return self.produto.valor_matricula_padrao

    @property
    def valor_mensalidade_efetivo(self):
        if not self.is_formacao:
            return None
        if self.valor_mensalidade is not None:
            return self.valor_mensalidade
        return self.formacao.valor_mensalidade_padrao

    @property
    def qtd_mensalidades(self):
        if not (self.is_formacao and self.data_inicio and self.data_fim):
            return 0
        return meses_de_mensalidade(self.data_inicio, self.data_fim)

    def precos_configurados(self):
        """Tem os valores que vai cobrar? Sem isso não vende."""
        if self.valor_matricula_efetivo is None:
            return False
        return not (self.qtd_mensalidades and self.valor_mensalidade_efetivo is None)

    # ----------------------------------------------------------------- vagas
    def vagas_ocupadas(self, agora=None):
        """Vagas ocupadas por matrículas confirmadas ou reservas de pagamento
        ainda válidas (de alunos avulsos e de formações)."""
        from matriculas.models import Vaga
        return Vaga.objects.ocupando(agora).filter(turma=self).count()

    def vagas_proprias(self, agora=None):
        return max((self.vagas or 0) - self.vagas_ocupadas(agora), 0)

    def vagas_disponiveis(self, agora=None):
        """Formação: limitada também pela turma de módulo mais cheia."""
        livres = self.vagas_proprias(agora)
        if self.is_formacao:
            for t in self.turmas_modulos.all():
                livres = min(livres, t.vagas_proprias(agora))
        return livres

    # ------------------------------------------------------- disponibilidade
    def dentro_do_prazo(self, hoje=None):
        """Matrícula aberta até o dia de início."""
        hoje = hoje or timezone.localdate()
        return bool(self.data_inicio) and hoje <= self.data_inicio

    def disponivel(self, agora=None):
        """Pode ser exibida e vendida no site agora?"""
        agora = agora or timezone.now()
        return (
            self.status == self.Status.PUBLICADA
            and self.produto.publicado
            and self.dentro_do_prazo(timezone.localdate(agora))
            and self.precos_configurados()
            and self.vagas_disponiveis(agora) > 0
        )

    # ------------------------------------------------------------- validação
    def clean(self):
        if bool(self.curso_id) == bool(self.formacao_id):
            raise ValidationError('Vincule a turma a exatamente um: Curso OU Formação.')
        erros = {}
        if not self.data_inicio:
            erros['data_inicio'] = 'Obrigatória.'
        if not self.data_fim:
            erros['data_fim'] = 'Obrigatória.'
        if self.vagas is None:
            erros['vagas'] = 'Obrigatório.'
        if erros:
            raise ValidationError(erros)
        if self.data_fim < self.data_inicio:
            raise ValidationError({'data_fim': 'A data de fim não pode ser anterior ao início.'})
        if self.qtd_mensalidades and self.valor_mensalidade_efetivo is None:
            raise ValidationError({'valor_mensalidade': 'Informe a mensalidade (a formação não '
                                                        'tem valor padrão).'})


class HorarioAula(models.Model):
    """Dia e horário em que a turma tem aula (presencial, na sede)."""

    class DiaSemana(models.IntegerChoices):  # inteiro para ordenar seg → dom
        SEG = 1, 'Segunda-feira'
        TER = 2, 'Terça-feira'
        QUA = 3, 'Quarta-feira'
        QUI = 4, 'Quinta-feira'
        SEX = 5, 'Sexta-feira'
        SAB = 6, 'Sábado'
        DOM = 7, 'Domingo'

    turma = models.ForeignKey(
        Turma, on_delete=models.CASCADE, related_name='horarios', verbose_name='turma'
    )
    dia_semana = models.PositiveSmallIntegerField('dia da semana', choices=DiaSemana.choices)
    hora_inicio = models.TimeField('início')
    hora_fim = models.TimeField('fim')

    class Meta:
        verbose_name = 'horário de aula'
        verbose_name_plural = 'horários de aula'
        ordering = ['turma', 'dia_semana', 'hora_inicio']

    def __str__(self):
        return f'{self.get_dia_semana_display()} {self.hora_inicio:%H:%M}–{self.hora_fim:%H:%M}'

    def clean(self):
        if self.hora_inicio and self.hora_fim and self.hora_fim <= self.hora_inicio:
            raise ValidationError({'hora_fim': 'O fim deve ser depois do início.'})


# Proxies: duas telas no Admin, cada uma só com os campos do seu tipo.
class TurmaCursoManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(curso__isnull=False)


class TurmaFormacaoManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(formacao__isnull=False)


class TurmaCurso(Turma):
    objects = TurmaCursoManager()

    class Meta:
        proxy = True
        verbose_name = 'turma de curso'
        verbose_name_plural = 'turmas de curso'


class TurmaFormacao(Turma):
    objects = TurmaFormacaoManager()

    class Meta:
        proxy = True
        verbose_name = 'turma de formação'
        verbose_name_plural = 'turmas de formação'
