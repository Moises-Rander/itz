"""Mensalidades, vagas de formação, portal do aluno e rotina diária."""
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from cursos.models import meses_de_mensalidade, somar_meses, vencimento_mensalidade
from matriculas.asaas import FakeAsaasClient
from matriculas.models import Aluno, ConfiguracaoPagamento, Cupom, Matricula, Mensalidade
from matriculas.services import (
    cancelar_e_estornar,
    confirmar_matricula,
    processar_webhook,
    rotina_diaria,
    sincronizar_vagas_formacao,
)
from matriculas.tests import CPF, CPF2, HOJE, SENHA, Base, aluno_payload

CARTAO = {'nome': 'MARIA SOUZA', 'numero': '4111111111111111', 'mes': '12', 'ano': '2030',
          'cvv': '123'}
CARTAO_RECUSADO = {**CARTAO, 'numero': '4000000000000002'}
ENDERECO = {'cep': '65070616', 'numero_endereco': '235'}
CPF3 = '52998224725'


class CalendarioTests(TestCase):
    def test_mensalidades_sem_o_primeiro_mes(self):
        self.assertEqual(meses_de_mensalidade(date(2027, 2, 1), date(2027, 12, 15)), 10)
        self.assertEqual(meses_de_mensalidade(date(2027, 2, 20), date(2027, 2, 28)), 0)
        self.assertEqual(meses_de_mensalidade(date(2027, 11, 10), date(2028, 2, 1)), 3)

    def test_vencimento_no_dia_configurado(self):
        self.assertEqual(vencimento_mensalidade(date(2027, 2, 20), 1, 10), date(2027, 3, 10))
        self.assertEqual(vencimento_mensalidade(date(2027, 11, 3), 3, 10), date(2028, 2, 10))
        self.assertEqual(vencimento_mensalidade(date(2027, 1, 5), 1, 31), date(2027, 2, 28))

    def test_somar_meses_ajusta_fim_do_mes(self):
        self.assertEqual(somar_meses(date(2027, 1, 31), 1), date(2027, 2, 28))


@override_settings(ASAAS_FAKE=True, REITOR_EMAIL='reitor@x.com', ASAAS_WEBHOOK_TOKEN='segredo')
class MensalidadeBase(Base):
    """Formação: matrícula R$ 100 + 6 mensalidades de R$ 250 (padrão da formação);
    a turma de Grego é módulo da turma da formação."""

    def setUp(self):
        super().setUp()
        inicio = HOJE + timedelta(days=15)
        self.t_form.valor_matricula = Decimal('100')
        self.t_form.data_inicio, self.t_form.data_fim = inicio, somar_meses(inicio, 6)
        self.t_form.save()
        self.t_form.turmas_modulos.set([self.t_gre])

    def _pagar_checkout(self, turma, **extra):
        r = self._checkout(turma, **extra)
        self.assertEqual(r.status_code, 201, r.content)
        m = Matricula.objects.get(token=r.json()['token'])
        with self.captureOnCommitCallbacks(execute=True):
            confirmar_matricula(m)
        m.refresh_from_db()
        return m


class CatalogoPagamentoTests(MensalidadeBase):
    def test_formacao_herda_mensalidade_e_conta_pelas_datas(self):
        self.assertEqual(self.t_form.valor_mensalidade_efetivo, Decimal('250'))
        self.assertEqual(self.t_form.qtd_mensalidades, 6)
        self.assertEqual(self.t_heb.qtd_mensalidades, 0)  # curso: só matrícula
        self.assertIsNone(self.t_heb.valor_mensalidade_efetivo)

    def test_taxa_de_matricula_padrao_e_zero(self):
        self.t_heb.valor_matricula = None
        self.assertEqual(self.t_heb.valor_matricula_efetivo, Decimal('0'))
        self.assertTrue(self.t_heb.disponivel())

    def test_formacao_sem_valor_de_mensalidade_nao_vende(self):
        from django.core.exceptions import ValidationError
        self.form.valor_mensalidade_padrao = None
        self.form.save()
        self.t_form.refresh_from_db()
        self.assertFalse(self.t_form.disponivel())
        with self.assertRaises(ValidationError) as ctx:
            self.t_form.clean()
        self.assertIn('valor_mensalidade', ctx.exception.message_dict)

    def test_api_mostra_mensalidade_da_formacao(self):
        turma = self.api.get(f'/api/formacoes/{self.form.slug}/').json()['turmas'][0]
        self.assertEqual(turma['preco']['valor_a_vista'], '100.00')
        self.assertEqual(turma['preco']['mensalidade'], {'valor': '250.00', 'quantidade': 6, 'formas': ['PIX', 'BOLETO', 'CARTAO']})
        curso = self.api.get(f'/api/cursos/{self.hebraico.slug}/').json()['turmas'][0]
        self.assertIsNone(curso['preco']['mensalidade'])


