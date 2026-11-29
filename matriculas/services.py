"""Regras da matrícula: preço, parcelamento, reserva de vaga, pagamento,
confirmação e mensalidades.

Princípios:
- A vaga é reservada numa transação curta (com lock nas turmas) e a chamada ao
  Asaas acontece fora dela, para não segurar o lock durante a rede.
- Confirmar é idempotente: webhook do Asaas e consulta da página podem chegar
  em qualquer ordem, quantas vezes for.
- Expiração é preguiçosa: reserva vencida simplesmente deixa de ocupar vaga;
  o status vira EXPIRADA na próxima vez que alguém olha a matrícula.
- Mensalidades: geradas na confirmação, cada uma com sua cobrança no Asaas.
  Pagamento e atraso chegam pelo webhook; a rotina diária (lembretes, atrasos
  e cobranças que faltaram) cobre o que o webhook não cobre.
"""
import logging
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from cursos.models import Turma, vencimento_mensalidade
from notifications.emails import EmailType
from notifications.services import enviar_notificacao

from .asaas import METODO_ASAAS, AsaasError, get_asaas_client
from .models import (
    Aluno,
    ConfiguracaoPagamento,
    Cupom,
    Matricula,
    Mensalidade,
    Promocao,
    TaxaParcelamento,
    Vaga,
)

logger = logging.getLogger(__name__)
ZERO = Decimal('0.00')
CENTAVO = Decimal('0.01')


class PagamentoIndisponivel(Exception):
    """O Asaas não respondeu; a reserva foi desfeita e o aluno pode tentar de novo."""


# ---------------------------------------------------------------------------
# Preço
# ---------------------------------------------------------------------------


def promocao_vigente(turma, hoje=None):
    """Promoção ativa que se aplica à turma; a mais específica vence."""
    hoje = hoje or timezone.localdate()
    candidatas = [
        p for p in Promocao.objects.filter(
            is_ativa=True, data_inicio__lte=hoje, data_fim__gte=hoje
        )
        if p.aplica_a(turma)
    ]
    return max(candidatas, key=lambda p: (p.especificidade, p.pk), default=None)


def resolver_cupom(codigo, turma):
    if not codigo:
        return None
    cupom = Cupom.objects.filter(codigo__iexact=codigo.strip()).first()
    if cupom is None or not cupom.esta_valido(turma):
        raise ValidationError({'codigo_cupom': 'Cupom inválido, expirado ou esgotado.'})
    return cupom


def calcular_preco(turma, cupom=None, hoje=None):
    """O checkout cobra a taxa de matrícula − promoção − cupom (nunca negativo,
    parcelável). ``mensalidade`` (formação) traz valor e quantidade; promoção e
    cupom não valem para ela."""
    mensalidade = None
    if turma.qtd_mensalidades:
        mensalidade = {
            'valor': Decimal(turma.valor_mensalidade_efetivo or 0),
            'quantidade': turma.qtd_mensalidades,
            'formas': turma.formacao.formas_mensalidade(),
        }
    original = Decimal(turma.valor_matricula_efetivo or 0)
    promocao = promocao_vigente(turma, hoje)
    desc_promo = promocao.calcular_desconto(original) if promocao else ZERO
    desc_cupom = cupom.calcular_desconto(original) if cupom else ZERO
    a_vista = max(original - desc_promo - desc_cupom, ZERO)
    return {
        'valor_original': original,
        'desconto_promocao': desc_promo,
        'desconto_cupom': desc_cupom,
        'valor_a_vista': a_vista,
        'promocao': promocao,
        'mensalidade': mensalidade,
    }


def opcoes_parcelamento(valor_a_vista, max_parcelas=None):
    """[{parcelas, valor_parcela, valor_total}] de 1x até ``max_parcelas`` (o do
    curso/formação; padrão MAX_PARCELAS), com o acréscimo cadastrado repassado
    ao aluno."""
    limite = min(max_parcelas or settings.MAX_PARCELAS, settings.MAX_PARCELAS)
    taxas = dict(TaxaParcelamento.objects.values_list('parcelas', 'acrescimo_percentual'))
    opcoes = []
    for n in range(1, max(limite, 1) + 1):
        acrescimo = Decimal(taxas.get(n, 0)) if n > 1 else ZERO
        total = (valor_a_vista * (1 + acrescimo / 100)).quantize(CENTAVO, ROUND_HALF_UP)
        opcoes.append({
            'parcelas': n,
            'valor_parcela': (total / n).quantize(CENTAVO, ROUND_HALF_UP),
            'valor_total': total,
            'com_juros': acrescimo > 0,
        })
    return opcoes


