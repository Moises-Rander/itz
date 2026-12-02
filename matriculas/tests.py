from datetime import date, timedelta
from decimal import Decimal

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from cms.models import MembroEquipe
from cursos.models import Aula, Curso, Formacao, HorarioAula, ModuloFormacao, Turma
from matriculas.models import Aluno, Cupom, Matricula, Promocao, TaxaParcelamento, Vaga
from matriculas.services import (
    calcular_preco,
    cancelar_e_estornar,
    opcoes_parcelamento,
    processar_webhook,
    webhook_autentico,
)

HOJE = date.today()
CPF = '39053344705'
CPF2 = '11144477735'
SENHA = 'Teologia#2027'


def aluno_payload(cpf=CPF):
    return {'nome': 'Maria', 'sobrenome': 'Souza', 'cpf': cpf,
            'email': 'maria@x.com', 'telefone': '(98) 99999-0000'}


class Base(TestCase):
    """Catálogo: Hebraico e Grego (cursos com aulas e professora), Formação
    Teologia I com os dois como módulos (turmas ainda não vinculadas)."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()  # limites de tentativa (throttle) não vazam entre testes
        self.api = APIClient()
        self.prof = MembroEquipe.objects.create(nome='Prof. Ana', cargo=MembroEquipe.Cargo.PROFESSOR,
                                                titulacao='Mestre')
        self.hebraico = Curso.objects.create(nome='Hebraico Básico', carga_horaria=40,
                                             professor=self.prof)
        self.grego = Curso.objects.create(nome='Grego Básico', carga_horaria=30,
                                          professor=self.prof)
        Aula.objects.create(curso=self.hebraico, nome='Alfabeto', ordem=1)
        Aula.objects.create(curso=self.hebraico, nome='Verbos', ordem=2)
        self.form = Formacao.objects.create(nome='Teologia I', carga_horaria=360,
                                            valor_mensalidade_padrao=Decimal('250'))
        ModuloFormacao.objects.create(formacao=self.form, curso=self.hebraico, ordem=1)
        ModuloFormacao.objects.create(formacao=self.form, curso=self.grego, ordem=2)

        self.t_heb = self._turma(self.hebraico, HOJE + timedelta(days=10), vagas=2)
        self.t_gre = self._turma(self.grego, HOJE + timedelta(days=60), vagas=5)
        self.t_form = self._turma(self.form, HOJE + timedelta(days=20), vagas=3, preco='500')

    def _turma(self, produto, inicio, vagas, preco='200'):
        campo = 'formacao' if isinstance(produto, Formacao) else 'curso'
        t = Turma.objects.create(
            **{campo: produto}, codigo='2027.1', valor_matricula=Decimal(preco),
            status=Turma.Status.PUBLICADA,
            data_inicio=inicio, data_fim=inicio + timedelta(days=30), vagas=vagas,
        )
        HorarioAula.objects.create(turma=t, dia_semana=1, hora_inicio='19:00', hora_fim='22:00')
        return t

    def _matricula(self, turma, cpf=CPF, status=Matricula.Status.CONFIRMADA, expira=None):
        aluno, _ = Aluno.objects.get_or_create(cpf=cpf, defaults={
            'nome': 'A', 'sobrenome': 'B', 'email': 'a@x.com', 'telefone': '98999990000'})
        m = Matricula.objects.create(
            aluno=aluno, turma=turma, status=status, metodo='PIX',
            valor_original=turma.valor_matricula, valor_a_vista=turma.valor_matricula,
            valor_total=turma.valor_matricula,
            termos_aceitos_em=timezone.now(),
            reserva_expira_em=expira or timezone.now() + timedelta(minutes=30),
        )
        Vaga.objects.create(matricula=m, turma=turma)
        return m

    def _checkout(self, turma, **extra):
        """Checkout de aluno novo. ``cpf`` diferente do padrão = outra pessoa, em
        outro navegador (sem a sessão do portal de quem já se matriculou)."""
        cpf = extra.pop('cpf', CPF)
        cliente = self.api if cpf == CPF else APIClient()
        dados = {'turma': turma.pk, 'aluno': aluno_payload(cpf),
                 'senha': SENHA, 'metodo': 'PIX', 'aceite_termos': True, **extra}
        with self.captureOnCommitCallbacks(execute=True):
            return cliente.post('/api/checkout/', dados, format='json')


class DisponibilidadeTests(Base):
    def test_turma_publicada_com_vaga_aparece(self):
        self.assertTrue(self.t_heb.disponivel())
        self.assertTrue(self.t_form.disponivel())

    def test_rascunho_e_fechada_nao_aparecem(self):
        for st in (Turma.Status.RASCUNHO, Turma.Status.FECHADA):
            self.t_heb.status = st
            self.assertFalse(self.t_heb.disponivel())

    def test_sai_do_ar_apos_inicio(self):
        for t in (self.t_heb, self.t_form):
            t.data_inicio = HOJE
            self.assertTrue(t.disponivel())
            t.data_inicio = HOJE - timedelta(days=1)
            self.assertFalse(t.disponivel())

    def test_produto_despublicado_esconde_turmas(self):
        self.form.publicado = False
        self.form.save()
        self.assertFalse(self.t_form.disponivel())

    def test_turma_exige_datas_e_vagas(self):
        from django.core.exceptions import ValidationError
        t = Turma(formacao=self.form, codigo='X', valor_matricula=1)
        with self.assertRaises(ValidationError):
            t.clean()
        t = Turma(curso=self.hebraico, formacao=self.form, codigo='X', valor_matricula=1,
                  data_inicio=HOJE, data_fim=HOJE, vagas=1)
        with self.assertRaises(ValidationError):
            t.clean()


class VagasTests(Base):
    def test_formacao_sem_modulos_vinculados_ocupa_so_a_propria_turma(self):
        self._matricula(self.t_form)
        self.assertEqual(self.t_form.vagas_disponiveis(), 2)
        self.assertEqual(self.t_heb.vagas_disponiveis(), 2)

    def test_lotada_sai_do_ar(self):
        self._matricula(self.t_heb, cpf=CPF)
        self._matricula(self.t_heb, cpf=CPF2)
        self.assertFalse(self.t_heb.disponivel())
        self.assertTrue(self.t_form.disponivel())

    def test_reserva_pendente_ocupa_ate_expirar(self):
        m = self._matricula(self.t_heb, status=Matricula.Status.PENDENTE)
        self.assertEqual(self.t_heb.vagas_disponiveis(), 1)
        Matricula.objects.filter(pk=m.pk).update(reserva_expira_em=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.t_heb.vagas_disponiveis(), 2)  # liberou sem tarefa agendada


class PrecoTests(Base):
    def test_promocao_mais_especifica_e_cupom(self):
        ontem, depois = HOJE - timedelta(days=1), HOJE + timedelta(days=5)
        Promocao.objects.create(tipo_desconto='PERCENTUAL', valor=10, data_inicio=ontem, data_fim=depois)
        Promocao.objects.create(tipo_desconto='FIXO', valor=50, data_inicio=ontem, data_fim=depois,
                                turma=self.t_heb)
        cupom = Cupom.objects.create(codigo='DEZ', tipo_desconto='FIXO', valor_desconto=10,
                                     data_inicio=ontem, data_fim=depois, max_usos=5)
        p = calcular_preco(self.t_heb, cupom)
        self.assertEqual(p['desconto_promocao'], Decimal('50.00'))  # a da turma vence a geral
        self.assertEqual(p['valor_a_vista'], Decimal('140.00'))

    def test_cupom_restrito_a_outro_produto_e_rejeitado(self):
        Cupom.objects.create(codigo='GRAD', tipo_desconto='FIXO', valor_desconto=10,
                             data_inicio=HOJE, data_fim=HOJE, max_usos=5, formacao=self.form)
        r = self.api.post('/api/checkout/preco/', {'turma': self.t_heb.pk, 'codigo_cupom': 'GRAD'})
        self.assertEqual(r.status_code, 400)
        r = self.api.post('/api/checkout/preco/', {'turma': self.t_form.pk, 'codigo_cupom': 'grad'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Decimal(r.json()['valor_a_vista']), Decimal('490.00'))

    def test_juros_do_parcelamento_repassados(self):
        TaxaParcelamento.objects.create(parcelas=12, acrescimo_percentual=Decimal('15'))
        opcoes = opcoes_parcelamento(Decimal('1000'))
        self.assertEqual(len(opcoes), 12)
        self.assertEqual(opcoes[0]['valor_total'], Decimal('1000.00'))
        self.assertEqual(opcoes[1]['valor_total'], Decimal('1000.00'))  # 2x sem taxa cadastrada
        self.assertEqual(opcoes[11]['valor_total'], Decimal('1150.00'))
        self.assertEqual(opcoes[11]['valor_parcela'], Decimal('95.83'))


@override_settings(ASAAS_FAKE=True, REITOR_EMAIL='reitor@x.com', ASAAS_WEBHOOK_TOKEN='segredo')
class CheckoutTests(Base):
    def test_pix_reserva_e_webhook_confirma_e_envia_emails(self):
        r = self._checkout(self.t_form)
        self.assertEqual(r.status_code, 201, r.content)
        corpo = r.json()
        self.assertEqual(corpo['status'], 'PENDENTE')
        self.assertTrue(corpo['pix']['copia_cola'])
        self.assertEqual(self.t_form.vagas_disponiveis(), 2)  # reservada
        self.assertEqual(len(mail.outbox), 0)  # nada antes de pagar

        m = Matricula.objects.get(token=corpo['token'])
        evento = {'event': 'PAYMENT_RECEIVED',
                  'payment': {'id': m.asaas_payment_id, 'externalReference': str(m.pk)}}
        with self.captureOnCommitCallbacks(execute=True):
            self.assertTrue(processar_webhook(evento)['processed'])
            self.assertFalse(processar_webhook(evento)['processed'])  # idempotente
        m.refresh_from_db()
        self.assertEqual(m.status, 'CONFIRMADA')
        destinos = sorted(e.to[0] for e in mail.outbox)
        self.assertEqual(destinos, ['maria@x.com', 'reitor@x.com'])
        reitor = next(e for e in mail.outbox if e.to == ['reitor@x.com']).body
        for dado in ('Maria Souza', '390.533.447-05', 'Formação', 'Teologia I', '19:00'):
            self.assertIn(dado, reitor)

    def test_cartao_parcelado_confirma_na_hora(self):
        TaxaParcelamento.objects.create(parcelas=12, acrescimo_percentual=Decimal('20'))
        r = self._checkout(
            self.t_heb, metodo='CARTAO', parcelas=12,
            cartao={'nome': 'MARIA SOUZA', 'numero': '4111 1111 1111 1111', 'mes': '12', 'ano': '30', 'cvv': '123'},
            endereco={'cep': '65070-616', 'numero_endereco': '235'},
        )
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['status'], 'CONFIRMADA')
        self.assertEqual(Decimal(r.json()['valor_total']), Decimal('240.00'))
        self.assertEqual(len(mail.outbox), 2)

    def test_cartao_recusado_libera_a_vaga(self):
        r = self._checkout(
            self.t_heb, metodo='CARTAO',
            cartao={'nome': 'X', 'numero': '4000000000000002', 'mes': '12', 'ano': '2030', 'cvv': '123'},
            endereco={'cep': '65070616', 'numero_endereco': '1'},
        )
        self.assertEqual(r.json()['status'], 'RECUSADA')
        self.assertTrue(r.json()['motivo'])
        self.assertEqual(self.t_heb.vagas_disponiveis(), 2)

    def test_cartao_exige_endereco_e_termos(self):
        r = self._checkout(self.t_heb, aceite_termos=False)
        self.assertEqual(r.status_code, 400)
        self.assertIn('aceite_termos', r.json())
        r = self._checkout(self.t_heb, metodo='CARTAO')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(set(r.json()), {'cartao', 'endereco'})
        self.assertEqual(Matricula.objects.count(), 0)

    def test_cpf_invalido(self):
        r = self._checkout(self.t_heb, cpf='12345678900')
        self.assertEqual(r.status_code, 400)

    def test_nova_tentativa_substitui_reserva_anterior(self):
        self._checkout(self.t_heb)
        self._checkout(self.t_heb)
        self.assertEqual(Matricula.objects.filter(status='PENDENTE').count(), 1)
        self.assertEqual(self.t_heb.vagas_disponiveis(), 1)

    def test_nao_matricula_duas_vezes(self):
        self._matricula(self.t_heb)
        r = self._checkout(self.t_heb)
        self.assertEqual(r.status_code, 400)

    def test_status_expira_reserva_vencida(self):
        token = self._checkout(self.t_heb).json()['token']
        Matricula.objects.filter(token=token).update(reserva_expira_em=timezone.now() - timedelta(minutes=1))
        r = self.api.get(f'/api/matriculas/{token}/')
        self.assertEqual(r.json()['status'], 'EXPIRADA')
        self.assertIsNone(r.json()['pix'])

    def test_cancelar_e_estornar_libera_vagas(self):
        m = self._matricula(self.t_form)
        cancelar_e_estornar(m, 'pedido do aluno')
        m.refresh_from_db()
        self.assertEqual(m.status, 'CANCELADA')
        self.assertEqual(self.t_form.vagas_disponiveis(), 3)

    def test_webhook_token(self):
        self.assertTrue(webhook_autentico({'asaas-access-token': 'segredo'}))
        self.assertFalse(webhook_autentico({'asaas-access-token': 'x'}))
        self.assertEqual(self.api.post('/api/webhooks/asaas/', {}, format='json').status_code, 403)


class CatalogoApiTests(Base):
    def test_catalogo_lista_publicados_com_e_sem_turma(self):
        Curso.objects.create(nome='Aaa Sem Turma', carga_horaria=10)
        Curso.objects.create(nome='Oculto', publicado=False)
        itens = self.api.get('/api/catalogo/').json()
        self.assertEqual([i['nome'] for i in itens],
                         ['Teologia I', 'Grego Básico', 'Hebraico Básico', 'Aaa Sem Turma'])
        sem_turma = itens[-1]
        self.assertFalse(sem_turma['matriculas_abertas'])
        self.assertIsNone(sem_turma['preco'])
        self.assertIsNone(sem_turma['proxima_turma'])
        form = itens[0]
        self.assertTrue(form['matriculas_abertas'])
        self.assertEqual(form['carga_horaria'], 360)
        self.assertEqual(form['qtd_modulos'], 2)
        self.assertEqual(self.api.get('/api/catalogo/?tipo=formacao').json()[0]['tipo'], 'formacao')
        self.assertEqual(self.api.get('/api/catalogo/?tipo=curso').json()[0]['tipo'], 'curso')

    def test_detalhe_do_curso_traz_aulas_e_turmas(self):
        r = self.api.get(f'/api/cursos/{self.hebraico.slug}/').json()
        self.assertEqual([a['nome'] for a in r['aulas']], ['Alfabeto', 'Verbos'])
        turma = r['turmas'][0]
        self.assertEqual(turma['horarios'][0]['dia'], 'Segunda-feira')
        self.assertEqual(r['professor']['nome'], 'Prof. Ana')
        self.assertEqual(r['professor']['titulacao'], 'Mestre')
        self.assertEqual(r['formacoes'], [{'nome': 'Teologia I', 'slug': self.form.slug}])

    def test_curso_sem_turma_aparece_sem_turmas(self):
        self.t_gre.status = Turma.Status.RASCUNHO
        self.t_gre.save()
        r = self.api.get(f'/api/cursos/{self.grego.slug}/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['turmas'], [])

    def test_detalhe_da_formacao_traz_modulos_e_aulas(self):
        r = self.api.get(f'/api/formacoes/{self.form.slug}/').json()
        self.assertEqual([m['nome'] for m in r['modulos']], ['Hebraico Básico', 'Grego Básico'])
        self.assertEqual([a['nome'] for a in r['modulos'][0]['aulas']], ['Alfabeto', 'Verbos'])
        self.assertEqual(r['modulos'][0]['slug'], self.hebraico.slug)
        self.assertEqual([p['nome'] for p in r['professores']], ['Prof. Ana'])  # sem repetir
        self.assertEqual(r['turmas'][0]['codigo'], '2027.1')

    def test_curso_despublicado_fica_na_grade_sem_link_e_some_do_site(self):
        self.grego.publicado = False
        self.grego.save()
        r = self.api.get(f'/api/formacoes/{self.form.slug}/').json()
        self.assertEqual([m['nome'] for m in r['modulos']], ['Hebraico Básico', 'Grego Básico'])
        self.assertIsNone(r['modulos'][1]['slug'])
        self.assertEqual(r['modulos'][1]['professor'], 'Prof. Ana')
        self.assertEqual(self.api.get(f'/api/cursos/{self.grego.slug}/').status_code, 404)
        catalogo = self.api.get('/api/catalogo/').json()
        self.assertNotIn('Grego Básico', [i['nome'] for i in catalogo])
        formacao = next(i for i in catalogo if i['tipo'] == 'formacao')
        self.assertEqual(formacao['qtd_modulos'], 2)

    def test_professores_da_home_vem_da_equipe(self):
        MembroEquipe.objects.create(nome='Reitor', cargo=MembroEquipe.Cargo.REITOR)  # não dá aula nem destaque
        MembroEquipe.objects.create(nome='Destaque', cargo=MembroEquipe.Cargo.PROFESSOR, exibir_na_home=True)
        nomes = {p['nome'] for p in self.api.get('/api/professores/').json()}
        self.assertEqual(nomes, {'Prof. Ana', 'Destaque'})
        home = self.api.get('/api/professores/?home=1').json()
        self.assertEqual([p['nome'] for p in home], ['Destaque'])

    def test_turma_indisponivel_404_no_checkout(self):
        self.t_heb.status = Turma.Status.FECHADA
        self.t_heb.save()
        self.assertEqual(self.api.get(f'/api/turmas/{self.t_heb.pk}/').status_code, 404)


class AdminTelasTests(Base):
    """Toda tela do Admin (lista, inclusão, edição) abre sem erro."""

    def test_todas_as_telas_abrem(self):
        from django.contrib import admin
        from django.urls import reverse

        from accounts.models import User

        su = User.objects.create_superuser(email='adm@x.com', password='x')
        self.client.force_login(su)

        class _Req:
            user = su
        self._matricula(self.t_form)
        from matriculas.models import Mensalidade
        Mensalidade.objects.create(matricula=Matricula.objects.first(), numero=1,
                                   valor=Decimal('100'), vencimento=HOJE)
        falhas = []
        for model in admin.site._registry:
            info = (model._meta.app_label, model._meta.model_name)
            urls = [reverse('admin:%s_%s_changelist' % info)]
            if admin.site._registry[model].has_add_permission(_Req()):
                urls.append(reverse('admin:%s_%s_add' % info))
            obj = model._default_manager.first()
            if obj:
                urls.append(reverse('admin:%s_%s_change' % info, args=[obj.pk]))
            falhas += [(u, s) for u in urls
                       if (s := self.client.get(u, follow=True).status_code) != 200]
        self.assertEqual(falhas, [])
