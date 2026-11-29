import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, CreditCard, Lock, LogIn, QrCode, Tag, UserRound } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Separator } from '@/components/ui/separator'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Spinner } from '@/components/common/StateComponents'
import Campo from '@/components/forms/Campo'
import CamposCartao, {
  CARTAO_VAZIO,
  ENDERECO_VAZIO,
  cartaoParaApi,
  validarCartao,
} from '@/components/pagamento/CamposCartao'
import { useTurma } from '@/hooks/useCatalogo'
import { useFinalizarMatricula, usePreco } from '@/hooks/useCheckout'
import { useSair, useSessao } from '@/hooks/usePortal'
import { formatarBRL, periodoLabel, tipoLabel } from '@/lib/format'
import { apenasDigitos, isCpfValido, isEmailValido, maskCPF, maskTelefone } from '@/lib/masks'
import { cn } from '@/lib/utils'

const container = 'mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8'

// Achata os erros do DRF ({aluno: {cpf: [...]}, cartao: {nome: [...]}}) nos ids
// dos campos do formulário ({cpf: '...', nome_cartao: '...'}).
function errosDaApi(data) {
  const saida = {}
  const copiar = (obj, renomear = {}) =>
    Object.entries(obj || {}).forEach(([chave, valor]) => {
      if (Array.isArray(valor)) saida[renomear[chave] || chave] = String(valor[0])
    })
  const { aluno, cartao, endereco, ...resto } = data || {}
  delete resto.cpf_cadastrado
  copiar(aluno)
  copiar(endereco)
  if (Array.isArray(cartao)) saida.numero = String(cartao[0])
  else copiar(cartao, { nome: 'nome_cartao' })
  copiar(resto)
  return saida
}

const NOMES_FORMAS = { PIX: 'PIX', BOLETO: 'boleto', CARTAO: 'cartão' }
const nomesFormas = (formas = ['PIX', 'BOLETO', 'CARTAO']) => {
  const n = formas.map((f) => NOMES_FORMAS[f])
  return n.length > 1 ? `${n.slice(0, -1).join(', ')} ou ${n.at(-1)}` : n[0]
}

function Resumo({ turma, preco, parcelas, metodo }) {
  const opcao = preco?.parcelamento?.[parcelas - 1]
  const total = metodo === 'CARTAO' && opcao ? opcao.valor_total : preco?.valor_a_vista
  const mensalidade = preco?.mensalidade
  const restantes = mensalidade?.quantidade || 0
  return (
    <Card className="lg:sticky lg:top-24">
      <CardContent className="space-y-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-primary">
            {tipoLabel(turma.produto.tipo)}
          </p>
          <h2 className="text-lg font-semibold">{turma.produto.nome}</h2>
          <p className="text-sm text-muted-foreground">
            Turma {turma.codigo} · {periodoLabel(turma.inicio, turma.fim)}
          </p>
        </div>
        <Separator />
        {preco ? (
          <dl className="space-y-2 text-sm">
            <div className="flex justify-between">
              <dt>Matrícula</dt>
              <dd>{formatarBRL(preco.valor_original)}</dd>
            </div>
            {Number(preco.desconto_promocao) > 0 && (
              <div className="flex justify-between text-primary">
                <dt>{preco.promocao || 'Promoção'}</dt><dd>− {formatarBRL(preco.desconto_promocao)}</dd>
              </div>
            )}
            {Number(preco.desconto_cupom) > 0 && (
              <div className="flex justify-between text-primary">
                <dt>Cupom {preco.cupom}</dt><dd>− {formatarBRL(preco.desconto_cupom)}</dd>
              </div>
            )}
            <Separator />
            <div className="flex justify-between text-base font-bold">
              <dt>{mensalidade ? 'Pagar agora' : 'Total'}</dt><dd>{formatarBRL(total)}</dd>
            </div>
            {metodo === 'CARTAO' && opcao && opcao.parcelas > 1 && (
              <p className="text-right text-muted-foreground">
                {opcao.parcelas}x de {formatarBRL(opcao.valor_parcela)}
                {opcao.com_juros ? ' (com juros)' : ' sem juros'}
              </p>
            )}
            {restantes > 0 && (
              <div className="rounded-md bg-muted/60 p-3 text-muted-foreground">
                Depois: <strong className="text-foreground">
                  {restantes} {restantes === 1 ? 'mensalidade' : 'mensalidades'} de {formatarBRL(mensalidade.valor)}
                </strong>, uma por mês a partir do 2º mês de aula, pagas pelo portal do aluno
                ({nomesFormas(mensalidade.formas)}).
              </div>
            )}
          </dl>
        ) : (
          <Spinner label="Calculando..." />
        )}
      </CardContent>
    </Card>
  )
}