def _valor_total(valor_a_vista, parcelas):
    return opcoes_parcelamento(valor_a_vista, parcelas)[parcelas - 1]['valor_total']


def validar_forma_matricula(turma, metodo, parcelas, valor_a_vista):
    """A forma e as parcelas escolhidas são aceitas pelo curso/formação?
    (Matrícula gratuita não passa pelo pagamento.)"""
    if valor_a_vista == ZERO:
        return
    produto = turma.produto
    if metodo not in produto.formas_matricula():
        raise ValidationError({'metodo': 'Esta forma de pagamento não é aceita neste curso.'})
    if metodo == Matricula.Metodo.CARTAO and parcelas > produto.parcelas_maximas():
        raise ValidationError(
            {'parcelas': f'Este curso aceita até {produto.parcelas_maximas()}x no cartão.'})


def formas_mensalidade(mens):
    formacao = mens.matricula.turma.formacao
    return formacao.formas_mensalidade() if formacao else ['PIX', 'BOLETO', 'CARTAO']


def _forma_aceita(mens, metodo):
    if metodo not in formas_mensalidade(mens):
        raise ValidationError({'detail': 'Esta forma de pagamento não é aceita para esta '
                                         'mensalidade.'})


# ---------------------------------------------------------------------------
# Início da matrícula
# ---------------------------------------------------------------------------


def _descricao(matricula):
    turma = matricula.turma
    return f'Matrícula — {turma.produto.nome} ({turma.codigo})'


CPF_CADASTRADO = ('Este CPF já tem cadastro. Entre no portal do aluno com a sua senha '
                  'para continuar a matrícula.')


def preparar_aluno(*, dados, senha, aluno_logado=None):
    """Quem está se matriculando.

    - Logado no portal: o próprio aluno (os dados do formulário são ignorados;
      ele edita o cadastro pelo portal).
    - CPF novo: cria o aluno com a senha escolhida.
    - CPF já cadastrado sem login: recusa. Ninguém altera o cadastro de outra
      pessoa só por saber o CPF dela.
    """
    if aluno_logado is not None:
        return aluno_logado
    recusa = ValidationError({'cpf': CPF_CADASTRADO, 'cpf_cadastrado': True})
    if Aluno.objects.filter(cpf=dados['cpf']).exists():
        raise recusa
    if not senha:
        raise ValidationError({'senha': 'Crie uma senha para acessar o portal do aluno.'})
    aluno = Aluno(**{k: dados[k] for k in ('nome', 'sobrenome', 'cpf', 'email', 'telefone')})
    aluno.definir_senha(senha)
    try:
        with transaction.atomic():
            aluno.save()
    except IntegrityError:  # mesmo CPF cadastrado no mesmo instante
        raise recusa from None
    return aluno


