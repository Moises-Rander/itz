import { useState } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { LogIn } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/common/StateComponents'
import Campo from '@/components/forms/Campo'
import AuthCard, { Alerta } from '@/components/portal/AuthCard'
import { useEntrar, useSessao } from '@/hooks/usePortal'
import { isCpfValido, maskCPF } from '@/lib/masks'

// Só caminhos internos (evita redirecionar para outro site via ?voltar=).
export function destinoSeguro(voltar) {
  return voltar && voltar.startsWith('/') && !voltar.startsWith('//') ? voltar : '/portal'
}

export default function Entrar() {
  const [params] = useSearchParams()
  const destino = destinoSeguro(params.get('voltar'))
  const navigate = useNavigate()
  const { data: aluno, isLoading } = useSessao()
  const entrar = useEntrar()
  const [cpf, setCpf] = useState('')
  const [senha, setSenha] = useState('')
  const [erro, setErro] = useState('')

  if (isLoading) return <Spinner />
  if (aluno) return <Navigate to={destino} replace />

  const submit = (e) => {
    e.preventDefault()
    setErro('')
    if (!isCpfValido(cpf)) return setErro('CPF inválido.')
    if (!senha) return setErro('Informe a senha.')
    entrar.mutate({ cpf, senha }, {
      onSuccess: () => navigate(destino, { replace: true }),
      onError: (err) => {
        const st = err?.response?.status
        setErro(st === 429
          ? 'Muitas tentativas. Aguarde alguns minutos e tente de novo.'
          : st === 400 ? 'CPF ou senha incorretos.'
          : 'Não foi possível entrar agora. Tente novamente em instantes.')
      },
    })
  }

  return (
    <AuthCard
      titulo="Entrar"
      subtitulo="Use o CPF e a senha que você criou na matrícula."
      rodape={<>Ainda não é aluno? <Link to="/cursos" className="font-medium text-primary hover:underline">Conheça os cursos</Link></>}
    >
      <form onSubmit={submit} noValidate className="space-y-4">
        <Campo id="cpf" label="CPF" inputMode="numeric" autoComplete="username" placeholder="000.000.000-00" value={cpf} onChange={(e) => setCpf(maskCPF(e.target.value))} />
        <Campo id="senha" label="Senha" type="password" autoComplete="current-password" value={senha} onChange={(e) => setSenha(e.target.value)} />
        <Alerta>{erro}</Alerta>
        <Button type="submit" className="w-full" disabled={entrar.isPending}>
          <LogIn className="mr-2 h-4 w-4" /> {entrar.isPending ? 'Entrando...' : 'Entrar'}
        </Button>
        <p className="text-center text-sm">
          <Link to="/portal/esqueci-senha" className="text-primary hover:underline">Esqueci minha senha</Link>
        </p>
      </form>
    </AuthCard>
  )
}
