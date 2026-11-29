from django import forms
from django.contrib import admin, messages
from django.utils.html import format_html_join

from .models import (
    Aula,
    Curso,
    Formacao,
    HorarioAula,
    ModuloFormacao,
    Turma,
    TurmaCurso,
    TurmaFormacao,
)

DADOS_PRODUTO = ('nome', 'slug', 'resumo', 'descricao', 'carga_horaria', 'imagem', 'publicado')


class AulaInline(admin.TabularInline):
    model = Aula
    extra = 1
    fields = ('ordem', 'nome')


class TurmasDoProdutoMixin:
    @admin.display(description='matrícula aberta?', boolean=True)
    def matricula_aberta(self, obj):
        return any(t.disponivel() for t in obj.turmas.filter(status=Turma.Status.PUBLICADA))


@admin.register(Curso)
class CursoAdmin(TurmasDoProdutoMixin, admin.ModelAdmin):
    list_display = ('nome', 'professor', 'qtd_aulas', 'valor_matricula_padrao', 'publicado',
                    'matricula_aberta')
    list_filter = ('publicado', 'professor', 'formacoes')
    list_editable = ('publicado',)
    search_fields = ('nome', 'resumo', 'descricao')
    prepopulated_fields = {'slug': ('nome',)}
    autocomplete_fields = ('professor',)
    readonly_fields = ('formacoes_col',)
    inlines = (AulaInline,)
    fieldsets = (
        (None, {'fields': DADOS_PRODUTO + ('professor', 'formacoes_col')}),
        ('Pagamento', {'fields': ('valor_matricula_padrao', ('matricula_pix', 'matricula_cartao'),
                                  'max_parcelas')}),
    )

    @admin.display(description='aulas')
    def qtd_aulas(self, obj):
        return obj.aulas.count()

    @admin.display(description='módulo das formações')
    def formacoes_col(self, obj):
        nomes = [f.nome for f in obj.formacoes.all()] if obj.pk else []
        return ', '.join(nomes) or '—'


class ModuloInline(admin.TabularInline):
    model = ModuloFormacao
    extra = 1
    fields = ('ordem', 'curso')
    autocomplete_fields = ('curso',)
    verbose_name = 'módulo'
    verbose_name_plural = 'módulos (cursos da formação, em ordem)'


@admin.register(Formacao)
class FormacaoAdmin(TurmasDoProdutoMixin, admin.ModelAdmin):
    list_display = ('nome', 'qtd_modulos', 'valor_matricula_padrao', 'valor_mensalidade_padrao',
                    'publicado', 'matricula_aberta')
    list_filter = ('publicado',)
    list_editable = ('publicado',)
    search_fields = ('nome', 'resumo', 'descricao')
    prepopulated_fields = {'slug': ('nome',)}
    inlines = (ModuloInline,)
    fieldsets = (
        (None, {'fields': DADOS_PRODUTO}),
        ('Pagamento', {
            'description': 'Padrão das turmas desta formação (cada turma pode ter o seu). '
                           'Mensalidades: uma por mês de aula, a partir do 2º mês.',
            'fields': ('valor_matricula_padrao', ('matricula_pix', 'matricula_cartao'),
                       'max_parcelas', 'valor_mensalidade_padrao',
                       ('mensalidade_pix', 'mensalidade_boleto', 'mensalidade_cartao')),
        }),
    )

    @admin.display(description='módulos')
    def qtd_modulos(self, obj):
        return obj.modulos.count()


# ---------------------------------------------------------------- Turmas


class HorarioAulaInline(admin.TabularInline):
    model = HorarioAula
    extra = 1