@transaction.atomic
def _reservar(*, turma_id, aluno, metodo, parcelas, codigo_cupom, ip):
    """Valida e cria a matrícula PENDENTE com as vagas reservadas.

    Formação: reserva vaga na turma dela e em cada turma de módulo vinculada.
    """
    # Lock nas turmas envolvidas (sempre na mesma ordem, por id, contra deadlock):
    # duas matrículas simultâneas não disputam a última vaga — nem a formação
    # com o curso avulso que é módulo dela.
    turma = Turma.objects.get(pk=turma_id)
    ids = sorted({turma.pk, *turma.turmas_modulos.values_list('pk', flat=True)})
    travadas = {t.pk: t for t in Turma.objects.select_for_update().filter(pk__in=ids).order_by('pk')}
    turma = travadas[turma.pk]

    if not turma.disponivel():
        raise ValidationError({'turma': 'Esta turma não está mais disponível para matrícula.'})

    if Matricula.objects.filter(
        aluno=aluno, turma=turma, status=Matricula.Status.CONFIRMADA
    ).exists():
        raise ValidationError({'cpf': 'Este CPF já está matriculado nesta turma.'})

    # Uma nova tentativa substitui a reserva anterior da mesma pessoa.
    for antiga in Matricula.objects.filter(
        aluno=aluno, turma=turma, status=Matricula.Status.PENDENTE
    ):
        _expirar(antiga)

    # Já ocupa vaga em alguma dessas turmas por outra matrícula (ex.: faz a
    # formação e tenta comprar avulso um curso que é módulo dela)?
    if Vaga.objects.ocupando().filter(turma_id__in=ids, matricula__aluno=aluno).exists():
        raise ValidationError({'turma': 'Você já está matriculado nesta turma (diretamente ou '
                                        'por uma formação). Veja em Meus cursos no portal.'})

    cupom = resolver_cupom(codigo_cupom, turma)
    preco = calcular_preco(turma, cupom)
    if metodo == Matricula.Metodo.PIX:
        parcelas = 1
    validar_forma_matricula(turma, metodo, parcelas, preco['valor_a_vista'])
    mensalidade = preco['mensalidade']
    matricula = Matricula.objects.create(
        aluno=aluno, turma=turma, metodo=metodo, parcelas=parcelas,
        valor_mensalidade=mensalidade['valor'] if mensalidade else None,
        qtd_mensalidades=mensalidade['quantidade'] if mensalidade else 0,
        valor_original=preco['valor_original'],
        desconto_promocao=preco['desconto_promocao'],
        desconto_cupom=preco['desconto_cupom'],
        valor_a_vista=preco['valor_a_vista'],
        valor_total=_valor_total(preco['valor_a_vista'], parcelas),
        cupom=cupom, promocao=preco['promocao'],
        reserva_expira_em=timezone.now() + timedelta(minutes=settings.RESERVA_MINUTOS),
        termos_aceitos_em=timezone.now(), ip=ip,
    )
    Vaga.objects.bulk_create([Vaga(matricula=matricula, turma_id=i) for i in ids])
    return matricula


@transaction.atomic
def sincronizar_vagas_formacao(turma):
    """Depois de mudar as turmas de módulo de uma turma de formação: cria as
    vagas que faltam (e remove as de turmas desvinculadas) para quem já se
    matriculou. Devolve as turmas de módulo que passaram do limite de vagas."""
    if not turma.is_formacao:
        return []
    modulos = set(turma.turmas_modulos.values_list('pk', flat=True))
    esperadas = modulos | {turma.pk}
    matriculas = Matricula.objects.filter(turma=turma).exclude(
        status__in=(Matricula.Status.EXPIRADA, Matricula.Status.RECUSADA))
    for m in matriculas:
        atuais = set(m.vagas.values_list('turma_id', flat=True))
        m.vagas.exclude(turma_id__in=esperadas).delete()
        Vaga.objects.bulk_create([Vaga(matricula=m, turma_id=i) for i in esperadas - atuais])
    return [t for t in Turma.objects.filter(pk__in=modulos)
            if t.vagas_ocupadas() > (t.vagas or 0)]


def _garantir_cliente_asaas(aluno, client):
    if not aluno.asaas_customer_id:
        aluno.asaas_customer_id = client.criar_ou_recuperar_cliente(
            nome=aluno.nome_completo, cpf=aluno.cpf, email=aluno.email, telefone=aluno.telefone,
        )
        aluno.save(update_fields=['asaas_customer_id'])
    return aluno.asaas_customer_id


def _titular(aluno, endereco):
    return {'nome': aluno.nome_completo, 'email': aluno.email, 'cpf': aluno.cpf,
            'telefone': aluno.telefone, **(endereco or {})}


