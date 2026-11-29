import { useState } from 'react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { ErrorState, Spinner } from '@/components/common/StateComponents'
import Campo from '@/components/forms/Campo'
import { Alerta } from '@/components/portal/AuthCard'
import { usePerfil, useSalvarPerfil, useTrocarSenha } from '@/hooks/usePortal'
import { erroDoCampo } from '@/lib/api'
import { apenasDigitos, isEmailValido, maskTelefone } from '@/lib/masks'

function DadosPessoais({ perfil }) {
  const salvar = useSalvarPerfil()
  const [form, setForm] = useState({
    nome: perfil.nome, sobrenome: perfil.sobrenome, email: perfil.email,
    telefone: maskTelefone(perfil.telefone),
  })
  const [erros, setErros] = useState({})
  const set = (campo, mascara) => (e) => {
    const v = mascara ? mascara(e.target.value) : e.target.value
    setForm((f) => ({ ...f, [campo]: v }))
    setErros((x) => ({ ...x, [campo]: undefined }))
  }

  const submit = (e) => {
    e.preventDefault()
    const v = {}
    if (!form.nome.trim()) v.nome = 'Informe seu nome.'
    if (!form.sobrenome.trim()) v.sobrenome = 'Informe seu sobrenome.'
    if (!isEmailValido(form.email)) v.email = 'Email inválido.'
    if (![10, 11].includes(apenasDigitos(form.telefone).length)) v.telefone = 'Informe o telefone com DDD.'
    setErros(v)
    if (Object.keys(v).length) return
    salvar.mutate(form, {
      onSuccess: () => toast.success('Dados atualizados.'),
      onError: (err) => {
        const api = Object.fromEntries(['nome', 'sobrenome', 'email', 'telefone']
          .map((c) => [c, erroDoCampo(err, c)]).filter(([, m]) => m))
        if (Object.keys(api).length) setErros(api)
        else toast.error('Não foi possível salvar agora. Tente novamente.')
      },
    })
  }

  return (
    <Card>
      <CardContent>
        <form onSubmit={submit} noValidate className="space-y-4">
          <h2 className="text-lg font-semibold">Dados pessoais</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            <Campo id="nome" label="Nome" autoComplete="given-name" value={form.nome} onChange={set('nome')} erro={erros.nome} />
            <Campo id="sobrenome" label="Sobrenome" autoComplete="family-name" value={form.sobrenome} onChange={set('sobrenome')} erro={erros.sobrenome} />
            <Campo id="cpf" label="CPF" value={perfil.cpf} disabled dica="Para corrigir o CPF, fale com a secretaria." />
            <Campo id="telefone" label="Telefone (WhatsApp)" inputMode="tel" autoComplete="tel-national" value={form.telefone} onChange={set('telefone', maskTelefone)} erro={erros.telefone} />
            <Campo id="email" label="Email" type="email" autoComplete="email" className="sm:col-span-2" value={form.email} onChange={set('email')} erro={erros.email}
              dica="É para este email que enviamos lembretes, comprovantes e o link de senha." />
          </div>
          <Button type="submit" disabled={salvar.isPending}>{salvar.isPending ? 'Salvando...' : 'Salvar dados'}</Button>
        </form>
      </CardContent>
    </Card>
  )
}

function TrocarSenha() {
  const trocar = useTrocarSenha()
  const vazio = { senha_atual: '', nova_senha: '', confirmacao: '' }
  const [form, setForm] = useState(vazio)
  const [erro, setErro] = useState('')
  const set = (campo) => (e) => setForm((f) => ({ ...f, [campo]: e.target.value }))

  const submit = (e) => {
    e.preventDefault()
    setErro('')
    if (form.nova_senha.length < 8) return setErro('A nova senha precisa ter pelo menos 8 caracteres.')
    if (form.nova_senha !== form.confirmacao) return setErro('As senhas não conferem.')
    trocar.mutate({ senha_atual: form.senha_atual, nova_senha: form.nova_senha }, {
      onSuccess: () => { setForm(vazio); toast.success('Senha alterada.') },
      onError: (err) => setErro(erroDoCampo(err, 'senha_atual') || erroDoCampo(err, 'nova_senha') ||
        (err?.response?.status === 429 ? 'Muitas tentativas. Aguarde alguns minutos.' : 'Não foi possível alterar agora.')),
    })
  }

  return (
    <Card>
      <CardContent>
        <form onSubmit={submit} noValidate className="space-y-4">
          <div>
            <h2 className="text-lg font-semibold">Alterar senha</h2>
            <p className="text-sm text-muted-foreground">Ao trocar, os outros aparelhos conectados saem do portal.</p>
          </div>
          <div className="grid gap-4 sm:grid-cols-3">
            <Campo id="senha_atual" label="Senha atual" type="password" autoComplete="current-password" value={form.senha_atual} onChange={set('senha_atual')} />
            <Campo id="nova_senha" label="Nova senha" type="password" autoComplete="new-password" value={form.nova_senha} onChange={set('nova_senha')} />
            <Campo id="confirmacao_senha" label="Confirme a nova senha" type="password" autoComplete="new-password" value={form.confirmacao} onChange={set('confirmacao')} />
          </div>
          <Alerta>{erro}</Alerta>
          <Button type="submit" variant="outline" disabled={trocar.isPending}>{trocar.isPending ? 'Alterando...' : 'Alterar senha'}</Button>
        </form>
      </CardContent>
    </Card>
  )
}

export default function MeusDados() {
  const { data: perfil, isLoading, isError, refetch } = usePerfil()

  if (isLoading) return <Spinner />
  if (isError || !perfil) return <ErrorState onRetry={refetch} />
  return (
    <div className="space-y-6">
      <DadosPessoais perfil={perfil} />
      <TrocarSenha />
    </div>
  )
}
