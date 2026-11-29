"""Catálogo central de tipos de email.

Cada tipo mapeia para um subject em português e um nome de template. Os
templates HTML e texto ficam em ``notifications/templates/notifications/`` com
os nomes ``<template>.html`` e ``<template>.txt``.
"""


class EmailType:
    MATRICULA_CONFIRMADA = 'MATRICULA_CONFIRMADA'
    MATRICULA_NOVA_REITOR = 'MATRICULA_NOVA_REITOR'
    MENSALIDADE_LEMBRETE = 'MENSALIDADE_LEMBRETE'
    MENSALIDADE_PAGA = 'MENSALIDADE_PAGA'
    MENSALIDADE_VENCIDA_REITOR = 'MENSALIDADE_VENCIDA_REITOR'
    PORTAL_REDEFINIR_SENHA = 'PORTAL_REDEFINIR_SENHA'


# tipo -> (subject, nome do template)
REGISTRY = {
    EmailType.MATRICULA_CONFIRMADA: (
        'Matrícula confirmada', 'matricula_confirmada',
    ),
    EmailType.MATRICULA_NOVA_REITOR: (
        'Nova matrícula confirmada', 'matricula_nova_reitor',
    ),
    EmailType.MENSALIDADE_LEMBRETE: (
        'Sua mensalidade vence em breve', 'mensalidade_lembrete',
    ),
    EmailType.MENSALIDADE_PAGA: (
        'Pagamento da mensalidade recebido', 'mensalidade_paga',
    ),
    EmailType.MENSALIDADE_VENCIDA_REITOR: (
        'Mensalidade em atraso', 'mensalidade_vencida_reitor',
    ),
    EmailType.PORTAL_REDEFINIR_SENHA: (
        'Defina sua senha do portal do aluno', 'portal_redefinir_senha',
    ),
}
