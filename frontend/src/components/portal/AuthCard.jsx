import { Card, CardContent } from '@/components/ui/card'

// Moldura das telas de acesso ao portal (entrar, esqueci/redefinir senha).
export default function AuthCard({ titulo, subtitulo, children, rodape }) {
  return (
    <div className="mx-auto max-w-md px-4 py-12 sm:py-16">
      <Card>
        <CardContent className="space-y-6 py-2">
          <div className="space-y-1 text-center">
            <p className="text-xs font-semibold uppercase tracking-wide text-primary">Portal do aluno</p>
            <h1 className="text-2xl font-bold tracking-tight">{titulo}</h1>
            {subtitulo && <p className="text-sm text-muted-foreground">{subtitulo}</p>}
          </div>
          {children}
        </CardContent>
      </Card>
      {rodape && <div className="mt-4 text-center text-sm text-muted-foreground">{rodape}</div>}
    </div>
  )
}

export function Alerta({ tipo = 'erro', children }) {
  if (!children) return null
  const cor = tipo === 'erro' ? 'bg-destructive/10 text-destructive' : 'bg-primary/10 text-foreground'
  return <p className={`rounded-md p-3 text-sm ${cor}`}>{children}</p>
}
