import { formatarBRL } from '@/lib/format'
import { cn } from '@/lib/utils'

const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`

// Taxa de matrícula: destaque no parcelado ("12x de R$ X") com o valor à vista
// abaixo e o preço cheio riscado se houver promoção. Formação: as mensalidades
// vêm numa linha à parte. Matrícula 0 aparece como "Matrícula gratuita".
export default function Preco({ preco, className, grande }) {
  if (!preco) return null
  const { parcelamento, mensalidade } = preco
  const destaque = cn('font-bold', grande ? 'text-2xl' : 'text-lg')
  const gratuita = Number(preco.valor_a_vista) === 0
  const temPromo = Number(preco.desconto_promocao) > 0
  return (
    <div className={cn('leading-tight', className)}>
      {mensalidade && <p className="mb-0.5 text-xs font-medium text-muted-foreground">Matrícula</p>}
      {temPromo && (
        <p className="text-xs text-muted-foreground">
          <span className="line-through">{formatarBRL(preco.valor_original)}</span>
          {preco.promocao && <span className="ml-1 font-medium text-primary">{preco.promocao}</span>}
        </p>
      )}
      {gratuita ? (
        <p className={destaque}>{mensalidade ? 'Gratuita' : 'Matrícula gratuita'}</p>
      ) : parcelamento && parcelamento.parcelas > 1 ? (
        <>
          <p className={destaque}>
            {parcelamento.parcelas}x de {formatarBRL(parcelamento.valor_parcela)}
          </p>
          <p className="text-xs text-muted-foreground">
            ou {formatarBRL(preco.valor_a_vista)} à vista
          </p>
        </>
      ) : (
        <p className={destaque}>{formatarBRL(preco.valor_a_vista)}</p>
      )}
      {mensalidade && mensalidade.quantidade > 0 && (
        <p className="mt-1.5 text-sm font-medium">
          + {plural(mensalidade.quantidade, 'mensalidade', 'mensalidades')} de {formatarBRL(mensalidade.valor)}
        </p>
      )}
    </div>
  )
}
