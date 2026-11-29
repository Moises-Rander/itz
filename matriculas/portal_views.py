"""API do portal do aluno: acesso, dados, matrículas e mensalidades."""
from django.conf import settings
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import ensure_csrf_cookie
from django.utils.decorators import method_decorator
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from notifications.emails import EmailType
from notifications.services import enviar_notificacao

from .models import Aluno, Matricula, Mensalidade
from .portal_auth import (
    AlunoAuthentication,
    IsAluno,
    aluno_do_token,
    entrar,
    link_redefinir_senha,
    renovar_hash,
    sair,
)
from .serializers import (
    EsqueciSenhaSerializer,
    LoginSerializer,
    MatriculaPortalSerializer,
    MensalidadeSerializer,
    PagarCartaoSerializer,
    PerfilSerializer,
    RedefinirSenhaSerializer,
    TrocarSenhaSerializer,
)
from .services import (
    CartaoRecusado,
    PagamentoIndisponivel,
    atualizar_mensalidade,
    boleto_da_mensalidade,
    formas_mensalidade,
    pagar_mensalidade_cartao,
    pix_da_mensalidade,
)

INDISPONIVEL = ('O sistema de pagamento não respondeu. Nenhum valor foi cobrado; '
                'tente novamente em instantes.')


class PortalView(APIView):
    """Base: só o aluno logado."""

    authentication_classes = (AlunoAuthentication,)
    permission_classes = (IsAluno,)


class PublicaView(APIView):
    authentication_classes = (AlunoAuthentication,)
    permission_classes = (AllowAny,)


# ------------------------------------------------------------------ acesso


@method_decorator(ensure_csrf_cookie, name='get')
class CsrfView(PublicaView):
    """Entrega o token CSRF ao front-end (que fica em outro subdomínio e não lê o cookie)."""

    authentication_classes = ()

    def get(self, request):
        return Response({'csrf': get_token(request)})


class SessaoView(PublicaView):
    def get(self, request):
        aluno = request.user if isinstance(request.user, Aluno) else None
        return Response({'aluno': PerfilSerializer(aluno).data if aluno else None})


class EntrarView(PublicaView):
    authentication_classes = ()
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = 'portal_login'

    def post(self, request):
        s = LoginSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        aluno = Aluno.objects.filter(cpf=s.validated_data['cpf']).first()
        if aluno is None or not aluno.conferir_senha(s.validated_data['senha']):
            raise ValidationError({'detail': 'CPF ou senha incorretos.'})
        entrar(request, aluno)
        return Response({'aluno': PerfilSerializer(aluno).data})


