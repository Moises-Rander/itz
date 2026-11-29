from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

import hmac

from django.conf import settings
from rest_framework.exceptions import ValidationError

from cursos.models import Turma

from .models import Aluno, Matricula
from .portal_auth import AlunoAuthentication, entrar
from .serializers import CheckoutSerializer, MatriculaStatusSerializer, SimularPrecoSerializer
from .services import (
    PagamentoIndisponivel,
    atualizar_status,
    calcular_preco,
    iniciar_matricula,
    opcoes_parcelamento,
    preparar_aluno,
    processar_webhook,
    resolver_cupom,
    rotina_diaria,
    validar_forma_matricula,
    webhook_autentico,
)


def ip_cliente(request):
    """IP do aluno (exigido pelo Asaas). Mesma regra do limitador de tentativas:
    respeita ``NUM_PROXIES``, então um X-Forwarded-For forjado não engana."""
    return ScopedRateThrottle().get_ident(request)


class SimularPrecoView(APIView):
    """Preço final e opções de parcelamento (com cupom, se informado)."""

    permission_classes = (AllowAny,)
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = 'simular'

    def post(self, request):
        s = SimularPrecoSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        turma = Turma.objects.filter(pk=s.validated_data['turma']).first()
        if turma is None or not turma.disponivel():
            raise NotFound('Turma indisponível.')
        cupom = resolver_cupom(s.validated_data['codigo_cupom'], turma)
        p = calcular_preco(turma, cupom)
        return Response({
            'valor_original': p['valor_original'],
            'desconto_promocao': p['desconto_promocao'],
            'promocao': p['promocao'].nome if p['promocao'] else None,
            'desconto_cupom': p['desconto_cupom'],
            'cupom': cupom.codigo if cupom else None,
            'valor_a_vista': p['valor_a_vista'],
            'parcelamento': opcoes_parcelamento(
                p['valor_a_vista'], turma.produto.parcelas_maximas()),
            'formas_pagamento': turma.produto.formas_matricula(),
            'mensalidade': p['mensalidade'],
        })


class CheckoutView(APIView):
    """Inicia a matrícula e o pagamento (PIX ou cartão).

    Aluno novo cria a senha aqui e já sai logado no portal; quem já tem
    cadastro precisa estar logado.
    """

    authentication_classes = (AlunoAuthentication,)
    permission_classes = (AllowAny,)
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = 'checkout'  # freia testes de cartão em massa

    def post(self, request):
        logado = request.user if isinstance(request.user, Aluno) else None
        s = CheckoutSerializer(data=request.data, context={'aluno': logado})
        s.is_valid(raise_exception=True)
        d = s.validated_data
        # Valida turma e cupom antes de criar o cadastro do aluno.
        turma = Turma.objects.filter(pk=d['turma']).first()
        if turma is None:
            raise NotFound('Turma não encontrada.')
        if not turma.disponivel():
            raise ValidationError({'turma': 'Esta turma não está mais disponível para matrícula.'})
        cupom = resolver_cupom(d['codigo_cupom'], turma)
        validar_forma_matricula(turma, d['metodo'], d['parcelas'],
                                calcular_preco(turma, cupom)['valor_a_vista'])
        aluno = preparar_aluno(
            dados=dict(d.get('aluno') or {}), senha=d.get('senha'), aluno_logado=logado)
        if logado is None:
            entrar(request, aluno)
        try:
            matricula = iniciar_matricula(
                turma_id=d['turma'], aluno=aluno, metodo=d['metodo'],
                parcelas=d['parcelas'], codigo_cupom=d['codigo_cupom'],
                cartao=d.get('cartao'), endereco=d.get('endereco'), ip=ip_cliente(request),
            )
        except Turma.DoesNotExist:
            raise NotFound('Turma não encontrada.') from None
        except PagamentoIndisponivel:
            return Response(
                {'detail': 'O sistema de pagamento não respondeu. Nenhum valor foi cobrado; '
                           'tente novamente em instantes.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(MatriculaStatusSerializer(matricula).data, status=status.HTTP_201_CREATED)


class MatriculaStatusView(APIView):
    """Consultado pela página enquanto o PIX não é pago."""

    permission_classes = (AllowAny,)

    def get(self, request, token):
        matricula = get_object_or_404(
            Matricula.objects.select_related('turma', 'aluno'), token=token
        )
        return Response(MatriculaStatusSerializer(atualizar_status(matricula)).data)


class AsaasWebhookView(APIView):
    permission_classes = (AllowAny,)

    def post(self, request):
        if not webhook_autentico(request.headers):
            raise PermissionDenied('Webhook não autenticado.')
        return Response(processar_webhook(request.data))


class RotinaDiariaView(APIView):
    """Disparada uma vez por dia pelo agendador (Cloud Scheduler): lembretes de
    vencimento, mensalidades em atraso e cobranças que faltaram no Asaas."""

    permission_classes = (AllowAny,)

    def post(self, request):
        esperado = settings.TAREFAS_TOKEN
        recebido = request.headers.get('Authorization', '').removeprefix('Bearer ').strip()
        if not esperado or not hmac.compare_digest(recebido, esperado):
            raise PermissionDenied('Token inválido.')
        return Response(rotina_diaria())
