"""Acesso do aluno ao portal: sessão do Django (cookie HttpOnly) + CSRF.

O aluno não é um ``accounts.User`` (esses são da equipe, no Admin). A sessão
guarda o id do aluno e um hash derivado da senha: trocar a senha derruba as
outras sessões abertas.
"""
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.utils.crypto import constant_time_compare, salted_hmac
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import BasePermission

from .models import Aluno

SESSAO_ALUNO = 'portal_aluno_id'
SESSAO_HASH = 'portal_aluno_hash'


def _hash_sessao(aluno):
    return salted_hmac('portal-aluno-sessao', aluno.senha).hexdigest()


def entrar(request, aluno):
    """Loga o aluno nesta sessão (troca a chave da sessão contra fixação)."""
    from django.utils import timezone
    request.session.cycle_key()
    request.session[SESSAO_ALUNO] = aluno.pk
    request.session[SESSAO_HASH] = _hash_sessao(aluno)
    Aluno.objects.filter(pk=aluno.pk).update(ultimo_acesso=timezone.now())


def sair(request):
    """Desloga só o aluno (não derruba uma sessão do Admin no mesmo navegador)."""
    request.session.pop(SESSAO_ALUNO, None)
    request.session.pop(SESSAO_HASH, None)
    request.session.cycle_key()


def renovar_hash(request, aluno):
    """Depois de trocar a senha, mantém ESTA sessão válida."""
    request.session[SESSAO_HASH] = _hash_sessao(aluno)


def aluno_da_sessao(request):
    session = getattr(request, 'session', None)
    if session is None:
        return None
    aluno_id = session.get(SESSAO_ALUNO)
    if not aluno_id:
        return None
    aluno = Aluno.objects.filter(pk=aluno_id).first()
    if aluno is None or not constant_time_compare(
            session.get(SESSAO_HASH, ''), _hash_sessao(aluno)):
        return None
    return aluno


class AlunoAuthentication(SessionAuthentication):
    """``request.user`` = Aluno logado. Exige CSRF em métodos que alteram dados."""

    def authenticate(self, request):
        aluno = aluno_da_sessao(request._request)
        if aluno is None:
            return None
        self.enforce_csrf(request)
        return (aluno, None)


class IsAluno(BasePermission):
    message = 'Entre no portal do aluno para continuar.'

    def has_permission(self, request, view):
        return isinstance(request.user, Aluno)


# --------------------------------------------------------- redefinir senha


class _GeradorToken(PasswordResetTokenGenerator):
    """Token de uso único: invalida quando a senha muda ou após o login."""

    key_salt = 'itz.portal.redefinir-senha'

    def _make_hash_value(self, aluno, timestamp):
        acesso = aluno.ultimo_acesso.replace(microsecond=0, tzinfo=None) if aluno.ultimo_acesso else ''
        return f'{aluno.pk}{aluno.senha}{acesso}{timestamp}{aluno.email}'


gerador_token = _GeradorToken()


def link_redefinir_senha(aluno):
    from .services import portal_url
    uid = urlsafe_base64_encode(force_bytes(aluno.pk))
    return portal_url(f'/redefinir-senha?u={uid}&t={gerador_token.make_token(aluno)}')


def aluno_do_token(uid, token):
    try:
        pk = int(urlsafe_base64_decode(uid).decode())
    except (TypeError, ValueError, OverflowError, UnicodeDecodeError):
        return None
    aluno = Aluno.objects.filter(pk=pk).first()
    if aluno is None or not gerador_token.check_token(aluno, token or ''):
        return None
    return aluno