def iniciar_matricula(*, turma_id, aluno, metodo, parcelas=1, codigo_cupom='',
                      cartao=None, endereco=None, ip=None):
    """Reserva a vaga e gera o pagamento. ``aluno`` vem de ``preparar_aluno``.

    - PIX: devolve a matrícula PENDENTE com QR Code e copia-e-cola.
    - Cartão: cobra na hora → CONFIRMADA ou RECUSADA (com o motivo).
    - Valor zero (cupom de 100%): confirma direto, sem cobrança.

    Levanta ``PagamentoIndisponivel`` se o Asaas não responder.
    """
    matricula = _reservar(
        turma_id=turma_id, aluno=aluno, metodo=metodo,
        parcelas=parcelas, codigo_cupom=codigo_cupom, ip=ip,
    )
    if matricula.valor_total == ZERO:
        confirmar_matricula(matricula)
        matricula.refresh_from_db()
        return matricula

    client = get_asaas_client()
    try:
        al = matricula.aluno
        comum = {
            'customer_id': _garantir_cliente_asaas(al, client),
            'descricao': _descricao(matricula),
            'referencia': str(matricula.pk),
        }
        if metodo == Matricula.Metodo.PIX:
            pix = client.cobrar_pix(valor=matricula.valor_total, **comum)
            matricula.asaas_payment_id = pix['payment_id']
            matricula.pix_qrcode = pix['pix_qrcode']
            matricula.pix_copia_cola = pix['pix_copia_cola']
            matricula.save(update_fields=['asaas_payment_id', 'pix_qrcode', 'pix_copia_cola'])
            return matricula

        resultado = client.cobrar_cartao(
            valor_total=matricula.valor_total, parcelas=matricula.parcelas,
            cartao=cartao, ip=ip or '0.0.0.0', titular=_titular(al, endereco),
            **comum,
        )
    except AsaasError as exc:
        if exc.recusado and metodo == Matricula.Metodo.CARTAO:
            Matricula.objects.filter(pk=matricula.pk).update(
                status=Matricula.Status.RECUSADA, observacao=str(exc)
            )
            matricula.refresh_from_db()
            return matricula
        logger.error('Asaas indisponível na matrícula #%s: %s', matricula.pk, exc)
        Matricula.objects.filter(pk=matricula.pk).update(
            status=Matricula.Status.EXPIRADA, observacao=f'Falha no Asaas: {exc}'
        )
        raise PagamentoIndisponivel() from None

    matricula.asaas_payment_id = resultado['payment_id']
    matricula.asaas_installment_id = resultado['installment_id']
    matricula.save(update_fields=['asaas_payment_id', 'asaas_installment_id'])
    if resultado['pago']:
        confirmar_matricula(matricula)
    matricula.refresh_from_db()
    return matricula


# ---------------------------------------------------------------------------
# Confirmação, expiração, consulta
# ---------------------------------------------------------------------------


@transaction.atomic
def confirmar_matricula(matricula):
    """Pagamento garantido → aluno matriculado. Idempotente."""
    m = Matricula.objects.select_for_update().select_related('turma').get(pk=matricula.pk)
    if m.status == Matricula.Status.CONFIRMADA:
        return False
    if m.status not in (Matricula.Status.PENDENTE, Matricula.Status.EXPIRADA):
        # Pago depois de recusado/cancelado: não matricula; a secretaria estorna.
        logger.warning('Pagamento recebido para matrícula #%s em status %s.', m.pk, m.status)
        return False
    if m.status == Matricula.Status.EXPIRADA:
        # PIX pago depois do prazo: o aluno pagou, então honramos a matrícula.
        logger.warning('Matrícula #%s confirmada após expirar a reserva.', m.pk)
    m.status = Matricula.Status.CONFIRMADA
    m.confirmada_em = timezone.now()
    m.save(update_fields=['status', 'confirmada_em'])
    if m.cupom_id:
        Cupom.objects.filter(pk=m.cupom_id).update(usos_atuais=F('usos_atuais') + 1)
    _gerar_mensalidades(m)

    def depois():
        emitir_cobrancas(m)  # rede: só depois de gravar
        _emails_confirmacao(m)
    transaction.on_commit(depois)
    return True


def _expirar(matricula):
    Matricula.objects.filter(pk=matricula.pk, status=Matricula.Status.PENDENTE).update(
        status=Matricula.Status.EXPIRADA
    )
    if matricula.asaas_payment_id:
        # Fora da transação: não segura locks esperando a rede.
        transaction.on_commit(lambda: _cancelar_cobranca(matricula))


def _cancelar_cobranca(matricula):
    _cancelar_cobranca_id(matricula.asaas_payment_id, f'matrícula #{matricula.pk}')


def _cancelar_cobranca_id(payment_id, rotulo):
    try:
        get_asaas_client().cancelar_cobranca(payment_id)
    except AsaasError as exc:
        logger.warning('Não foi possível cancelar a cobrança da %s: %s', rotulo, exc)


def atualizar_status(matricula):
    """Usado pela página que aguarda o PIX: confirma se o Asaas já recebeu
    (caso o webhook não tenha chegado) e expira a reserva vencida."""
    if matricula.status != Matricula.Status.PENDENTE:
        return matricula
    # Consulta o Asaas no máximo a cada 15 s por matrícula.
    chave = f'asaas-consulta-{matricula.pk}'
    if matricula.asaas_payment_id and cache.add(chave, 1, timeout=15):
        try:
            if get_asaas_client().pagamento_confirmado(matricula.asaas_payment_id):
                confirmar_matricula(matricula)
        except AsaasError as exc:
            logger.warning('Consulta ao Asaas falhou (matrícula #%s): %s', matricula.pk, exc)
    matricula.refresh_from_db()
    if matricula.status == Matricula.Status.PENDENTE and not matricula.reserva_ativa():
        _expirar(matricula)
        matricula.refresh_from_db()
    return matricula


