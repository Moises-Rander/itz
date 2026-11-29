from django.urls import path

from . import portal_views as portal
from .views import (
    AsaasWebhookView,
    CheckoutView,
    MatriculaStatusView,
    RotinaDiariaView,
    SimularPrecoView,
)

app_name = 'matriculas'

urlpatterns = [
    path('checkout/preco/', SimularPrecoView.as_view(), name='preco'),
    path('checkout/', CheckoutView.as_view(), name='checkout'),
    path('matriculas/<str:token>/', MatriculaStatusView.as_view(), name='status'),
    path('webhooks/asaas/', AsaasWebhookView.as_view(), name='webhook-asaas'),
    path('tarefas/rotina-diaria/', RotinaDiariaView.as_view(), name='rotina-diaria'),

    # Portal do aluno
    path('portal/csrf/', portal.CsrfView.as_view(), name='portal-csrf'),
    path('portal/sessao/', portal.SessaoView.as_view(), name='portal-sessao'),
    path('portal/entrar/', portal.EntrarView.as_view(), name='portal-entrar'),
    path('portal/sair/', portal.SairView.as_view(), name='portal-sair'),
    path('portal/esqueci-senha/', portal.EsqueciSenhaView.as_view(), name='portal-esqueci'),
    path('portal/redefinir-senha/', portal.RedefinirSenhaView.as_view(), name='portal-redefinir'),
    path('portal/perfil/', portal.PerfilView.as_view(), name='portal-perfil'),
    path('portal/senha/', portal.TrocarSenhaView.as_view(), name='portal-senha'),
    path('portal/matriculas/', portal.MatriculasView.as_view(), name='portal-matriculas'),
    path('portal/mensalidades/', portal.MensalidadesView.as_view(), name='portal-mensalidades'),
    path('portal/mensalidades/<int:pk>/', portal.MensalidadeView.as_view(),
         name='portal-mensalidade'),
    path('portal/mensalidades/<int:pk>/pix/', portal.MensalidadePixView.as_view(),
         name='portal-mensalidade-pix'),
    path('portal/mensalidades/<int:pk>/boleto/', portal.MensalidadeBoletoView.as_view(),
         name='portal-mensalidade-boleto'),
    path('portal/mensalidades/<int:pk>/cartao/', portal.MensalidadeCartaoView.as_view(),
         name='portal-mensalidade-cartao'),
]
