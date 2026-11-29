// Rótulos e cores dos status de mensalidade e matrícula no portal.
export const STATUS_MENSALIDADE = {
  PENDENTE: { label: 'Em aberto', classe: 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300' },
  VENCIDA: { label: 'Vencida', classe: 'bg-red-100 text-red-800 dark:bg-red-500/15 dark:text-red-300' },
  PAGA: { label: 'Paga', classe: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300' },
  CANCELADA: { label: 'Cancelada', classe: 'bg-muted text-muted-foreground' },
}

export const STATUS_MATRICULA = {
  CONFIRMADA: { label: 'Confirmada', classe: STATUS_MENSALIDADE.PAGA.classe },
  PENDENTE: { label: 'Aguardando pagamento', classe: STATUS_MENSALIDADE.PENDENTE.classe },
  CANCELADA: { label: 'Cancelada', classe: STATUS_MENSALIDADE.CANCELADA.classe },
}

export const SITUACAO_TURMA = {
  a_iniciar: 'A iniciar',
  em_andamento: 'Em andamento',
  concluida: 'Concluída',
}

export function Selo({ status, mapa = STATUS_MENSALIDADE }) {
  const s = mapa[status] || { label: status, classe: 'bg-muted text-muted-foreground' }
  return (
    <span className={`inline-flex shrink-0 items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${s.classe}`}>
      {s.label}
    </span>
  )
}