class SairView(PublicaView):
    def post(self, request):
        sair(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class EsqueciSenhaView(PublicaView):
    """Manda o link de (re)definição para o email do cadastro. Responde igual
    exista ou não o CPF."""

    authentication_classes = ()
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = 'portal_senha'

    def post(self, request):
        s = EsqueciSenhaSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        aluno = Aluno.objects.filter(cpf=s.validated_data['cpf']).first()
        if aluno is not None:
            enviar_notificacao(EmailType.PORTAL_REDEFINIR_SENHA, aluno.email, {
                'nome': aluno.nome,
                'link': link_redefinir_senha(aluno),
                'validade_dias': max(settings.PASSWORD_RESET_TIMEOUT // 86400, 1),
            })
        return Response({'detail': 'Se o CPF estiver cadastrado, enviamos um link para o '
                                   'email do cadastro.'})


class RedefinirSenhaView(PublicaView):
    authentication_classes = ()
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = 'portal_senha'

    def post(self, request):
        s = RedefinirSenhaSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        aluno = aluno_do_token(d['uid'], d['token'])
        if aluno is None:
            raise ValidationError({'detail': 'Link inválido ou expirado. Peça um novo.'})
        aluno.definir_senha(d['senha'])
        aluno.save(update_fields=['senha'])
        entrar(request, aluno)
        return Response({'aluno': PerfilSerializer(aluno).data})


# ------------------------------------------------------------------- dados


class PerfilView(PortalView):
    def get(self, request):
        return Response(PerfilSerializer(request.user).data)

    def patch(self, request):
        s = PerfilSerializer(request.user, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data)


class TrocarSenhaView(PortalView):
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = 'portal_login'

    def post(self, request):
        s = TrocarSenhaSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        aluno = request.user
        if not aluno.conferir_senha(s.validated_data['senha_atual']):
            raise ValidationError({'senha_atual': 'Senha atual incorreta.'})
        aluno.definir_senha(s.validated_data['nova_senha'])
        aluno.save(update_fields=['senha'])
        renovar_hash(request, aluno)  # as outras sessões caem; esta continua
        return Response(status=status.HTTP_204_NO_CONTENT)


class MatriculasView(PortalView):
    """Histórico: confirmadas, canceladas e as que aguardam pagamento."""

    def get(self, request):
        qs = (request.user.matriculas
              .filter(status__in=(Matricula.Status.CONFIRMADA, Matricula.Status.CANCELADA,
                                  Matricula.Status.PENDENTE))
              .select_related('turma__curso', 'turma__formacao')
              .prefetch_related('mensalidades'))
        matriculas = [m for m in qs if m.status != Matricula.Status.PENDENTE or m.reserva_ativa()]
        return Response(MatriculaPortalSerializer(matriculas, many=True).data)


# ------------------------------------------------------------- mensalidades


def _mensalidades_do(aluno):
    return (Mensalidade.objects
            .filter(matricula__aluno=aluno)
            .exclude(status=Mensalidade.Status.CANCELADA)
            .select_related('matricula__turma__curso', 'matricula__turma__formacao'))


def _detalhe(mens):
    dados = MensalidadeSerializer(mens).data
    dados['pagamento'] = {
        'formas': formas_mensalidade(mens),
        'fatura_url': mens.fatura_url or None,
        'boleto_url': mens.boleto_url or None,
        'linha_digitavel': mens.linha_digitavel or None,
        'pix': ({'qrcode': mens.pix_qrcode, 'copia_cola': mens.pix_copia_cola}
                if mens.pix_copia_cola else None),
    } if mens.em_aberto else None
    return dados


class MensalidadesView(PortalView):
    def get(self, request):
        qs = _mensalidades_do(request.user).order_by('vencimento', 'numero')
        return Response(MensalidadeSerializer(qs, many=True).data)


class MensalidadeView(PortalView):
    def get(self, request, pk):
        mens = get_object_or_404(_mensalidades_do(request.user), pk=pk)
        return Response(_detalhe(atualizar_mensalidade(mens)))


class _PagamentoView(PortalView):
    def _mensalidade(self, request, pk):
        return get_object_or_404(_mensalidades_do(request.user), pk=pk)

    def _indisponivel(self):
        return Response({'detail': INDISPONIVEL}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class MensalidadePixView(_PagamentoView):
    def post(self, request, pk):
        try:
            return Response(_detalhe(pix_da_mensalidade(self._mensalidade(request, pk))))
        except PagamentoIndisponivel:
            return self._indisponivel()


class MensalidadeBoletoView(_PagamentoView):
    def post(self, request, pk):
        try:
            return Response(_detalhe(boleto_da_mensalidade(self._mensalidade(request, pk))))
        except PagamentoIndisponivel:
            return self._indisponivel()


class MensalidadeCartaoView(_PagamentoView):
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = 'checkout'  # mesmo freio do checkout contra testes de cartão

    def post(self, request, pk):
        mens = self._mensalidade(request, pk)
        s = PagarCartaoSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            mens = pagar_mensalidade_cartao(mens, **s.validated_data)
        except CartaoRecusado as exc:
            raise ValidationError({'cartao': str(exc)}) from None
        except PagamentoIndisponivel:
            return self._indisponivel()
        return Response(_detalhe(mens))
