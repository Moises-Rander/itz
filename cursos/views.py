from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from cms.models import MembroEquipe

from .models import Curso, Formacao, Turma
from .serializers import (
    CatalogoItemSerializer,
    CursoDetalheSerializer,
    FormacaoDetalheSerializer,
    ProfessorSerializer,
    TurmaCheckoutSerializer,
    turmas_disponiveis,
)


class CatalogoView(APIView):
    """Vitrine: todos os cursos e formações publicados; os com matrícula aberta
    (turma vigente) vêm primeiro.

    ``?tipo=curso`` ou ``?tipo=formacao`` filtra; ``?q=`` busca pelo nome.
    """

    permission_classes = (AllowAny,)

    def get(self, request):
        tipo = request.query_params.get('tipo')
        busca = (request.query_params.get('q') or '').strip()
        modelos = {'curso': [Curso], 'formacao': [Formacao]}.get(tipo, [Formacao, Curso])
        itens = []
        for modelo in modelos:
            qs = modelo.objects.filter(publicado=True)
            if busca:
                qs = qs.filter(nome__icontains=busca)
            grupo = [(produto, turmas_disponiveis(produto)) for produto in qs]
            grupo.sort(key=lambda par: (not par[1], par[0].nome.lower()))
            itens += grupo
        return Response(CatalogoItemSerializer(itens, many=True, context={'request': request}).data)


class CursoDetalheView(RetrieveAPIView):
    permission_classes = (AllowAny,)
    serializer_class = CursoDetalheSerializer
    lookup_field = 'slug'
    queryset = Curso.objects.filter(publicado=True)


class FormacaoDetalheView(RetrieveAPIView):
    permission_classes = (AllowAny,)
    serializer_class = FormacaoDetalheSerializer
    lookup_field = 'slug'
    queryset = Formacao.objects.filter(publicado=True)


class TurmaCheckoutView(APIView):
    """Turma para a página de checkout — 404 se não estiver disponível."""

    permission_classes = (AllowAny,)

    def get(self, request, pk):
        turma = get_object_or_404(Turma.objects.select_related('curso', 'formacao'), pk=pk)
        if not turma.disponivel():
            raise Http404('Turma indisponível.')
        return Response(TurmaCheckoutSerializer(turma, context={'request': request}).data)


class ProfessorListView(ListAPIView):
    """Professores (membros da equipe ativos que dão algum curso, ou destacados na
    home); ``?home=1`` traz só os destacados na home."""

    permission_classes = (AllowAny,)
    serializer_class = ProfessorSerializer

    def get_queryset(self):
        from django.db.models import Q
        qs = MembroEquipe.objects.filter(is_ativo=True).filter(
            Q(exibir_na_home=True) | Q(cursos__isnull=False)).distinct()
        if self.request.query_params.get('home'):
            qs = qs.filter(exibir_na_home=True)
        return qs
