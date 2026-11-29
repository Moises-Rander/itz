import { useState } from 'react'
import { CalendarClock, CircleAlert, CircleCheck } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { EmptyState, ErrorState, Spinner } from '@/components/common/StateComponents'
import { Selo } from '@/components/portal/status'
import { useMensalidades } from '@/hooks/usePortal'
import { formatarBRL, formatarData } from '@/lib/format'
import { cn } from '@/lib/utils'
import PagarMensalidade from './PagarMensalidade'

const FILTROS = [
  { v: 'aberto', label: 'Em aberto', teste: (m) => ['PENDENTE', 'VENCIDA'].includes(m.status) },
  { v: 'pagas', label: 'Pagas', teste: (m) => m.status === 'PAGA' },
  { v: 'todas', label: 'Todas', teste: () => true },
]

function Resumo({ icone: Icon, titulo, valor, detalhe, destaque }) {
  return (
    <Card className={cn(destaque && 'border-destructive/40')}>
      <CardContent className="flex items-start gap-3">
        <Icon className={cn('mt-0.5 h-5 w-5 shrink-0', destaque ? 'text-destructive' : 'text-primary')} />
        <div className="min-w-0">
          <p className="text-sm text-muted-foreground">{titulo}</p>
          <p className="text-lg font-semibold">{valor}</p>
          {detalhe && <p className="truncate text-xs text-muted-foreground">{detalhe}</p>}
        </div>
      </CardContent>
    </Card>
  )
}

export default function Mensalidades() {
  const { data: lista, isLoading, isError, refetch } = useMensalidades()
  const [filtro, setFiltro] = useState('aberto')
  const [pagando, setPagando] = useState(null)

  if (isLoading) return <Spinner />
  if (isError) return <ErrorState onRetry={refetch} />
  if (!lista.length)
    return <EmptyState message="Você não tem mensalidades. Os cursos sem mensalidade aparecem em Meus cursos." />

  const vencidas = lista.filter((m) => m.status === 'VENCIDA')
  const abertas = lista.filter((m) => m.status === 'PENDENTE')
  const pagas = lista.filter((m) => m.status === 'PAGA')
  const proxima = abertas[0]
  const total = (xs) => formatarBRL(xs.reduce((s, m) => s + Number(m.valor), 0))
  const visiveis = lista.filter(FILTROS.find((f) => f.v === filtro).teste)

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-3">
        {vencidas.length > 0 ? (
          <Resumo icone={CircleAlert} destaque titulo="Vencidas" valor={total(vencidas)}
            detalhe={`${vencidas.length} ${vencidas.length === 1 ? 'mensalidade' : 'mensalidades'}`} />
        ) : (
          <Resumo icone={CircleCheck} titulo="Situação" valor="Em dia" detalhe="Nenhuma mensalidade vencida" />
        )}
        <Resumo icone={CalendarClock} titulo="Próximo vencimento"
          valor={proxima ? formatarData(proxima.vencimento) : '—'}
          detalhe={proxima ? `${formatarBRL(proxima.valor)} · ${proxima.turma.produto}` : 'Nada em aberto'} />
        <Resumo icone={CircleCheck} titulo="Pagas" valor={`${pagas.length} de ${lista.length}`} detalhe={total(pagas)} />
      </div>

      <div className="flex gap-2">
        {FILTROS.map((f) => (
          <Button key={f.v} size="sm" variant={filtro === f.v ? 'default' : 'outline'} onClick={() => setFiltro(f.v)}>
            {f.label}
          </Button>
        ))}
      </div>

      {visiveis.length === 0 ? (
        <EmptyState message={filtro === 'aberto' ? 'Tudo pago por aqui. 🎉' : 'Nenhuma mensalidade neste filtro.'} />
      ) : (
        <ul className="space-y-3">
          {visiveis.map((m) => {
            const emAberto = ['PENDENTE', 'VENCIDA'].includes(m.status)
            return (
              <li key={m.id}>
                <Card>
                  <CardContent className="flex flex-wrap items-center justify-between gap-4">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <p className="font-semibold">Mensalidade {m.numero}/{m.total}</p>
                        <Selo status={m.status} />
                      </div>
                      <p className="truncate text-sm text-muted-foreground">
                        {m.turma.produto} · Turma {m.turma.codigo}
                      </p>
                    </div>
                    <div className="flex items-center gap-6">
                      <div className="text-right text-sm">
                        <p className="font-semibold">{formatarBRL(m.valor)}</p>
                        <p className="text-muted-foreground">
                          {m.status === 'PAGA'
                            ? `Paga em ${formatarData(m.paga_em)}${m.metodo_display ? ` · ${m.metodo_display}` : ''}`
                            : `Vence em ${formatarData(m.vencimento)}`}
                        </p>
                      </div>
                      {emAberto && (
                        <Button size="sm" variant={m.status === 'VENCIDA' ? 'destructive' : 'default'} onClick={() => setPagando(m.id)}>
                          Pagar
                        </Button>
                      )}
                    </div>
                  </CardContent>
                </Card>
              </li>
            )
          })}
        </ul>
      )}

      <PagarMensalidade id={pagando} onClose={() => { setPagando(null); refetch() }} />
    </div>
  )
}