class CheckoutComMensalidadeTests(MensalidadeBase):
    def test_matricula_mais_mensalidades_no_dia_10_a_partir_do_2o_mes(self):
        m = self._pagar_checkout(self.t_form)
        self.assertEqual(m.valor_total, Decimal('100.00'))
        mens = list(m.mensalidades.all())
        self.assertEqual(len(mens), 6)
        self.assertTrue(all(x.status == 'PENDENTE' and x.asaas_payment_id for x in mens))
        inicio = self.t_form.data_inicio
        esperados = [vencimento_mensalidade(inicio, n, 10) for n in range(1, 7)]
        self.assertEqual([x.vencimento for x in mens], esperados)
        self.assertTrue(all(x.vencimento.day == 10 for x in mens))
        self.assertEqual((esperados[0].year * 12 + esperados[0].month)
                         - (inicio.year * 12 + inicio.month), 1)  # 1º mês sem mensalidade
        self.assertEqual({x.valor for x in mens}, {Decimal('250.00')})
        aluno_email = next(e for e in mail.outbox if e.to == ['maria@x.com']).body
        self.assertIn('portal do aluno', aluno_email)
        self.assertIn(esperados[0].strftime('%d/%m/%Y'), aluno_email)

    def test_dia_de_vencimento_configuravel(self):
        cfg = ConfiguracaoPagamento.atual()
        cfg.dia_vencimento = 5
        cfg.save()
        m = self._pagar_checkout(self.t_form)
        self.assertEqual({x.vencimento.day for x in m.mensalidades.all()}, {5})

    def test_curso_avulso_nao_gera_mensalidade(self):
        m = self._pagar_checkout(self.t_heb)
        self.assertEqual(m.qtd_mensalidades, 0)
        self.assertFalse(m.mensalidades.exists())

    def test_matricula_gratuita_confirma_sem_cobranca_e_gera_mensalidades(self):
        self.t_form.valor_matricula = Decimal('0')
        self.t_form.save()
        r = self._checkout(self.t_form)
        self.assertEqual(r.json()['status'], 'CONFIRMADA')
        m = Matricula.objects.get(token=r.json()['token'])
        self.assertEqual(m.asaas_payment_id, '')
        self.assertEqual(m.mensalidades.count(), 6)

    def test_cupom_desconta_so_a_matricula(self):
        Cupom.objects.create(codigo='DEZ', tipo_desconto='FIXO', valor_desconto=10,
                             data_inicio=HOJE, data_fim=HOJE, max_usos=5)
        m = self._pagar_checkout(self.t_form, codigo_cupom='DEZ')
        self.assertEqual(m.valor_total, Decimal('90.00'))
        self.assertEqual({x.valor for x in m.mensalidades.all()}, {Decimal('250.00')})

    def test_cancelar_estorna_taxa_cancela_futuras_e_mantem_pagas(self):
        m = self._pagar_checkout(self.t_form)
        paga = m.mensalidades.first()
        Mensalidade.objects.filter(pk=paga.pk).update(status='PAGA')
        with mock.patch.object(FakeAsaasClient, 'estornar') as estornar, \
                mock.patch.object(FakeAsaasClient, 'cancelar_cobranca') as cancelar:
            with self.captureOnCommitCallbacks(execute=True):
                cancelar_e_estornar(m, 'desistiu')
        estornar.assert_called_once()
        self.assertEqual(cancelar.call_count, 5)
        self.assertEqual([x.status for x in m.mensalidades.all()], ['PAGA'] + ['CANCELADA'] * 5)
        self.assertEqual(self.t_gre.vagas_disponiveis(), 5)  # vaga do módulo liberada


