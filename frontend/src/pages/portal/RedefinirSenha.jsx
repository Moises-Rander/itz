import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import Campo from '@/components/forms/Campo'
import AuthCard, { Alerta } from '@/components/portal/AuthCard'
import { useRedefinirSenha } from '@/hooks/usePortal'
import { erroDoCampo } from '@/lib/api'

export default function RedefinirSenha() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const redefinir = useRedefinirSenha()
  const [senha, setSenha] = useState('')
  const [confirmacao, setConfirmacao] = useState('')
  const [erro, setErro] = useState('')
  const uid = params.get('u')
  const token = params.get('t')

  const submit = (e) => {
    e.preventDefault()
    setErro('')
    if (senha.length < 8) return setErro('Use pelo menos 8 caracteres.')
    if (senha !== confirmacao) return setErro('As senhas não conferem.')
    redefinir.mutate({ uid, token, senha }, {
      onSuccess: () => navigate('/portal', { replace: true }),
      onError: (err) => setErro(
        erroDoCampo(err, 'senha') || erroDoCampo(err, 'detail') ||
        'Não foi possível salvar agora. Tente novamente em instantes.'),
    })
  }

  if (!uid || !token)
    return (
      <AuthCard titulo="Link inválido">
        <Alerta>Este link está incompleto. <Link to="/portal/esqueci-senha" className="underline">Peça um novo</Link>.</Alerta>
      </AuthCard>
    )

  return (
    <AuthCard titulo="Defina sua senha" subtitulo="Depois de salvar, você já entra no portal.">
      <form onSubmit={submit} noValidate className="space-y-4">
        <Campo id="senha" label="Nova senha" type="password" autoComplete="new-password" value={senha} onChange={(e) => setSenha(e.target.value)} dica="Mínimo de 8 caracteres, não só números." />
        <Campo id="confirmacao" label="Confirme a nova senha" type="password" autoComplete="new-password" value={confirmacao} onChange={(e) => setConfirmacao(e.target.value)} />
        <Alerta>{erro}</Alerta>
        <Button type="submit" className="w-full" disabled={redefinir.isPending}>
          {redefinir.isPending ? 'Salvando...' : 'Salvar senha'}
        </Button>
      </form>
    </AuthCard>
  )
}
