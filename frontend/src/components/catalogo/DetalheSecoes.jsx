import { Bell, Lock, Users } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { whatsappLink } from '@/lib/config'
import TurmaOferta from '@/components/catalogo/TurmaOferta'
import ProfessoresGrid from '@/components/catalogo/ProfessoresGrid'
import Seo from '@/components/common/Seo'

// Seções compartilhadas pelas páginas de detalhe de Curso e de Formação.
const container = 'mx-auto max-w-6xl px-4 sm:px-6 lg:px-8'

export function Cabecalho({ badge, nome, info, descricao, imagem }) {
  return (
    <section className="border-b bg-muted/40">
      <Seo titulo={nome} descricao={descricao} imagem={imagem} />
      <div className={`${container} grid gap-8 py-12 lg:grid-cols-2`}>
        <div>
          <Badge variant="secondary">{badge}</Badge>
          <h1 className="mt-3 text-3xl font-bold tracking-tight sm:text-4xl">{nome}</h1>
          <div className="mt-4 flex flex-wrap gap-x-5 gap-y-1 text-muted-foreground">{info}</div>
          {descricao && <p className="mt-5 whitespace-pre-line text-muted-foreground">{descricao}</p>}
        </div>
        {imagem && <img src={imagem} alt={nome} className="h-72 w-full rounded-2xl object-cover shadow-sm" />}
      </div>
    </section>
  )
}

// Desktop: conteúdo à esquerda; turmas e professores numa coluna à direita.
// Celular: turmas → conteúdo → professores (a matrícula fica logo no topo).
export function LayoutDetalhe({ children, turmas, professores, nome }) {
  return (
    <div className={`${container} grid gap-12 pt-12 lg:grid-cols-3 lg:grid-rows-[auto_1fr] lg:gap-x-10`}>
      <div className="lg:col-start-3 lg:row-start-1">
        <Turmas turmas={turmas} nome={nome} />
      </div>
      <div className="min-w-0 lg:col-span-2 lg:col-start-1 lg:row-span-2 lg:row-start-1">{children}</div>
      <div className="lg:col-start-3 lg:row-start-2">
        <Professores professores={professores} />
      </div>
    </div>
  )
}

// Sem turma vigente: sem preço e sem matrícula, com o "quero ser avisado".
function MatriculasFechadas({ nome }) {
  return (
    <Card>
      <CardContent className="space-y-4 text-center">
        <Lock className="mx-auto h-8 w-8 text-muted-foreground" />
        <div>
          <p className="font-semibold">Matrículas fechadas</p>
          <p className="text-sm text-muted-foreground">
            Ainda não há turma aberta. Fale com a gente e avisaremos quando abrir.
          </p>
        </div>
        <Button asChild className="w-full">
          <a href={whatsappLink(`Olá! Quero ser avisado(a) quando abrirem as matrículas de ${nome}.`)}
            target="_blank" rel="noreferrer">
            <Bell className="mr-2 h-4 w-4" /> Quero ser avisado
          </a>
        </Button>
      </CardContent>
    </Card>
  )
}

export function Turmas({ turmas, nome }) {
  return (
    <section>
      <h2 className="mb-5 flex items-center gap-2 text-xl font-bold">
        <Users className="h-5 w-5 text-primary" /> {turmas.length ? 'Turmas com matrícula aberta' : 'Matrícula'}
      </h2>
      {turmas.length === 0 ? (
        <MatriculasFechadas nome={nome} />
      ) : (
        <div className="space-y-4">
          {turmas.map((t) => <TurmaOferta key={t.id} turma={t} />)}
        </div>
      )}
    </section>
  )
}

export function Professores({ professores }) {
  if (!professores?.length) return null
  return (
    <section>
      <h2 className="mb-5 text-xl font-bold">{professores.length === 1 ? 'Professor' : 'Professores'}</h2>
      <ProfessoresGrid professores={professores} comBio coluna />
    </section>
  )
}