# ---------------------------------------------------------------------------
# Webhook do Asaas
# ---------------------------------------------------------------------------

EVENTOS_PAGAMENTO = {'PAYMENT_CONFIRMED', 'PAYMENT_RECEIVED'}
EVENTO_VENCIDA = 'PAYMENT_OVERDUE'


def webhook_autentico(headers):
    """Compara o token do header em tempo constante."""
    import hmac
    token = headers.get('asaas-access-token')
    if not token or not settings.ASAAS_WEBHOOK_TOKEN:
        return False
    return hmac.compare_digest(str(token), str(settings.ASAAS_WEBHOOK_TOKEN))


def _localizar(pagamento):
    """(matricula, mensalidade) a que a cobrança do Asaas se refere.

    externalReference: ``<pk>`` = cobrança do checkout; ``mens-<pk>`` = mensalidade.
    """
    referencia = str(pagamento.get('externalReference') or '')
    if referencia.startswith('mens-') and referencia[5:].isdigit():
        return None, Mensalidade.objects.filter(pk=int(referencia[5:])).first()
    if referencia.isdigit():
        return Matricula.objects.filter(pk=int(referencia)).first(), None
    payment_id = pagamento.get('id')
    if not payment_id:
        return None, None
    matricula = Matricula.objects.filter(asaas_payment_id=payment_id).first()
    if matricula:
        return matricula, None
    return None, Mensalidade.objects.filter(asaas_payment_id=payment_id).first()


def processar_webhook(payload):
    evento = (payload or {}).get('event')
    pagamento = (payload or {}).get('payment') or {}
    if evento not in EVENTOS_PAGAMENTO and evento != EVENTO_VENCIDA:
        return {'ignored': True}
    # Parcelado: cada parcela gera um evento; todas apontam para a mesma matrícula
    # via externalReference — a primeira confirma, as demais são ignoradas.
    matricula, mensalidade = _localizar(pagamento)
    if mensalidade is not None:
        if evento == EVENTO_VENCIDA:
            feito = marcar_vencida(mensalidade)
        else:
            feito = confirmar_mensalidade(
                mensalidade, metodo=METODO_ASAAS.get(pagamento.get('billingType'), ''))
        return {'processed': feito, 'mensalidade_id': mensalidade.pk}
    if matricula is None:
        return {'ignored': True, 'reason': 'cobranca_nao_encontrada'}
    if evento == EVENTO_VENCIDA:
        return {'ignored': True}  # PIX do checkout não pago: a reserva já expira sozinha
    return {'processed': confirmar_matricula(matricula), 'matricula_id': matricula.pk}


# ---------------------------------------------------------------------------
# Cancelamento (secretaria, pelo Admin)
# ---------------------------------------------------------------------------


@transaction.atomic
def cancelar_e_estornar(matricula, motivo=''):
    """Cancela a matrícula e libera as vagas.

    - Taxa de matrícula: estornada no Asaas.
    - Mensalidades: as em aberto são canceladas; as pagas ficam.
    """
    m = Matricula.objects.select_for_update().get(pk=matricula.pk)
    if m.status != Matricula.Status.CONFIRMADA:
        raise ValueError('Só matrículas confirmadas podem ser canceladas e estornadas.')
    if m.asaas_payment_id:
        get_asaas_client().estornar(
            payment_id=m.asaas_payment_id, installment_id=m.asaas_installment_id
        )
    m.status = Matricula.Status.CANCELADA
    m.cancelada_em = timezone.now()
    m.observacao = '\n'.join(filter(None, [m.observacao, motivo]))
    m.save(update_fields=['status', 'cancelada_em', 'observacao'])

    em_aberto = list(m.mensalidades.filter(
        status__in=(Mensalidade.Status.PENDENTE, Mensalidade.Status.VENCIDA)))
    Mensalidade.objects.filter(pk__in=[x.pk for x in em_aberto]).update(
        status=Mensalidade.Status.CANCELADA)

    def cancelar_no_asaas():
        for mens in em_aberto:
            if mens.asaas_payment_id:
                _cancelar_cobranca_id(mens.asaas_payment_id, f'mensalidade #{mens.pk}')
    transaction.on_commit(cancelar_no_asaas)


