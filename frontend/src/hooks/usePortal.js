import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as portal from '@/services/portal'

// Aluno logado (ou null). Usado pelo checkout, pela navbar e pelo portal.
export const useSessao = () =>
  useQuery({
    queryKey: ['portal', 'sessao'],
    queryFn: portal.sessao,
    staleTime: 1000 * 60,
    retry: false,
    select: (d) => d.aluno,
  })

// Ao entrar/sair, tudo do portal fica desatualizado.
function useMutacaoDeSessao(fn) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['portal'] }),
  })
}

export const useEntrar = () => useMutacaoDeSessao(portal.entrar)
export const useSair = () => {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: portal.sair,
    onSuccess: () => {
      qc.removeQueries({ queryKey: ['portal'] })
      qc.setQueryData(['portal', 'sessao'], { aluno: null })
    },
  })
}
export const useRedefinirSenha = () => useMutacaoDeSessao(portal.redefinirSenha)
export const useEsqueciSenha = () => useMutation({ mutationFn: portal.esqueciSenha })

export const usePerfil = () => useQuery({ queryKey: ['portal', 'perfil'], queryFn: portal.perfil })
export const useSalvarPerfil = () => useMutacaoDeSessao(portal.salvarPerfil)
export const useTrocarSenha = () => useMutation({ mutationFn: portal.trocarSenha })

export const useMatriculas = () =>
  useQuery({ queryKey: ['portal', 'matriculas'], queryFn: portal.matriculas, staleTime: 0 })
export const useMensalidades = () =>
  useQuery({ queryKey: ['portal', 'mensalidades'], queryFn: portal.mensalidades, staleTime: 0 })

// Detalhe da mensalidade. Com `aguardandoPix`, depois que o PIX foi gerado
// consulta a cada 5 s (o backend confere com o Asaas) até o pagamento cair.
export const useMensalidade = (id, { aguardandoPix = false } = {}) =>
  useQuery({
    queryKey: ['portal', 'mensalidade', id],
    queryFn: () => portal.mensalidade(id),
    enabled: !!id,
    staleTime: 0,
    refetchInterval: (q) => {
      const m = q.state.data
      return aguardandoPix && m?.pagamento?.pix && m.status !== 'PAGA' ? 5000 : false
    },
  })

// Gera PIX/boleto ou paga no cartão; a resposta já é o detalhe atualizado.
function useAcaoMensalidade(fn) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: (detalhe) => {
      qc.setQueryData(['portal', 'mensalidade', detalhe.id], detalhe)
      if (detalhe.status === 'PAGA') qc.invalidateQueries({ queryKey: ['portal'] })
    },
  })
}

export const useGerarPix = () => useAcaoMensalidade(portal.gerarPix)
export const useGerarBoleto = () => useAcaoMensalidade(portal.gerarBoleto)
export const usePagarCartao = () => useAcaoMensalidade(portal.pagarCartao)
