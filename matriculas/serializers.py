import re

from django.conf import settings
from rest_framework import serializers

from .models import Aluno, Matricula, Mensalidade


def so_digitos(valor):
    return re.sub(r'\D', '', valor or '')


def cpf_valido(cpf):
    if len(cpf) != 11 or cpf == cpf[0] * 11:
        return False
    for i in (9, 10):
        soma = sum(int(cpf[j]) * (i + 1 - j) for j in range(i))
        if (soma * 10 % 11) % 10 != int(cpf[i]):
            return False
    return True


class AlunoSerializer(serializers.Serializer):
    nome = serializers.CharField(max_length=80)
    sobrenome = serializers.CharField(max_length=120)
    cpf = serializers.CharField(max_length=14)
    email = serializers.EmailField()
    telefone = serializers.CharField(max_length=20)

    def validate_cpf(self, valor):
        cpf = so_digitos(valor)
        if not cpf_valido(cpf):
            raise serializers.ValidationError('CPF inválido.')
        return cpf

    def validate_telefone(self, valor):
        tel = so_digitos(valor)
        if len(tel) not in (10, 11):
            raise serializers.ValidationError('Informe o telefone com DDD.')
        return tel


def validar_senha(senha, aluno=None):
    """Regras de senha do Django (tamanho mínimo, senhas comuns, só números)."""
    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError as DjangoValidationError
    try:
        validate_password(senha)
    except DjangoValidationError as exc:
        raise serializers.ValidationError(list(exc.messages)) from None
    return senha


class CartaoSerializer(serializers.Serializer):
    """Dados do cartão — usados só em memória para cobrar; nunca gravados."""

    nome = serializers.CharField(max_length=100)
    numero = serializers.CharField(max_length=23)
    mes = serializers.CharField(max_length=2)
    ano = serializers.CharField(max_length=4)
    cvv = serializers.CharField(max_length=4)

    def validate_numero(self, valor):
        numero = so_digitos(valor)
        if not 13 <= len(numero) <= 19:
            raise serializers.ValidationError('Número de cartão inválido.')
        return numero

    def validate(self, dados):
        mes, ano = so_digitos(dados['mes']), so_digitos(dados['ano'])
        if len(ano) == 2:
            ano = f'20{ano}'
        if not (mes.isdigit() and 1 <= int(mes) <= 12) or len(ano) != 4:
            raise serializers.ValidationError({'mes': 'Validade inválida.'})
        cvv = so_digitos(dados['cvv'])
        if len(cvv) not in (3, 4):
            raise serializers.ValidationError({'cvv': 'Código de segurança inválido.'})
        return {**dados, 'mes': mes.zfill(2), 'ano': ano, 'cvv': cvv}


class EnderecoSerializer(serializers.Serializer):
    """Exigido pelo Asaas para o titular do cartão."""

    cep = serializers.CharField(max_length=9)
    numero_endereco = serializers.CharField(max_length=10)

    def validate_cep(self, valor):
        cep = so_digitos(valor)
        if len(cep) != 8:
            raise serializers.ValidationError('CEP inválido.')
        return cep


class SimularPrecoSerializer(serializers.Serializer):
    turma = serializers.IntegerField()
    codigo_cupom = serializers.CharField(required=False, allow_blank=True, default='')


class CheckoutSerializer(serializers.Serializer):
    turma = serializers.IntegerField()
    # Dispensados quando o aluno já está logado no portal (o cadastro vem dele).
    aluno = AlunoSerializer(required=False)
    senha = serializers.CharField(required=False, allow_blank=True, write_only=True,
                                  trim_whitespace=False, max_length=128)
    metodo = serializers.ChoiceField(choices=(
        (Matricula.Metodo.PIX, 'PIX'), (Matricula.Metodo.CARTAO, 'Cartão de crédito')))
    parcelas = serializers.IntegerField(min_value=1, default=1)
    codigo_cupom = serializers.CharField(required=False, allow_blank=True, default='')
    cartao = CartaoSerializer(required=False)
    endereco = EnderecoSerializer(required=False)
    aceite_termos = serializers.BooleanField()

    def validate_parcelas(self, valor):
        if valor > settings.MAX_PARCELAS:
            raise serializers.ValidationError(f'Máximo de {settings.MAX_PARCELAS} parcelas.')
        return valor

    def validate_senha(self, valor):
        return validar_senha(valor) if valor else valor

    def validate_aceite_termos(self, valor):
        if not valor:
            raise serializers.ValidationError('É preciso aceitar os termos para se matricular.')
        return valor

    def validate(self, dados):
        logado = isinstance(self.context.get('aluno'), Aluno)
        if not logado and not dados.get('aluno'):
            raise serializers.ValidationError({'aluno': 'Informe os seus dados.'})
        if not logado and not dados.get('senha'):
            raise serializers.ValidationError(
                {'senha': 'Crie uma senha para acessar o portal do aluno.'})
        if dados['metodo'] == Matricula.Metodo.CARTAO:
            erros = {}
            if not dados.get('cartao'):
                erros['cartao'] = 'Informe os dados do cartão.'
            if not dados.get('endereco'):
                erros['endereco'] = 'Informe o CEP e o número do endereço do titular.'
            if erros:
                raise serializers.ValidationError(erros)
        else:
            dados['parcelas'] = 1
            dados.pop('cartao', None)
            dados.pop('endereco', None)
        return dados