# ---------------------------------------------------------------------------
# Emails
# ---------------------------------------------------------------------------


def _resumo_uma(turma):
    professor = turma.curso.professor if turma.curso_id else None
    return {
        'curso': turma.produto.nome,
        'inicio': turma.data_inicio,
        'fim': turma.data_fim,
        'horarios': [str(h) for h in turma.horarios.all()],
        'professores': [professor.nome] if professor else [],
    }


def resumo_turma(turma):
    """Datas, horários e professor de cada curso da turma (para emails): o
    próprio curso ou, na formação, cada turma de módulo vinculada."""
    if turma.is_formacao:
        modulos = turma.turmas_modulos.select_related('curso__professor').order_by('data_inicio')
        if modulos:
            return [_resumo_uma(t) for t in modulos]
    return [_resumo_uma(turma)]


def _contexto(m):
    turma = m.turma
    return {
        'nome': m.aluno.nome_completo,
        'email': m.aluno.email,
        'cpf': m.aluno.cpf_formatado,
        'telefone': m.aluno.telefone,
        'tipo': 'Formação' if turma.is_formacao else 'Curso',
        'produto': turma.produto.nome,
        'turma': turma.codigo,
        'inicio': turma.inicio,
        'fim': turma.fim,
        'cursos': resumo_turma(turma),
        'endereco': settings.SEDE_ENDERECO,
        'metodo': m.get_metodo_display(),
        'parcelas': m.parcelas,
        'valor_parcela': m.valor_parcela,
        'valor_total': m.valor_total,
        'mensalidades': [
            {'numero': x.numero, 'valor': x.valor, 'vencimento': x.vencimento,
             'paga': x.status == Mensalidade.Status.PAGA}
            for x in m.mensalidades.all()
        ],
        'portal_url': portal_url(),
        'admin_url': _admin_url('matricula', m.pk),
    }


def portal_url(caminho=''):
    return f"{settings.FRONTEND_URL.rstrip('/')}/portal{caminho}"


def _admin_url(modelo, pk):
    return f"{settings.BACKEND_URL.rstrip('/')}/admin/matriculas/{modelo}/{pk}/change/"


def _emails_confirmacao(m):
    ctx = _contexto(m)
    enviar_notificacao(EmailType.MATRICULA_CONFIRMADA, m.aluno.email, ctx)
    enviar_notificacao(EmailType.MATRICULA_NOVA_REITOR, settings.REITOR_EMAIL, ctx)


def _contexto_mensalidade(mens):
    m = mens.matricula
    return {
        **{k: v for k, v in _contexto(m).items() if k != 'mensalidades'},
        'numero': mens.numero,
        'total_mensalidades': m.qtd_mensalidades,
        'valor': mens.valor,
        'vencimento': mens.vencimento,
        'pago_com': mens.get_metodo_display(),
        'paga_em': mens.paga_em,
        'admin_url': _admin_url('mensalidade', mens.pk),
    }


# ---------------------------------------------------------------------------
# Mensalidades
# ---------------------------------------------------------------------------


def _gerar_mensalidades(m):
    """Cria as mensalidades da matrícula recém-confirmada (só no banco).

    Uma por mês de aula a partir do 2º mês da turma, todas no dia configurado
    (padrão: dia 10).
    """
    if not m.qtd_mensalidades or m.mensalidades.exists():
        return
    dia = ConfiguracaoPagamento.atual().dia_vencimento
    inicio = m.turma.data_inicio
    Mensalidade.objects.bulk_create([
        Mensalidade(matricula=m, numero=n, valor=m.valor_mensalidade,
                    vencimento=vencimento_mensalidade(inicio, n, dia))
        for n in range(1, m.qtd_mensalidades + 1)
    ])


def emitir_cobrancas(matricula):
    """Cria no Asaas as cobranças das mensalidades em aberto que ainda não têm.
    Falhas ficam para a próxima tentativa (rotina diária ou portal)."""
    pendentes = matricula.mensalidades.filter(
        status__in=(Mensalidade.Status.PENDENTE, Mensalidade.Status.VENCIDA),
        asaas_payment_id='',
    )
    client = get_asaas_client()
    for mens in pendentes:
        try:
            garantir_cobranca(mens, client)
        except AsaasError as exc:
            logger.warning('Cobrança da mensalidade #%s não criada no Asaas: %s', mens.pk, exc)
            return  # Asaas fora do ar: não insiste nas demais agora


