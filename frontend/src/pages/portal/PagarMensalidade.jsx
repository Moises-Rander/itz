import { useState } from 'react'
import { Barcode, CheckCircle2, CreditCard, ExternalLink, Loader2, QrCode } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { ErrorState, Spinner } from '@/components/common/StateComponents'
import CopyButton from '@/components/matricula/CopyButton'
import CamposCartao, {
  CARTAO_VAZIO,
  ENDERECO_VAZIO,
  cartaoParaApi,
  validarCartao,
} from '@/components/pagamento/CamposCartao'
import { Alerta } from '@/components/portal/AuthCard'
import { Selo } from '@/components/portal/status'
import { useGerarBoleto, useGerarPix, useMensalidade, usePagarCartao } from '@/hooks/usePortal'
import { erroDoCampo } from '@/lib/api'
import { formatarBRL, formatarData } from '@/lib/format'
import { cn } from '@/lib/utils'

const METODOS = [
  { v: 'PIX', label: 'PIX', Icon: QrCode },
  { v: 'BOLETO', label: 'Boleto', Icon: Barcode },
  { v: 'CARTAO', label: 'Cartão', Icon: CreditCard },
]

function mensagemFalha(err) {
  if (err?.response?.status === 429) return 'Muitas tentativas seguidas. Aguarde alguns minutos.'
  return erroDoCampo(err, 'detail') || 'Não foi possível agora. Nenhum valor foi cobrado; tente novamente.'
}

function Pix({ m }) {
  const gerar = useGerarPix()
  const pix = m.pagamento?.pix
  if (!pix)
    return (
      <div className="space-y-3">
        <p className="text-sm text-muted-foreground">Pague na hora pelo app do seu banco. A confirmação chega em segundos.</p>
        <Alerta>{gerar.isError && mensagemFalha(gerar.error)}</Alerta>
        <Button className="w-full" disabled={gerar.isPending} onClick={() => gerar.mutate(m.id)}>
          {gerar.isPending ? 'Gerando...' : 'Gerar PIX'}
        </Button>
      </div>
    )
  return (
    <div className="space-y-4 text-center">
      {pix.qrcode && (
        <img src={`data:image/png;base64,${pix.qrcode}`} alt="QR Code PIX" className="mx-auto h-52 w-52 rounded-lg border bg-white p-2" />
      )}
      <div className="text-left">
        <p className="mb-1 text-sm font-medium">PIX copia e cola</p>
        <div className="flex items-center gap-2">
          <code className="flex-1 truncate rounded bg-muted px-3 py-2 text-xs">{pix.copia_cola}</code>
          <CopyButton value={pix.copia_cola} />
        </div>
      </div>
      <p className="flex items-center justify-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" /> Aguardando o pagamento...
      </p>
    </div>
  )
}

function Boleto({ m }) {
  const gerar = useGerarBoleto()
  const linha = m.pagamento?.linha_digitavel
  const pdf = m.pagamento?.boleto_url || m.pagamento?.fatura_url
  if (!linha)
    return (
      <div className="space-y-3">
        <p className="text-sm text-muted-foreground">O boleto leva até 3 dias úteis para ser compensado depois de pago.</p>
        <Alerta>{gerar.isError && mensagemFalha(gerar.error)}</Alerta>
        <Button className="w-full" disabled={gerar.isPending} onClick={() => gerar.mutate(m.id)}>
          {gerar.isPending ? 'Gerando...' : 'Gerar boleto'}
        </Button>
      </div>
    )
  return (
    <div className="space-y-4">
      <div>
        <p className="mb-1 text-sm font-medium">Linha digitável</p>
        <div className="flex items-center gap-2">
          <code className="flex-1 break-all rounded bg-muted px-3 py-2 text-xs">{linha}</code>
          <CopyButton value={linha.replace(/\D/g, '')} />
        </div>
      </div>
      {pdf && (
        <Button asChild variant="outline" className="w-full">
          <a href={pdf} target="_blank" rel="noopener noreferrer">
            <ExternalLink className="mr-2 h-4 w-4" /> Abrir boleto
          </a>
        </Button>
      )}
      <p className="text-xs text-muted-foreground">A compensação leva até 3 dias úteis. Avisaremos por email quando o pagamento cair.</p>
    </div>
  )
}

