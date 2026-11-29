import Campo from '@/components/forms/Campo'
import { apenasDigitos, maskCartao, maskCEP } from '@/lib/masks'

export const CARTAO_VAZIO = { nome: '', numero: '', validade: '', cvv: '' }
export const ENDERECO_VAZIO = { cep: '', numero_endereco: '' }

// Erros de preenchimento do cartão e do endereço do titular ({campo: mensagem}).
export function validarCartao(cartao, endereco) {
  const e = {}
  if (!cartao.nome.trim()) e.nome_cartao = 'Como está impresso no cartão.'
  if (apenasDigitos(cartao.numero).length < 13) e.numero = 'Número do cartão inválido.'
  if (!/^\d{2}\/\d{2}$/.test(cartao.validade)) e.validade = 'Use MM/AA.'
  if (![3, 4].includes(apenasDigitos(cartao.cvv).length)) e.cvv = 'CVV inválido.'
  if (apenasDigitos(endereco.cep).length !== 8) e.cep = 'CEP inválido.'
  if (!endereco.numero_endereco.trim()) e.numero_endereco = 'Informe o número.'
  return e
}

export function cartaoParaApi(cartao) {
  const [mes, ano] = cartao.validade.split('/')
  return { nome: cartao.nome, numero: cartao.numero, mes, ano, cvv: cartao.cvv }
}

// Campos do cartão (só em memória: enviados direto ao backend e descartados).
// `alterar(setter, campo, mascara)` devolve o onChange de cada campo.
export default function CamposCartao({ cartao, endereco, setCartao, setEndereco, alterar, erros, children }) {
  return (
    <div className="grid gap-4 sm:grid-cols-6">
      <Campo id="numero" label="Número do cartão" className="sm:col-span-6" inputMode="numeric" autoComplete="cc-number" placeholder="0000 0000 0000 0000" value={cartao.numero} onChange={alterar(setCartao, 'numero', maskCartao)} erro={erros.numero} />
      <Campo id="nome_cartao" label="Nome impresso no cartão" className="sm:col-span-6" autoComplete="cc-name" value={cartao.nome} onChange={alterar(setCartao, 'nome')} erro={erros.nome_cartao} />
      <Campo id="validade" label="Validade" className="sm:col-span-3" inputMode="numeric" autoComplete="cc-exp" placeholder="MM/AA" value={cartao.validade}
        onChange={alterar(setCartao, 'validade', (v) => apenasDigitos(v).slice(0, 4).replace(/(\d{2})(\d)/, '$1/$2'))} erro={erros.validade || erros.mes} />
      <Campo id="cvv" label="CVV" className="sm:col-span-3" inputMode="numeric" autoComplete="cc-csc" placeholder="000" value={cartao.cvv}
        onChange={alterar(setCartao, 'cvv', (v) => apenasDigitos(v).slice(0, 4))} erro={erros.cvv} />
      <Campo id="cep" label="CEP do titular" className="sm:col-span-3" inputMode="numeric" autoComplete="postal-code" placeholder="00000-000" value={endereco.cep} onChange={alterar(setEndereco, 'cep', maskCEP)} erro={erros.cep} />
      <Campo id="numero_endereco" label="Nº do endereço" className="sm:col-span-3" value={endereco.numero_endereco} onChange={alterar(setEndereco, 'numero_endereco')} erro={erros.numero_endereco} />
      {children}
    </div>
  )
}
