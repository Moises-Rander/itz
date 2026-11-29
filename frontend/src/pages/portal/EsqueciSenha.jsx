import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import Campo from '@/components/forms/Campo'
import AuthCard, { Alerta } from '@/components/portal/AuthCard'
import { useEsqueciSenha } from '@/hooks/usePortal'
import { isCpfValido, maskCPF } from '@/lib/masks'

export default function EsqueciSenha() {
  const pedir = useEsqueciSenha()
  const [cpf, setCpf] = useState('')
  const [erro, setErro] = useState('')

  const submit = (e) => {
    e.preventDefault()
    setErro('')
    if (!isCpfValido(cpf)) return setErro('CPF inválido.')
    pedir.mutate({ cpf }, {
      onError: (err) => setErro(err?.response?.status === 429
        ? 'Muitos pedidos seguidos. Aguarde e tente de novo mais tarde.'
        : 'Não foi possível enviar agora. Tente novamente em instantes.'),
    })
  }

  return (
    <AuthCard
      titulo="Esqueci minha senha"
      subtitulo="Enviaremos um link para o email do seu cadastro."
      rodape={<Link to="/portal/entrar" className="font-medium text-primary hover:underline">Voltar para entrar</Link>}
    >
      {pedir.isSuccess ? (
        <Alerta tipo="info">
          Se o CPF estiver cadastrado, enviamos um link para o email do cadastro. Confira também a caixa de spam.
          Não tem mais acesso a esse email? Fale com a secretaria.
        </Alerta>
      ) : (
        <form onSubmit={submit} noValidate className="space-y-4">
          <Campo id="cpf" label="CPF" inputMode="numeric" placeholder="000.000.000-00" value={cpf} onChange={(e) => setCpf(maskCPF(e.target.value))} />
          <Alerta>{erro}</Alerta>
          <Button type="submit" className="w-full" disabled={pedir.isPending}>
            {pedir.isPending ? 'Enviando...' : 'Enviar link'}
          </Button>
        </form>
      )}
    </AuthCard>
  )
}
