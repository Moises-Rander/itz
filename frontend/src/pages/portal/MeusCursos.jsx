import { Link } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { EmptyState, ErrorState, Spinner } from '@/components/common/StateComponents'
import { SITUACAO_TURMA, STATUS_MATRICULA, Selo } from '@/components/portal/status'
import { useMatriculas } from '@/hooks/usePortal'
import { formatarBRL, formatarData, periodoLabel, tipoLabel } from '@/lib/format'

export default function MeusCursos() {
  const { data: lista, isLoading, isError, refetch } = useMatriculas()

  if (isLoading) return <Spinner />
  if (isError) return <ErrorState onRetry={refetch} />
  if (!lista.length)
    return (
      <div className="text-center">
        <EmptyState message="Você ainda não tem matrículas." />
        <Button asChild><Link to="/cursos">Ver cursos e formações</Link></Button>
      </div>
    )

  return (
    <ul className="grid gap-4 md:grid-cols-2">
      {lista.map((m) => {
        const caminho = `/${m.turma.tipo === 'formacao' ? 'formacoes' : 'cursos'}/${m.turma.slug}`
        return (
          <li key={m.id}>
            <Card className="h-full">
              <CardContent className="flex h-full flex-col gap-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-xs font-semibold uppercase tracking-wide text-primary">{tipoLabel(m.turma.tipo)}</p>
                    <Link to={caminho} className="font-semibold hover:underline">{m.turma.produto}</Link>
                    <p className="text-sm text-muted-foreground">
                      Turma {m.turma.codigo} · {periodoLabel(m.turma.inicio, m.turma.fim)}
                    </p>
                  </div>
                  <Selo status={m.status} mapa={STATUS_MATRICULA} />
                </div>
                <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
                  {m.status === 'CONFIRMADA' && (
                    <>
                      <dt className="text-muted-foreground">Situação</dt>
                      <dd>{SITUACAO_TURMA[m.situacao_turma]}</dd>
                    </>
                  )}
                  <dt className="text-muted-foreground">Matrícula</dt>
                  <dd>
                    {formatarBRL(m.valor_total)}
                    {m.parcelas > 1 && <span className="text-muted-foreground"> em {m.parcelas}x</span>}
                  </dd>
                  {m.qtd_mensalidades > 0 && (
                    <>
                      <dt className="text-muted-foreground">Mensalidades</dt>
                      <dd>{m.mensalidades.pagas} de {m.mensalidades.total} pagas · {formatarBRL(m.valor_mensalidade)}</dd>
                    </>
                  )}
                  <dt className="text-muted-foreground">
                    {m.status === 'CANCELADA' ? 'Cancelada em' : m.confirmada_em ? 'Matriculado em' : 'Iniciada em'}
                  </dt>
                  <dd>{formatarData(m.cancelada_em || m.confirmada_em || m.criada_em)}</dd>
                </dl>
                {m.status === 'PENDENTE' && (
                  <Button asChild size="sm" className="mt-auto self-start">
                    <Link to={`/matricula/status/${m.token}`}>Concluir pagamento</Link>
                  </Button>
                )}
              </CardContent>
            </Card>
          </li>
        )
      })}
    </ul>
  )
}