def garantir_cobranca(mens, client=None):
    """Garante que a mensalidade tem cobrança no Asaas. Levanta AsaasError."""
    if mens.asaas_payment_id:
        return mens
    client = client or get_asaas_client()
    with transaction.atomic():
        # Lock na linha: portal e rotina diária não criam duas cobranças.
        mens = Mensalidade.objects.select_for_update().select_related(
            'matricula__aluno', 'matricula__turma').get(pk=mens.pk)
        if mens.asaas_payment_id or not mens.em_aberto:
            return mens
        m = mens.matricula
        cobranca = client.criar_cobranca(
            customer_id=_garantir_cliente_asaas(m.aluno, client),
            valor=mens.valor,
            vencimento=max(mens.vencimento, timezone.localdate()),
            descricao=(f'Mensalidade {mens.numero}/{m.qtd_mensalidades} — '
                       f'{m.turma.produto.nome} ({m.turma.codigo})'),
            referencia=mens.referencia_asaas,
        )
        mens.asaas_payment_id = cobranca['payment_id']
        mens.fatura_url = cobranca['fatura_url']
        mens.boleto_url = cobranca['boleto_url']
        mens.save(update_fields=['asaas_payment_id', 'fatura_url', 'boleto_url'])
    return mens


@transaction.atomic
def confirmar_mensalidade(mens, metodo=''):
    """Pagamento da mensalidade recebido. Idempotente."""
    x = Mensalidade.objects.select_for_update().get(pk=mens.pk)
    if x.status == Mensalidade.Status.PAGA:
        return False
    if x.status == Mensalidade.Status.CANCELADA:
        logger.warning('Pagamento recebido para a mensalidade cancelada #%s.', x.pk)
        return False
    x.status = Mensalidade.Status.PAGA
    x.paga_em = timezone.now()
    x.metodo = metodo or x.metodo
    x.save(update_fields=['status', 'paga_em', 'metodo'])
    transaction.on_commit(lambda: enviar_notificacao(
        EmailType.MENSALIDADE_PAGA, x.matricula.aluno.email, _contexto_mensalidade(x)))
    return True


@transaction.atomic
def marcar_vencida(mens):
    """Mensalidade passou do vencimento sem pagamento: avisa o reitor (uma vez)."""
    x = Mensalidade.objects.select_for_update().get(pk=mens.pk)
    if x.status != Mensalidade.Status.PENDENTE:
        return False
    x.status = Mensalidade.Status.VENCIDA
    campos = ['status']
    if x.vencida_avisada_em is None:
        x.vencida_avisada_em = timezone.now()
        campos.append('vencida_avisada_em')
        transaction.on_commit(lambda: enviar_notificacao(
            EmailType.MENSALIDADE_VENCIDA_REITOR, settings.REITOR_EMAIL,
            _contexto_mensalidade(x)))
    x.save(update_fields=campos)
    return True


def atualizar_mensalidade(mens):
    """Usado pelo portal: confirma com o Asaas se já foi paga (caso o webhook
    não tenha chegado) e marca o atraso."""
    if mens.em_aberto and mens.asaas_payment_id and cache.add(
            f'asaas-mensalidade-{mens.pk}', 1, timeout=15):
        try:
            cobranca = get_asaas_client().consultar_cobranca(mens.asaas_payment_id)
            if cobranca['pago']:
                confirmar_mensalidade(mens, metodo=cobranca['metodo'])
        except AsaasError as exc:
            logger.warning('Consulta ao Asaas falhou (mensalidade #%s): %s', mens.pk, exc)
    mens.refresh_from_db()
    if mens.situacao() == Mensalidade.Status.VENCIDA and mens.status == Mensalidade.Status.PENDENTE:
        marcar_vencida(mens)
        mens.refresh_from_db()
    return mens


def _pagavel(mens):
    if not mens.em_aberto:
        raise ValidationError({'detail': 'Esta mensalidade não está em aberto.'})


def pix_da_mensalidade(mens):
    """QR Code e copia-e-cola da mensalidade. Levanta PagamentoIndisponivel."""
    _pagavel(mens)
    _forma_aceita(mens, 'PIX')
    try:
        client = get_asaas_client()
        mens = garantir_cobranca(mens, client)
        if not mens.pix_copia_cola:
            pix = client.pix_qrcode(mens.asaas_payment_id)
            mens.pix_qrcode, mens.pix_copia_cola = pix['pix_qrcode'], pix['pix_copia_cola']
            mens.save(update_fields=['pix_qrcode', 'pix_copia_cola'])
    except AsaasError as exc:
        logger.warning('PIX da mensalidade #%s indisponível: %s', mens.pk, exc)
        raise PagamentoIndisponivel() from None
    return mens