class TurmaAdminBase(admin.ModelAdmin):
    """Telas de turma de curso e de formação."""

    produto = None  # 'curso' ou 'formacao'
    inlines = (HorarioAulaInline,)

    def get_list_display(self, request):
        return (self.produto, 'codigo', 'status', 'data_inicio', 'data_fim', 'valores_col',
                'vagas', 'vagas_col', 'no_site')

    def get_list_filter(self, request):
        return ('status', self.produto)

    def get_search_fields(self, request):
        return ('codigo', f'{self.produto}__nome')

    def get_autocomplete_fields(self, request):
        return (self.produto,)

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        for campo in (self.produto, 'data_inicio', 'data_fim', 'vagas'):
            form.base_fields[campo].required = True
        return form

    @admin.display(description='vagas livres')
    def vagas_col(self, obj):
        return obj.vagas_disponiveis()

    @admin.display(description='matrícula aberta?', boolean=True)
    def no_site(self, obj):
        return obj.disponivel()

    @admin.display(description='valores')
    def valores_col(self, obj):
        partes = [f'Matr. R$ {obj.valor_matricula_efetivo}']
        if obj.qtd_mensalidades:
            partes.append(f'{obj.qtd_mensalidades}× R$ {obj.valor_mensalidade_efetivo or "—"}')
        return ' + '.join(partes)


@admin.register(TurmaCurso)
class TurmaCursoAdmin(TurmaAdminBase):
    produto = 'curso'
    readonly_fields = ('formacoes_col',)
    fieldsets = (
        (None, {'fields': ('curso', 'codigo', 'status', ('data_inicio', 'data_fim'), 'vagas',
                           'formacoes_col')}),
        ('Valores', {'fields': ('valor_matricula',)}),
    )

    @admin.display(description='também é módulo das turmas')
    def formacoes_col(self, obj):
        turmas = list(obj.turmas_formacao.all()) if obj and obj.pk else []
        if not turmas:
            return 'Nenhuma (vincule na turma da formação).'
        return format_html_join(', ', '{}', ((str(t),) for t in turmas))


class TurmaFormacaoForm(forms.ModelForm):
    class Meta:
        model = TurmaFormacao
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        campo = self.fields.get('turmas_modulos')
        if campo is not None:
            qs = Turma.objects.filter(curso__isnull=False).select_related('curso')
            formacao = getattr(self.instance, 'formacao', None) if self.instance.pk else None
            if formacao is not None:
                qs = qs.filter(curso__in=formacao.cursos.all())
            campo.queryset = qs.order_by('data_inicio', 'curso__nome')

    def clean(self):
        dados = super().clean()
        formacao, turmas = dados.get('formacao'), dados.get('turmas_modulos')
        if formacao and turmas:
            cursos = set(formacao.cursos.values_list('pk', flat=True))
            fora = [str(t) for t in turmas if t.curso_id not in cursos]
            if fora:
                self.add_error('turmas_modulos', 'Não são módulos desta formação: '
                               + ', '.join(fora))
        return dados


@admin.register(TurmaFormacao)
class TurmaFormacaoAdmin(TurmaAdminBase):
    produto = 'formacao'
    form = TurmaFormacaoForm
    filter_horizontal = ('turmas_modulos',)
    readonly_fields = ('mensalidades_col',)
    fieldsets = (
        (None, {'fields': ('formacao', 'codigo', 'status', ('data_inicio', 'data_fim'), 'vagas')}),
        ('Valores', {
            'description': 'Em branco = valor padrão da formação. Mensalidades: uma por mês de '
                           'aula a partir do 2º mês, vencendo no dia configurado em '
                           '"Configuração de pagamento".',
            'fields': ('valor_matricula', 'valor_mensalidade', 'mensalidades_col'),
        }),
        ('Módulos', {
            'description': 'Turmas dos cursos desta formação. O aluno da formação ocupa uma vaga '
                           'em cada; se alguma lotar, a formação deixa de aceitar matrícula. '
                           'Salve a formação escolhida antes para ver só os cursos dela.',
            'fields': ('turmas_modulos',),
        }),
    )

    @admin.display(description='mensalidades')
    def mensalidades_col(self, obj):
        if obj is None or not obj.pk:
            return 'Calculadas pelas datas ao salvar.'
        valor = obj.valor_mensalidade_efetivo
        return f'{obj.qtd_mensalidades} × R$ {valor}' if valor is not None else \
            f'{obj.qtd_mensalidades} (informe o valor)'

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        # Turmas de módulo incluídas/removidas: acerta as vagas de quem já se matriculou.
        from matriculas.services import sincronizar_vagas_formacao
        lotadas = sincronizar_vagas_formacao(form.instance)
        for t in lotadas:
            self.message_user(request, f'Atenção: a turma {t} passou do limite de vagas com os '
                                       'alunos desta formação.', level=messages.WARNING)