export default function Checkout() {
  const { turmaId } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { data: turma, isLoading, isError } = useTurma(turmaId)
  const { data: logado, isLoading: carregandoSessao } = useSessao()
  const sair = useSair()

  const [cupomDigitado, setCupomDigitado] = useState('')
  const [cupom, setCupom] = useState('')
  const { data: preco, isError: cupomInvalido } = usePreco(turma?.id, cupom)
  // Se o cupom aplicado for rejeitado, recalcula sem ele.
  const { data: precoSemCupom } = usePreco(cupomInvalido ? turma?.id : null, '')
  const precoAtual = cupomInvalido ? precoSemCupom : preco

  const [aluno, setAluno] = useState({ nome: '', sobrenome: '', cpf: '', email: '', telefone: '' })
  const [senha, setSenha] = useState({ senha: '', confirmacao: '' })
  const [metodo, setMetodo] = useState('PIX')
  const [parcelas, setParcelas] = useState(1)
  // Dados do cartão: só em memória, enviados direto ao backend e descartados.
  const [cartao, setCartao] = useState(CARTAO_VAZIO)
  const [endereco, setEndereco] = useState(ENDERECO_VAZIO)
  const [aceite, setAceite] = useState(false)
  const [erros, setErros] = useState({})
  const [erroGeral, setErroGeral] = useState('')
  const [cpfCadastrado, setCpfCadastrado] = useState(false)
  const finalizar = useFinalizarMatricula()

  if (isLoading || carregandoSessao) return <div className={container}><Spinner label="Carregando turma..." /></div>
  if (isError || !turma)
    return (
      <div className={`${container} text-center`}>
        <h1 className="text-2xl font-bold">Turma indisponível</h1>
        <p className="mt-2 text-muted-foreground">
          As matrículas desta turma foram encerradas ou as vagas acabaram.
        </p>
        <Button asChild className="mt-6"><Link to="/cursos">Ver turmas abertas</Link></Button>
      </div>
    )

  const voltarPara = `/${turma.produto.tipo === 'formacao' ? 'formacoes' : 'cursos'}/${turma.produto.slug}`
  const entrarUrl = `/portal/entrar?voltar=${encodeURIComponent(`/matricula/${turma.id}`)}`
  // Matrícula gratuita (taxa 0 ou cupom de 100%): confirma sem pagamento.
  const gratuita = !!precoAtual && Number(precoAtual.valor_a_vista) === 0
  // Formas aceitas pelo curso/formação; a escolhida cai na primeira aceita.
  const formas = precoAtual?.formas_pagamento || ['PIX', 'CARTAO']
  const metodoAtivo = formas.includes(metodo) ? metodo : formas[0]
  const metodoEfetivo = gratuita ? 'PIX' : metodoAtivo
  const set = (setter, campo, mascara) => (e) => {
    const valor = mascara ? mascara(e.target.value) : e.target.value
    setter((s) => ({ ...s, [campo]: valor }))
    setErros((x) => ({ ...x, [campo]: undefined }))
  }

  const validar = () => {
    const e = metodoEfetivo === 'CARTAO' ? validarCartao(cartao, endereco) : {}
    if (!logado) {
      if (!aluno.nome.trim()) e.nome = 'Informe seu nome.'
      if (!aluno.sobrenome.trim()) e.sobrenome = 'Informe seu sobrenome.'
      if (!isCpfValido(aluno.cpf)) e.cpf = 'CPF inválido.'
      if (!isEmailValido(aluno.email)) e.email = 'Email inválido.'
      if (![10, 11].includes(apenasDigitos(aluno.telefone).length)) e.telefone = 'Informe o telefone com DDD.'
      if (senha.senha.length < 8) e.senha = 'Use pelo menos 8 caracteres.'
      else if (senha.senha !== senha.confirmacao) e.confirmacao = 'As senhas não conferem.'
    }
    if (!aceite) e.aceite_termos = 'É preciso aceitar os termos.'
    setErros(e)
    return Object.keys(e).length === 0
  }

  const submit = (ev) => {
    ev.preventDefault()
    setErroGeral('')
    setCpfCadastrado(false)
    if (!validar()) return
    const payload = {
      turma: turma.id,
      ...(!logado && { aluno, senha: senha.senha }),
      metodo: metodoEfetivo,
      parcelas: metodoEfetivo === 'CARTAO' ? parcelas : 1,
      codigo_cupom: cupomInvalido ? '' : cupom,
      aceite_termos: aceite,
      ...(metodoEfetivo === 'CARTAO' && { cartao: cartaoParaApi(cartao), endereco }),
    }
    // Aluno novo sai do checkout já logado no portal (mesmo se o pagamento falhar).
    const atualizarSessao = () => queryClient.invalidateQueries({ queryKey: ['portal'] })
    finalizar.mutate(payload, {
      onSuccess: (m) => {
        setCartao(CARTAO_VAZIO)
        atualizarSessao()
        navigate(`/matricula/status/${m.token}`, { replace: true })
      },
      onError: (err) => {
        atualizarSessao()
        const status = err?.response?.status
        if (status === 400) {
          const data = err.response.data
          const e = errosDaApi(data)
          if (data?.cpf_cadastrado) {
            setCpfCadastrado(true)
            delete e.cpf
          }
          setErros(e)
          setErroGeral(e.turma || e.non_field_errors || e.detail ||
            (data?.cpf_cadastrado ? '' : 'Confira os campos destacados.'))
        } else if (status === 429) {
          setErroGeral('Muitas tentativas seguidas. Aguarde alguns minutos e tente de novo.')
        } else {
          setErroGeral(
            err?.response?.data?.detail ||
              'Não foi possível concluir agora. Nenhum valor foi cobrado; tente novamente.'
          )
        }
      },
    })
  }

  const opcoes = precoAtual?.parcelamento || []
  const maxParcelas = opcoes.length

  return (
    <div className={container}>
      <Button asChild variant="ghost" size="sm" className="mb-4">
        <Link to={voltarPara}><ArrowLeft className="mr-1 h-4 w-4" /> Voltar</Link>
      </Button>
      <h1 className="mb-8 text-3xl font-bold tracking-tight">Matrícula</h1>

      <div className="grid gap-8 lg:grid-cols-[1fr_360px]">
        <form onSubmit={submit} noValidate className="space-y-6">
          {logado ? (
            <Card>
              <CardContent className="flex flex-wrap items-center justify-between gap-4">
                <div className="flex items-center gap-3">
                  <UserRound className="h-9 w-9 rounded-full bg-primary/10 p-2 text-primary" />
                  <div>
                    <p className="font-semibold">{logado.nome} {logado.sobrenome}</p>
                    <p className="text-sm text-muted-foreground">CPF {logado.cpf} · {logado.email}</p>
                  </div>
                </div>
                <div className="flex gap-2 text-sm">
                  <Button asChild variant="ghost" size="sm"><Link to="/portal/dados">Editar dados</Link></Button>
                  <Button type="button" variant="ghost" size="sm" disabled={sair.isPending} onClick={() => sair.mutate()}>
                    Não é você? Sair
                  </Button>
                </div>
              </CardContent>
            </Card>
          ) : (
            <Card>
              <CardContent className="space-y-4">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <h2 className="text-xl font-semibold">Seus dados</h2>
                  <Link to={entrarUrl} className="text-sm font-medium text-primary hover:underline">
                    Já tem cadastro? Entrar
                  </Link>
                </div>
                {cpfCadastrado && (
                  <div className="flex flex-wrap items-center justify-between gap-3 rounded-md bg-primary/10 p-3 text-sm">
                    <span>Este CPF já tem cadastro. Entre no portal do aluno para continuar a matrícula.</span>
                    <Button asChild size="sm"><Link to={entrarUrl}><LogIn className="mr-1 h-4 w-4" /> Entrar</Link></Button>
                  </div>
                )}
                <div className="grid gap-4 sm:grid-cols-2">
                  <Campo id="nome" label="Nome" autoComplete="given-name" value={aluno.nome} onChange={set(setAluno, 'nome')} erro={erros.nome} />
                  <Campo id="sobrenome" label="Sobrenome" autoComplete="family-name" value={aluno.sobrenome} onChange={set(setAluno, 'sobrenome')} erro={erros.sobrenome} />
                  <Campo id="cpf" label="CPF" inputMode="numeric" placeholder="000.000.000-00" value={aluno.cpf} onChange={set(setAluno, 'cpf', maskCPF)} erro={erros.cpf} />
                  <Campo id="telefone" label="Telefone (WhatsApp)" inputMode="tel" autoComplete="tel-national" placeholder="(00) 00000-0000" value={aluno.telefone} onChange={set(setAluno, 'telefone', maskTelefone)} erro={erros.telefone} />
                  <Campo id="email" label="Email" type="email" autoComplete="email" className="sm:col-span-2" value={aluno.email} onChange={set(setAluno, 'email')} erro={erros.email} />
                </div>
                <Separator />
                <div>
                  <h3 className="font-semibold">Crie sua senha do portal do aluno</h3>
                  <p className="text-sm text-muted-foreground">
                    No portal você acompanha suas matrículas{precoAtual?.mensalidade ? ' e paga as mensalidades' : ''}. Você entra com o CPF e esta senha.
                  </p>
                </div>
                <div className="grid gap-4 sm:grid-cols-2">
                  <Campo id="senha" label="Senha" type="password" autoComplete="new-password" value={senha.senha} onChange={set(setSenha, 'senha')} erro={erros.senha} dica="Mínimo de 8 caracteres, não só números." />
                  <Campo id="confirmacao" label="Confirme a senha" type="password" autoComplete="new-password" value={senha.confirmacao} onChange={set(setSenha, 'confirmacao')} erro={erros.confirmacao} />
                </div>
              </CardContent>
            </Card>
          )}

          <Card>
            <CardContent className="space-y-5">
              <h2 className="text-xl font-semibold">{gratuita ? 'Confirmação' : 'Pagamento'}</h2>

              {gratuita ? (
                <p className="rounded-md bg-primary/10 p-3 text-sm">
                  A matrícula é gratuita: não há nada a pagar agora.
                  {precoAtual?.mensalidade?.quantidade > 0 && ' As mensalidades ficam no portal do aluno.'}
                </p>
              ) : (
              <div className={cn('grid gap-3', formas.length > 1 && 'sm:grid-cols-2')}>
                {[
                  { v: 'PIX', label: 'PIX', desc: 'Confirmação em segundos', Icon: QrCode },
                  { v: 'CARTAO', label: 'Cartão de crédito',
                    desc: maxParcelas > 1 ? `Em até ${maxParcelas}x` : 'À vista', Icon: CreditCard },
                ].filter(({ v }) => formas.includes(v)).map(({ v, label, desc, Icon }) => (
                  <button
                    key={v}
                    type="button"
                    onClick={() => setMetodo(v)}
                    aria-pressed={metodoAtivo === v}
                    className={cn(
                      'flex items-center gap-3 rounded-lg border p-4 text-left transition-colors',
                      metodoAtivo === v ? 'border-primary bg-primary/5 ring-1 ring-primary' : 'hover:bg-accent'
                    )}
                  >
                    <Icon className="h-6 w-6 text-primary" />
                    <span>
                      <span className="block font-medium">{label}</span>
                      <span className="block text-xs text-muted-foreground">{desc}</span>
                    </span>
                  </button>
                ))}
              </div>
              )}

              {!gratuita && metodoAtivo === 'CARTAO' && (
                <CamposCartao cartao={cartao} endereco={endereco} setCartao={setCartao} setEndereco={setEndereco} alterar={set} erros={erros}>
                  {maxParcelas > 1 && (
                    <div className="space-y-1.5 sm:col-span-6">
                      <Label>Parcelas</Label>
                      <Select value={String(parcelas)} onValueChange={(v) => setParcelas(Number(v))}>
                        <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                        <SelectContent>
                          {opcoes.map((o) => (
                            <SelectItem key={o.parcelas} value={String(o.parcelas)}>
                              {o.parcelas}x de {formatarBRL(o.valor_parcela)}
                              {o.parcelas > 1 && ` (total ${formatarBRL(o.valor_total)}${o.com_juros ? ', com juros' : ''})`}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                  )}
                </CamposCartao>
              )}

              <div className="space-y-1.5">
                <Label htmlFor="cupom">Cupom de desconto</Label>
                <div className="flex gap-2">
                  <Input id="cupom" value={cupomDigitado} onChange={(e) => setCupomDigitado(e.target.value.toUpperCase())} placeholder="Opcional" />
                  <Button type="button" variant="outline" onClick={() => setCupom(cupomDigitado.trim())}>
                    <Tag className="mr-1 h-4 w-4" /> Aplicar
                  </Button>
                </div>
                {cupom && cupomInvalido && <p className="text-xs text-destructive">Cupom inválido, expirado ou esgotado.</p>}
                {cupom && !cupomInvalido && preco?.cupom && <p className="text-xs text-primary">Cupom {preco.cupom} aplicado.</p>}
              </div>

              <label className="flex items-start gap-3 text-sm">
                <input type="checkbox" className="mt-1 h-4 w-4 accent-primary" checked={aceite} onChange={(e) => { setAceite(e.target.checked); setErros((x) => ({ ...x, aceite_termos: undefined })) }} />
                <span>
                  Li e aceito os{' '}
                  <Link to="/termos" target="_blank" className="font-medium text-primary underline">termos de matrícula, cancelamento e privacidade</Link>.
                </span>
              </label>
              {erros.aceite_termos && <p className="-mt-3 text-xs text-destructive">{erros.aceite_termos}</p>}

              {erroGeral && (
                <p className="rounded-md bg-destructive/10 p-3 text-sm text-destructive">{erroGeral}</p>
              )}

              <Button type="submit" size="lg" className="w-full" disabled={finalizar.isPending || !precoAtual}>
                <Lock className="mr-2 h-4 w-4" />
                {finalizar.isPending
                  ? 'Processando...'
                  : gratuita
                  ? 'Confirmar matrícula'
                  : metodoEfetivo === 'PIX'
                  ? 'Gerar PIX'
                  : 'Pagar com cartão'}
              </Button>
              <p className="text-center text-xs text-muted-foreground">
                Pagamento processado com segurança pelo Asaas. Não armazenamos os dados do seu cartão.
              </p>
            </CardContent>
          </Card>
        </form>

        <Resumo turma={turma} preco={precoAtual} parcelas={parcelas} metodo={metodoEfetivo} />
      </div>
    </div>
  )
}