def boleto_da_mensalidade(mens):
    """Linha digitável e PDF do boleto. Levanta PagamentoIndisponivel."""
    _pagavel(mens)
    _forma_aceita(mens, 'BOLETO')
    try:
        client = get_asaas_client()
        mens = garantir_cobranca(mens, client)
        if not mens.linha_digitavel:
            mens.linha_digitavel = client.linha_digitavel(mens.asaas_payment_id)
            mens.save(update_fields=['linha_digitavel'])
    except AsaasError as exc:
        logger.warning('Boleto da mensalidade #%s indisponível: %s', mens.pk, exc)
        raise PagamentoIndisponivel() from None
    return mens


class CartaoRecusado(Exception):
    """O emissor negou o cartão; a mensagem vem do Asaas e pode ir ao aluno."""


def pagar_mensalidade_cartao(mens, *, cartao, endereco):
    """Paga a mensalidade no cartão, à vista. Levanta CartaoRecusado ou
    PagamentoIndisponivel."""
    _pagavel(mens)
    _forma_aceita(mens, 'CARTAO')
    client = get_asaas_client()
    try:
        mens = garantir_cobranca(mens, client)
        pago = client.pagar_com_cartao(
            payment_id=mens.asaas_payment_id, cartao=cartao,
            titular=_titular(mens.matricula.aluno, endereco),
        )
    except AsaasError as exc:
        if exc.recusado:
            raise CartaoRecusado(str(exc)) from None
        logger.error('Asaas indisponível no pagamento da mensalidade #%s: %s', mens.pk, exc)
        raise PagamentoIndisponivel() from None
    if pago:
        confirmar_mensalidade(mens, metodo=Matricula.Metodo.CARTAO)
    mens.refresh_from_db()
    return mens


# ---------------------------------------------------------------------------
# Rotina diária (chamada pelo agendador: lembretes, atrasos, cobranças que faltaram)
# ---------------------------------------------------------------------------


def rotina_diaria(hoje=None):
    hoje = hoje or timezone.localdate()
    cfg = ConfiguracaoPagamento.atual()
    client = get_asaas_client()
    em_aberto = Mensalidade.objects.filter(
        status__in=(Mensalidade.Status.PENDENTE, Mensalidade.Status.VENCIDA),
    ).select_related('matricula__aluno', 'matricula__turma')
    resumo = {'cobrancas_criadas': 0, 'pagas': 0, 'vencidas': 0, 'lembretes': 0, 'erros': 0}

    # 1) Cobranças que não foram criadas (Asaas fora do ar na confirmação).
    for mens in em_aberto.filter(asaas_payment_id=''):
        try:
            garantir_cobranca(mens, client)
            resumo['cobrancas_criadas'] += 1
        except AsaasError as exc:
            logger.warning('Rotina: cobrança da mensalidade #%s falhou: %s', mens.pk, exc)
            resumo['erros'] += 1
            break

    # 2) Vencidas: antes, confere se não foram pagas (webhook perdido).
    for mens in em_aberto.filter(status=Mensalidade.Status.PENDENTE, vencimento__lt=hoje):
        if mens.asaas_payment_id:
            try:
                cobranca = client.consultar_cobranca(mens.asaas_payment_id)
            except AsaasError:
                resumo['erros'] += 1
                continue
            if cobranca['pago']:
                resumo['pagas'] += confirmar_mensalidade(mens, metodo=cobranca['metodo'])
                continue
        resumo['vencidas'] += marcar_vencida(mens)

    # 3) Lembretes de vencimento próximo.
    limite = hoje + timedelta(days=cfg.dias_lembrete)
    for mens in em_aberto.filter(
        status=Mensalidade.Status.PENDENTE, vencimento__gte=hoje, vencimento__lte=limite,
        lembrete_enviado_em__isnull=True,
    ):
        if enviar_notificacao(EmailType.MENSALIDADE_LEMBRETE, mens.matricula.aluno.email,
                              _contexto_mensalidade(mens)):
            Mensalidade.objects.filter(pk=mens.pk).update(lembrete_enviado_em=timezone.now())
            resumo['lembretes'] += 1
    return resumo
