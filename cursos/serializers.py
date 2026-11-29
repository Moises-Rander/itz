"""Serializers públicos do catálogo (somente leitura).

Todo curso/formação publicado aparece; sem turma vigente, vai sem preço e com
``matriculas_abertas = false``.
"""
from decimal import Decimal

from rest_framework import serializers

from cms.models import MembroEquipe

from .models import Curso, Formacao, Turma


class ProfessorSerializer(serializers.ModelSerializer):
    """Professor = membro da equipe."""

    class Meta:
        model = MembroEquipe
        fields = ('id', 'nome', 'titulacao', 'bio', 'foto')


def _professor(curso, context):
    p = curso.professor
    if p is None or not p.is_ativo:
        return None
    return ProfessorSerializer(p, context=context).data


def _preco(turma):
    """Matrícula (com a promoção vigente) + maior parcelamento + mensalidades."""
    from matriculas.services import calcular_preco, opcoes_parcelamento
    p = calcular_preco(turma)
    produto = turma.produto
    maior = opcoes_parcelamento(p['valor_a_vista'], produto.parcelas_maximas())[-1]
    mensalidade = p['mensalidade']
    return {
        'valor_original': str(p['valor_original']),
        'desconto_promocao': str(p['desconto_promocao']),
        'valor_a_vista': str(p['valor_a_vista']),
        'promocao': p['promocao'].nome if p['promocao'] else None,
        'parcelamento': {
            'parcelas': maior['parcelas'],
            'valor_parcela': str(maior['valor_parcela']),
            'valor_total': str(maior['valor_total']),
            'com_juros': maior['com_juros'],
        },
        'formas_pagamento': produto.formas_matricula(),
        'mensalidade': {
            'valor': str(mensalidade['valor']),
            'quantidade': mensalidade['quantidade'],
            'formas': mensalidade['formas'],
        } if mensalidade else None,
    }


class TurmaSerializer(serializers.ModelSerializer):
    """Turma disponível, com horários e preço."""

    inicio = serializers.DateField(read_only=True)
    fim = serializers.DateField(read_only=True)
    vagas_disponiveis = serializers.SerializerMethodField()
    preco = serializers.SerializerMethodField()
    horarios = serializers.SerializerMethodField()

    class Meta:
        model = Turma
        fields = ('id', 'codigo', 'inicio', 'fim', 'vagas_disponiveis', 'preco', 'horarios')

    def get_vagas_disponiveis(self, obj):
        return obj.vagas_disponiveis()

    def get_preco(self, obj):
        return _preco(obj)

    def get_horarios(self, obj):
        return [
            {
                'dia': h.get_dia_semana_display(),
                'inicio': h.hora_inicio.strftime('%H:%M'),
                'fim': h.hora_fim.strftime('%H:%M'),
            }
            for h in obj.horarios.all()
        ]


def turmas_disponiveis(produto):
    turmas = produto.turmas.filter(status=Turma.Status.PUBLICADA).prefetch_related(
        'horarios', 'turmas_modulos'
    )
    return sorted((t for t in turmas if t.disponivel()), key=lambda t: t.inicio)


def _imagem(produto, request):
    url = produto.imagem.url if produto.imagem else None
    return request.build_absolute_uri(url) if url and request else url


class CatalogoItemSerializer(serializers.Serializer):
    """Card da vitrine — curso ou formação publicado, com ou sem turma aberta."""

    def to_representation(self, item):
        produto, turmas = item
        formacao = isinstance(produto, Formacao)
        proxima = turmas[0] if turmas else None
        mais_barata = min(turmas, key=lambda t: Decimal(_preco(t)['valor_a_vista'])) \
            if turmas else None
        return {
            'tipo': 'formacao' if formacao else 'curso',
            'slug': produto.slug,
            'nome': produto.nome,
            'resumo': produto.resumo,
            'imagem': _imagem(produto, self.context.get('request')),
            'carga_horaria': produto.carga_horaria,
            'qtd_modulos': produto.grade().count() if formacao else None,
            'matriculas_abertas': bool(turmas),
            'proxima_turma': {'id': proxima.pk, 'codigo': proxima.codigo,
                              'inicio': proxima.inicio} if proxima else None,
            'qtd_turmas': len(turmas),
            'preco': _preco(mais_barata) if mais_barata else None,
        }


def _aulas(curso):
    return [{'ordem': a.ordem, 'nome': a.nome} for a in curso.aulas.all()]


class CursoDetalheSerializer(serializers.ModelSerializer):
    aulas = serializers.SerializerMethodField()
    turmas = serializers.SerializerMethodField()
    professor = serializers.SerializerMethodField()
    formacoes = serializers.SerializerMethodField()

    class Meta:
        model = Curso
        fields = (
            'slug', 'nome', 'resumo', 'descricao', 'carga_horaria', 'imagem', 'aulas', 'turmas',
            'professor', 'formacoes',
        )

    def get_aulas(self, obj):
        return _aulas(obj)

    def get_turmas(self, obj):
        return TurmaSerializer(turmas_disponiveis(obj), many=True, context=self.context).data

    def get_professor(self, obj):
        return _professor(obj, self.context)

    def get_formacoes(self, obj):
        """Formações publicadas de que este curso é módulo."""
        return [{'nome': f.nome, 'slug': f.slug}
                for f in obj.formacoes.filter(publicado=True).distinct()]


class FormacaoDetalheSerializer(serializers.ModelSerializer):
    modulos = serializers.SerializerMethodField()
    turmas = serializers.SerializerMethodField()
    professores = serializers.SerializerMethodField()

    class Meta:
        model = Formacao
        fields = (
            'slug', 'nome', 'resumo', 'descricao', 'carga_horaria', 'imagem',
            'modulos', 'turmas', 'professores',
        )

    def _modulos(self, obj):
        if not hasattr(self, '_cache_modulos'):
            self._cache_modulos = list(obj.grade().prefetch_related('curso__aulas'))
        return self._cache_modulos

    def get_modulos(self, obj):
        return [
            {
                'ordem': i,
                'nome': m.curso.nome,
                # Despublicado: sem página no site, então sem link.
                'slug': m.curso.slug if m.curso.publicado else None,
                'carga_horaria': m.curso.carga_horaria,
                'professor': m.curso.professor.nome if m.curso.professor else None,
                'aulas': _aulas(m.curso),
            }
            for i, m in enumerate(self._modulos(obj), start=1)
        ]

    def get_professores(self, obj):
        """Professores dos módulos, sem repetir, na ordem da grade."""
        vistos, saida = set(), []
        for m in self._modulos(obj):
            p = _professor(m.curso, self.context)
            if p and p['id'] not in vistos:
                vistos.add(p['id'])
                saida.append(p)
        return saida

    def get_turmas(self, obj):
        return TurmaSerializer(turmas_disponiveis(obj), many=True, context=self.context).data


class TurmaCheckoutSerializer(TurmaSerializer):
    """Turma vista no checkout: inclui o produto ao qual pertence."""

    produto = serializers.SerializerMethodField()

    class Meta(TurmaSerializer.Meta):
        fields = TurmaSerializer.Meta.fields + ('produto',)

    def get_produto(self, obj):
        p = obj.produto
        return {
            'tipo': 'formacao' if obj.is_formacao else 'curso',
            'slug': p.slug, 'nome': p.nome, 'carga_horaria': p.carga_horaria,
        }
