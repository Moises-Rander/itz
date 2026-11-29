import { Navigate, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { BookOpen, LogOut, Receipt, UserRound } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/common/StateComponents'
import { useSair, useSessao } from '@/hooks/usePortal'
import { cn } from '@/lib/utils'

const ABAS = [
  { to: '/portal', label: 'Mensalidades', Icon: Receipt, end: true },
  { to: '/portal/cursos', label: 'Meus cursos', Icon: BookOpen },
  { to: '/portal/dados', label: 'Meus dados', Icon: UserRound },
]

// Área logada: sem sessão, manda para o login e volta para cá depois.
export default function PortalLayout() {
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const { data: aluno, isLoading } = useSessao()
  const sair = useSair()

  if (isLoading) return <Spinner />
  if (!aluno) return <Navigate to={`/portal/entrar?voltar=${encodeURIComponent(pathname)}`} replace />

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6 lg:px-8">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-primary">Portal do aluno</p>
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Olá, {aluno.nome}!</h1>
        </div>
        <Button variant="outline" size="sm" disabled={sair.isPending}
          onClick={() => sair.mutate(undefined, { onSuccess: () => navigate('/portal/entrar', { replace: true }) })}>
          <LogOut className="mr-1 h-4 w-4" /> Sair
        </Button>
      </div>
      <nav className="-mx-4 mb-6 flex gap-1 overflow-x-auto border-b px-4 sm:mx-0 sm:px-0">
        {ABAS.map(({ to, label, Icon, end }) => (
          <NavLink key={to} to={to} end={end}
            className={({ isActive }) => cn(
              '-mb-px flex shrink-0 items-center gap-2 border-b-2 px-3 py-2.5 text-sm font-medium transition-colors',
              isActive ? 'border-primary text-primary' : 'border-transparent text-muted-foreground hover:text-foreground'
            )}>
            <Icon className="h-4 w-4" /> {label}
          </NavLink>
        ))}
      </nav>
      <Outlet />
    </div>
  )
}