class VagasFormacaoTests(MensalidadeBase):
    def test_aluno_da_formacao_ocupa_vaga_no_modulo(self):
        self._pagar_checkout(self.t_form)
        self.assertEqual(self.t_form.vagas_proprias(), 2)
        self.assertEqual(self.t_gre.vagas_disponiveis(), 4)

    def test_modulo_lotado_fecha_a_formacao(self):
        self.t_gre.vagas = 1
        self.t_gre.save()
        self._pagar_checkout(self.t_gre, cpf=CPF2)  # avulso pega a última vaga do módulo
        self.assertEqual(self.t_form.vagas_proprias(), 3)
        self.assertFalse(self.t_form.disponivel())
        r = self._checkout(self.t_form, cpf=CPF3)
        self.assertEqual(r.status_code, 400)

    def test_formacao_lota_o_modulo_e_fecha_o_avulso(self):
        self.t_gre.vagas = 1
        self.t_gre.save()
        self._pagar_checkout(self.t_form)
        self.assertFalse(self.t_gre.disponivel())
        self.assertEqual(self.api.get(f'/api/turmas/{self.t_gre.pk}/').status_code, 404)

    def test_aluno_da_formacao_nao_compra_o_modulo_avulso(self):
        self._pagar_checkout(self.t_form)
        r = self.api.post('/api/checkout/', {'turma': self.t_gre.pk, 'metodo': 'PIX',
                                             'aceite_termos': True}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('turma', r.json())

    def test_vincular_modulo_depois_cria_as_vagas(self):
        m = self._pagar_checkout(self.t_form)
        self.t_form.turmas_modulos.add(self.t_heb)
        lotadas = sincronizar_vagas_formacao(self.t_form)
        self.assertEqual(lotadas, [])
        self.assertEqual(set(m.vagas.values_list('turma_id', flat=True)),
                         {self.t_form.pk, self.t_gre.pk, self.t_heb.pk})
        self.assertEqual(self.t_heb.vagas_disponiveis(), 1)
        self.t_form.turmas_modulos.remove(self.t_gre)
        sincronizar_vagas_formacao(self.t_form)
        self.assertEqual(self.t_gre.vagas_disponiveis(), 5)

    def test_vincular_modulo_lotado_avisa(self):
        self._pagar_checkout(self.t_form)
        self._pagar_checkout(self.t_heb, cpf=CPF2)
        self._pagar_checkout(self.t_heb, cpf=CPF3)  # t_heb (2 vagas) lotada
        self.t_form.turmas_modulos.add(self.t_heb)
        self.assertEqual(sincronizar_vagas_formacao(self.t_form), [self.t_heb])

    def test_email_lista_os_modulos_com_professor(self):
        self._pagar_checkout(self.t_form)
        reitor = next(e for e in mail.outbox if e.to == ['reitor@x.com']).body
        self.assertIn('Grego Básico', reitor)
        self.assertIn('Prof. Ana', reitor)


class WebhookMensalidadeTests(MensalidadeBase):
    def test_pagamento_e_atraso(self):
        m = self._pagar_checkout(self.t_form)
        mail.outbox.clear()
        mens = m.mensalidades.first()
        evento = {'event': 'PAYMENT_OVERDUE', 'payment': {
            'id': mens.asaas_payment_id, 'externalReference': mens.referencia_asaas}}
        with self.captureOnCommitCallbacks(execute=True):
            self.assertTrue(processar_webhook(evento)['processed'])
            self.assertFalse(processar_webhook(evento)['processed'])
        mens.refresh_from_db()
        self.assertEqual(mens.status, 'VENCIDA')
        self.assertEqual([e.to for e in mail.outbox], [['reitor@x.com']])
        self.assertIn('Maria Souza', mail.outbox[0].body)

        evento = {'event': 'PAYMENT_RECEIVED', 'payment': {
            'id': mens.asaas_payment_id, 'externalReference': mens.referencia_asaas,
            'billingType': 'BOLETO'}}
        with self.captureOnCommitCallbacks(execute=True):
            self.assertTrue(processar_webhook(evento)['processed'])
        mens.refresh_from_db()
        self.assertEqual((mens.status, mens.metodo), ('PAGA', 'BOLETO'))
        self.assertEqual(mail.outbox[-1].to, ['maria@x.com'])  # recibo

    def test_pagamento_sem_referencia_acha_pelo_id(self):
        m = self._pagar_checkout(self.t_form)
        mens = m.mensalidades.last()
        processar_webhook({'event': 'PAYMENT_CONFIRMED', 'payment': {'id': mens.asaas_payment_id}})
        mens.refresh_from_db()
        self.assertEqual(mens.status, 'PAGA')


class RotinaDiariaTests(MensalidadeBase):
    def test_lembrete_atraso_e_cobranca_faltante(self):
        m = self._pagar_checkout(self.t_form)
        mens = list(m.mensalidades.all())
        Mensalidade.objects.filter(pk=mens[0].pk).update(vencimento=HOJE - timedelta(days=1))
        Mensalidade.objects.filter(pk=mens[1].pk).update(vencimento=HOJE + timedelta(days=2))
        Mensalidade.objects.filter(pk=mens[5].pk).update(asaas_payment_id='')
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            resumo = rotina_diaria()
        self.assertEqual((resumo['vencidas'], resumo['lembretes'], resumo['cobrancas_criadas']),
                         (1, 1, 1))
        self.assertEqual(sorted(e.to[0] for e in mail.outbox), ['maria@x.com', 'reitor@x.com'])
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            resumo = rotina_diaria()  # nada repete
        self.assertEqual((resumo['vencidas'], resumo['lembretes']), (0, 0))
        self.assertEqual(mail.outbox, [])

    @override_settings(TAREFAS_TOKEN='tok')
    def test_endpoint_exige_token(self):
        url = '/api/tarefas/rotina-diaria/'
        self.assertEqual(self.api.post(url).status_code, 403)
        self.assertEqual(self.api.post(url, HTTP_AUTHORIZATION='Bearer x').status_code, 403)
        self.assertEqual(self.api.post(url, HTTP_AUTHORIZATION='Bearer tok').status_code, 200)


class PortalAcessoTests(MensalidadeBase):
    def test_checkout_cria_senha_e_ja_entra(self):
        self._checkout(self.t_heb)
        aluno = Aluno.objects.get(cpf=CPF)
        self.assertTrue(aluno.conferir_senha(SENHA))
        self.assertEqual(self.api.get('/api/portal/sessao/').json()['aluno']['email'], 'maria@x.com')

    def test_checkout_exige_senha_forte(self):
        r = self._checkout(self.t_heb, senha='123')
        self.assertEqual(r.status_code, 400)
        self.assertIn('senha', r.json())

    def test_cpf_cadastrado_precisa_entrar_e_nao_sobrescreve(self):
        self._checkout(self.t_heb)
        intruso = APIClient()
        dados = {'turma': self.t_gre.pk, 'senha': 'OutraSenha#99', 'metodo': 'PIX',
                 'aceite_termos': True,
                 'aluno': {**aluno_payload(), 'email': 'intruso@x.com'}}
        r = intruso.post('/api/checkout/', dados, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('cpf_cadastrado', r.json())
        self.assertEqual(Aluno.objects.get(cpf=CPF).email, 'maria@x.com')

    def test_aluno_logado_se_matricula_sem_redigitar_dados(self):
        self._checkout(self.t_heb)
        r = self.api.post('/api/checkout/', {'turma': self.t_form.pk, 'metodo': 'PIX',
                                             'aceite_termos': True}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Aluno.objects.count(), 1)

    def test_login_logout_e_csrf(self):
        self._checkout(self.t_heb)
        cli = APIClient(enforce_csrf_checks=True)
        r = cli.post('/api/portal/entrar/', {'cpf': '390.533.447-05', 'senha': 'errada'})
        self.assertEqual(r.status_code, 400)
        r = cli.post('/api/portal/entrar/', {'cpf': '390.533.447-05', 'senha': SENHA})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(cli.patch('/api/portal/perfil/', {'telefone': '98988887777'}).status_code,
                         403)  # sem token CSRF
        token = cli.get('/api/portal/csrf/').json()['csrf']
        r = cli.patch('/api/portal/perfil/', {'telefone': '(98) 98888-7777'}, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Aluno.objects.get(cpf=CPF).telefone, '98988887777')
        cli.post('/api/portal/sair/', HTTP_X_CSRFTOKEN=token)
        self.assertIsNone(cli.get('/api/portal/sessao/').json()['aluno'])
        self.assertEqual(cli.get('/api/portal/perfil/').status_code, 403)

    def test_cpf_nao_e_editavel(self):
        self._checkout(self.t_heb)
        self.api.patch('/api/portal/perfil/', {'cpf': CPF2}, format='json')
        self.assertTrue(Aluno.objects.filter(cpf=CPF).exists())

    def test_trocar_senha_derruba_outras_sessoes(self):
        self._checkout(self.t_heb)
        outra = APIClient()
        outra.post('/api/portal/entrar/', {'cpf': CPF, 'senha': SENHA})
        r = self.api.post('/api/portal/senha/', {'senha_atual': SENHA, 'nova_senha': 'NovaSenha#2028'})
        self.assertEqual(r.status_code, 204)
        self.assertIsNotNone(self.api.get('/api/portal/sessao/').json()['aluno'])
        self.assertIsNone(outra.get('/api/portal/sessao/').json()['aluno'])

    def test_esqueci_e_redefinir_senha(self):
        self._checkout(self.t_heb)
        mail.outbox.clear()
        anon = APIClient()
        self.assertEqual(anon.post('/api/portal/esqueci-senha/', {'cpf': CPF2}).status_code, 200)
        self.assertEqual(mail.outbox, [])  # CPF sem cadastro: mesma resposta, nenhum email
        anon.post('/api/portal/esqueci-senha/', {'cpf': CPF})
        link = next(l for l in mail.outbox[0].body.split() if 'redefinir-senha' in l)
        uid, token = link.split('u=')[1].split('&t=')
        dados = {'uid': uid, 'token': token, 'senha': 'Recuperada#2028'}
        self.assertEqual(anon.post('/api/portal/redefinir-senha/', dados).status_code, 200)
        self.assertTrue(Aluno.objects.get(cpf=CPF).conferir_senha('Recuperada#2028'))
        self.assertEqual(anon.post('/api/portal/redefinir-senha/', dados).status_code, 400)  # uso único


class PortalMensalidadesTests(MensalidadeBase):
    def setUp(self):
        super().setUp()
        self.m = self._pagar_checkout(self.t_form)
        self.mens = self.m.mensalidades.first()

    def test_lista_e_historico(self):
        lista = self.api.get('/api/portal/mensalidades/').json()
        self.assertEqual(len(lista), 6)
        self.assertEqual(lista[0]['status'], 'PENDENTE')
        Mensalidade.objects.filter(pk=self.mens.pk).update(vencimento=HOJE - timedelta(days=1))
        self.assertEqual(self.api.get('/api/portal/mensalidades/').json()[0]['status'], 'VENCIDA')
        hist = self.api.get('/api/portal/matriculas/').json()
        self.assertEqual(hist[0]['turma']['produto'], 'Teologia I')
        self.assertEqual(hist[0]['mensalidades'], {'pagas': 0, 'total': 6})

    def test_nao_ve_mensalidade_de_outro_aluno(self):
        outro = APIClient()
        r = outro.post('/api/checkout/', {
            'turma': self.t_heb.pk, 'aluno': aluno_payload(CPF2), 'senha': SENHA,
            'metodo': 'PIX', 'aceite_termos': True}, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(outro.get(f'/api/portal/mensalidades/{self.mens.pk}/').status_code, 404)
        self.assertEqual(outro.post(f'/api/portal/mensalidades/{self.mens.pk}/pix/').status_code, 404)

    def test_pix_e_boleto(self):
        r = self.api.post(f'/api/portal/mensalidades/{self.mens.pk}/pix/')
        self.assertTrue(r.json()['pagamento']['pix']['copia_cola'])
        r = self.api.post(f'/api/portal/mensalidades/{self.mens.pk}/boleto/')
        self.assertTrue(r.json()['pagamento']['linha_digitavel'])

    def test_cartao_aprovado_e_recusado(self):
        url = f'/api/portal/mensalidades/{self.mens.pk}/cartao/'
        r = self.api.post(url, {'cartao': CARTAO_RECUSADO, 'endereco': ENDERECO}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('cartao', r.json())
        with self.captureOnCommitCallbacks(execute=True):
            r = self.api.post(url, {'cartao': CARTAO, 'endereco': ENDERECO}, format='json')
        self.assertEqual(r.json()['status'], 'PAGA')
        self.assertEqual(r.json()['metodo'], 'CARTAO')
        self.assertIsNone(r.json()['pagamento'])
        r = self.api.post(f'/api/portal/mensalidades/{self.mens.pk}/pix/')
        self.assertEqual(r.status_code, 400)  # já paga


class FormasDePagamentoTests(MensalidadeBase):
    """Formas de pagamento e máximo de parcelas configurados no curso/formação."""

    def test_catalogo_e_simulacao_respeitam_o_curso(self):
        self.hebraico.matricula_cartao = True
        self.hebraico.matricula_pix = False
        self.hebraico.max_parcelas = 3
        self.hebraico.save()
        turma = self.api.get(f'/api/cursos/{self.hebraico.slug}/').json()['turmas'][0]
        self.assertEqual(turma['preco']['formas_pagamento'], ['CARTAO'])
        self.assertEqual(turma['preco']['parcelamento']['parcelas'], 3)
        r = self.api.post('/api/checkout/preco/', {'turma': self.t_heb.pk}, format='json')
        self.assertEqual(len(r.json()['parcelamento']), 3)
        self.assertEqual(r.json()['formas_pagamento'], ['CARTAO'])

    def test_sem_cartao_so_a_vista(self):
        self.hebraico.matricula_cartao = False
        self.hebraico.save()
        turma = self.api.get(f'/api/cursos/{self.hebraico.slug}/').json()['turmas'][0]
        self.assertEqual(turma['preco']['parcelamento']['parcelas'], 1)

    def test_checkout_recusa_forma_ou_parcelas_nao_aceitas(self):
        self.hebraico.matricula_pix = False
        self.hebraico.max_parcelas = 2
        self.hebraico.save()
        r = self._checkout(self.t_heb)
        self.assertEqual(r.status_code, 400)
        self.assertIn('metodo', r.json())
        r = self._checkout(self.t_heb, metodo='CARTAO', parcelas=3,
                           cartao=CARTAO, endereco=ENDERECO)
        self.assertEqual(r.status_code, 400)
        self.assertIn('parcelas', r.json())
        self.assertFalse(Aluno.objects.filter(cpf=CPF).exists())  # nada criado
        r = self._checkout(self.t_heb, metodo='CARTAO', parcelas=2,
                           cartao=CARTAO, endereco=ENDERECO)
        self.assertEqual(r.status_code, 201, r.content)

    def test_matricula_gratuita_ignora_formas(self):
        self.hebraico.matricula_pix = False
        self.hebraico.save()
        self.t_heb.valor_matricula = Decimal('0')
        self.t_heb.save()
        self.assertEqual(self._checkout(self.t_heb).status_code, 201)

    def test_produto_exige_ao_menos_uma_forma(self):
        from django.core.exceptions import ValidationError
        self.hebraico.matricula_pix = self.hebraico.matricula_cartao = False
        with self.assertRaises(ValidationError):
            self.hebraico.clean()
        self.form.mensalidade_pix = self.form.mensalidade_boleto = False
        self.form.mensalidade_cartao = False
        with self.assertRaises(ValidationError) as ctx:
            self.form.clean()
        self.assertIn('mensalidade_pix', ctx.exception.message_dict)

    def test_portal_so_oferece_formas_da_formacao(self):
        m = self._pagar_checkout(self.t_form)
        mens = m.mensalidades.first()
        self.form.mensalidade_boleto = False
        self.form.mensalidade_cartao = False
        self.form.save()
        r = self.api.get(f'/api/portal/mensalidades/{mens.pk}/')
        self.assertEqual(r.json()['pagamento']['formas'], ['PIX'])
        self.assertEqual(self.api.post(f'/api/portal/mensalidades/{mens.pk}/boleto/').status_code, 400)
        r = self.api.post(f'/api/portal/mensalidades/{mens.pk}/cartao/',
                          {'cartao': CARTAO, 'endereco': ENDERECO}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.api.post(f'/api/portal/mensalidades/{mens.pk}/pix/').status_code, 200)