function Cartao({ m }) {
  const pagar = usePagarCartao()
  const [cartao, setCartao] = useState(CARTAO_VAZIO)
  const [endereco, setEndereco] = useState(ENDERECO_VAZIO)
  const [erros, setErros] = useState({})
  const [erroGeral, setErroGeral] = useState('')

  const alterar = (setter, campo, mascara) => (e) => {
    const valor = mascara ? mascara(e.target.value) : e.target.value
    setter((s) => ({ ...s, [campo]: valor }))
    setErros((x) => ({ ...x, [campo]: undefined }))
  }

  const submit = (e) => {
    e.preventDefault()
    setErroGeral('')
    const v = validarCartao(cartao, endereco)
    setErros(v)
    if (Object.keys(v).length) return
    pagar.mutate({ id: m.id, cartao: cartaoParaApi(cartao), endereco }, {
      onSuccess: () => setCartao(CARTAO_VAZIO),
      onError: (err) => {
        const recusa = erroDoCampo(err, 'cartao')
        setErroGeral(recusa ? `Pagamento não aprovado: ${recusa}` : err?.response?.status === 400
          ? 'Confira os dados do cartão.' : mensagemFalha(err))
      },
    })
  }

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <CamposCartao cartao={cartao} endereco={endereco} setCartao={setCartao} setEndereco={setEndereco} alterar={alterar} erros={erros} />
      <Alerta>{erroGeral}</Alerta>
      <Button type="submit" className="w-full" disabled={pagar.isPending}>
        {pagar.isPending ? 'Processando...' : `Pagar ${formatarBRL(m.valor)} à vista`}
      </Button>
      <p className="text-center text-xs text-muted-foreground">
        Processado com segurança pelo Asaas. Não armazenamos os dados do seu cartão.
      </p>
    </form>
  )
}

// Só as formas que a formação aceita; a escolhida cai na primeira aceita.
function FormasPagamento({ m, metodo, setMetodo }) {
  const aceitas = m.pagamento?.formas || METODOS.map(({ v }) => v)
  const opcoes = METODOS.filter(({ v }) => aceitas.includes(v))
  if (!opcoes.length) return <Alerta>Nenhuma forma de pagamento disponível. Fale com a secretaria.</Alerta>
  const ativo = aceitas.includes(metodo) ? metodo : opcoes[0].v
  return (
    <>
      {opcoes.length > 1 && (
        <div className={cn('grid gap-2', opcoes.length === 3 ? 'grid-cols-3' : 'grid-cols-2')} role="tablist">
          {opcoes.map(({ v, label, Icon }) => (
            <button key={v} type="button" role="tab" aria-selected={ativo === v} onClick={() => setMetodo(v)}
              className={cn(
                'flex flex-col items-center gap-1 rounded-lg border p-3 text-sm font-medium transition-colors',
                ativo === v ? 'border-primary bg-primary/5 ring-1 ring-primary' : 'hover:bg-accent'
              )}>
              <Icon className="h-5 w-5 text-primary" /> {label}
            </button>
          ))}
        </div>
      )}
      {ativo === 'PIX' && <Pix m={m} />}
      {ativo === 'BOLETO' && <Boleto m={m} />}
      {ativo === 'CARTAO' && <Cartao m={m} />}
    </>
  )
}

function Conteudo({ id }) {
  const [metodo, setMetodo] = useState('PIX')
  const { data: m, isLoading, isError, refetch } = useMensalidade(id, { aguardandoPix: metodo === 'PIX' })

  if (isLoading) return <Spinner />
  if (isError || !m) return <ErrorState onRetry={refetch} />

  return (
    <div className="space-y-6 px-4 pb-6">
      <div className="flex items-start justify-between gap-4 rounded-lg bg-muted/60 p-4 text-sm">
        <div>
          <p className="text-2xl font-bold">{formatarBRL(m.valor)}</p>
          <p className="text-muted-foreground">Vencimento {formatarData(m.vencimento)}</p>
        </div>
        <Selo status={m.status} />
      </div>

      {m.status === 'PAGA' ? (
        <div className="space-y-2 py-6 text-center">
          <CheckCircle2 className="mx-auto h-14 w-14 text-primary" />
          <p className="text-lg font-semibold">Pagamento confirmado!</p>
          <p className="text-sm text-muted-foreground">Enviamos o comprovante para o seu email.</p>
        </div>
      ) : m.status === 'CANCELADA' ? (
        <Alerta>Esta mensalidade foi cancelada.</Alerta>
      ) : (
        <FormasPagamento m={m} metodo={metodo} setMetodo={setMetodo} />
      )}
    </div>
  )
}

export default function PagarMensalidade({ id, onClose }) {
  return (
    <Sheet open={!!id} onOpenChange={(aberto) => !aberto && onClose()}>
      <SheetContent side="right" className="w-full overflow-y-auto sm:max-w-md">
        <SheetHeader>
          <SheetTitle>Pagar mensalidade</SheetTitle>
          <SheetDescription>Escolha como prefere pagar.</SheetDescription>
        </SheetHeader>
        {id && <Conteudo key={id} id={id} />}
      </SheetContent>
    </Sheet>
  )
}