class MatriculaStatusSerializer(serializers.ModelSerializer):
    """O que a página do checkout precisa para acompanhar o pagamento."""

    turma = serializers.SerializerMethodField()
    aluno_nome = serializers.CharField(source='aluno.nome', read_only=True)
    valor_parcela = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    pix = serializers.SerializerMethodField()
    motivo = serializers.SerializerMethodField()
    mensalidades = serializers.SerializerMethodField()

    class Meta:
        model = Matricula
        fields = (
            'token', 'status', 'metodo', 'parcelas', 'valor_parcela', 'valor_total',
            'reserva_expira_em', 'turma', 'aluno_nome', 'pix', 'motivo',
            'valor_mensalidade', 'qtd_mensalidades',
            'mensalidades',
        )

    def get_mensalidades(self, obj):
        if obj.status != Matricula.Status.CONFIRMADA:
            return []
        return [{'numero': m.numero, 'valor': str(m.valor), 'vencimento': m.vencimento,
                 'status': m.situacao()} for m in obj.mensalidades.all()]

    def get_turma(self, obj):
        t = obj.turma
        return {
            'id': t.pk, 'codigo': t.codigo, 'produto': t.produto.nome,
            'tipo': 'formacao' if t.is_formacao else 'curso',
            'inicio': t.inicio, 'fim': t.fim,
        }

    def get_pix(self, obj):
        if obj.metodo != Matricula.Metodo.PIX or obj.status != Matricula.Status.PENDENTE:
            return None
        return {'qrcode': obj.pix_qrcode, 'copia_cola': obj.pix_copia_cola}

    def get_motivo(self, obj):
        # Motivo de recusa do cartão (mensagem do emissor) — útil ao aluno.
        return obj.observacao if obj.status == Matricula.Status.RECUSADA else None


# ---------------------------------------------------------------------------
# Portal do aluno
# ---------------------------------------------------------------------------


class LoginSerializer(serializers.Serializer):
    cpf = serializers.CharField(max_length=14)
    senha = serializers.CharField(max_length=128, trim_whitespace=False)

    def validate_cpf(self, valor):
        return so_digitos(valor)


class EsqueciSenhaSerializer(serializers.Serializer):
    cpf = serializers.CharField(max_length=14)

    def validate_cpf(self, valor):
        return so_digitos(valor)


class RedefinirSenhaSerializer(serializers.Serializer):
    uid = serializers.CharField(max_length=64)
    token = serializers.CharField(max_length=128)
    senha = serializers.CharField(max_length=128, trim_whitespace=False)

    def validate_senha(self, valor):
        return validar_senha(valor)


class TrocarSenhaSerializer(serializers.Serializer):
    senha_atual = serializers.CharField(max_length=128, trim_whitespace=False)
    nova_senha = serializers.CharField(max_length=128, trim_whitespace=False)

    def validate_nova_senha(self, valor):
        return validar_senha(valor)


class PerfilSerializer(serializers.ModelSerializer):
    """Dados do aluno no portal. CPF não muda (é a identidade)."""

    cpf = serializers.CharField(source='cpf_formatado', read_only=True)

    class Meta:
        model = Aluno
        fields = ('nome', 'sobrenome', 'cpf', 'email', 'telefone')

    def validate_telefone(self, valor):
        return AlunoSerializer().validate_telefone(valor)


def _turma_resumo(t):
    return {
        'id': t.pk, 'codigo': t.codigo, 'produto': t.produto.nome, 'slug': t.produto.slug,
        'tipo': 'formacao' if t.is_formacao else 'curso', 'inicio': t.inicio, 'fim': t.fim,
    }


class MensalidadeSerializer(serializers.ModelSerializer):
    status = serializers.SerializerMethodField()
    status_display = serializers.SerializerMethodField()
    total = serializers.IntegerField(source='matricula.qtd_mensalidades', read_only=True)
    turma = serializers.SerializerMethodField()
    metodo_display = serializers.CharField(source='get_metodo_display', read_only=True)

    class Meta:
        model = Mensalidade
        fields = (
            'id', 'numero', 'total', 'valor', 'vencimento', 'status', 'status_display',
            'metodo', 'metodo_display', 'paga_em', 'turma',
        )

    def get_status(self, obj):
        return obj.situacao()

    def get_status_display(self, obj):
        return Mensalidade.Status(obj.situacao()).label

    def get_turma(self, obj):
        return _turma_resumo(obj.matricula.turma)


class MatriculaPortalSerializer(serializers.ModelSerializer):
    """Histórico: matrículas do aluno (confirmadas, canceladas e em andamento)."""

    turma = serializers.SerializerMethodField()
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    metodo_display = serializers.CharField(source='get_metodo_display', read_only=True)
    situacao_turma = serializers.SerializerMethodField()
    mensalidades = serializers.SerializerMethodField()

    class Meta:
        model = Matricula
        fields = (
            'id', 'token', 'status', 'status_display', 'turma', 'situacao_turma',
            'metodo', 'metodo_display', 'parcelas', 'valor_total',
            'qtd_mensalidades', 'valor_mensalidade', 'criada_em', 'confirmada_em',
            'cancelada_em', 'mensalidades',
        )

    def get_turma(self, obj):
        return _turma_resumo(obj.turma)

    def get_situacao_turma(self, obj):
        from django.utils import timezone
        hoje = timezone.localdate()
        t = obj.turma
        if t.data_fim and t.data_fim < hoje:
            return 'concluida'
        if t.data_inicio and t.data_inicio > hoje:
            return 'a_iniciar'
        return 'em_andamento'

    def get_mensalidades(self, obj):
        pagas = sum(1 for m in obj.mensalidades.all() if m.status == Mensalidade.Status.PAGA)
        return {'pagas': pagas, 'total': obj.qtd_mensalidades}


class PagarCartaoSerializer(serializers.Serializer):
    cartao = CartaoSerializer()
    endereco = EnderecoSerializer()
