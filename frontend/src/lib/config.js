// Configuração centralizada — lê variáveis de ambiente (VITE_*) com fallbacks.
// Facilita a atualização dos dados institucionais pelo cliente.

import heroPadrao from '@/assets/hero-campus.webp'

const env = import.meta.env

export const API_URL = env.VITE_API_URL || 'http://localhost:8000/api'

export const CONTATO = {
  email: env.VITE_CONTATO_EMAIL || 'zenaldooliveira67@gmail.com',
  telefone: env.VITE_CONTATO_TELEFONE || '(98) 98833-9224',
  whatsapp: env.VITE_CONTATO_WHATSAPP || '5598988339224',
  instagram: env.VITE_CONTATO_INSTAGRAM || 'https://instagram.com/itz',
  endereco:
    env.VITE_CONTATO_ENDERECO ||
    'Rua Transjordânia, 235 - Recanto Vinhais, São Luís - MA, 65070-616',
  // Coordenadas usadas no mapa (embed) — apontam para o local exato.
  mapaCoords: env.VITE_CONTATO_MAPA_COORDS || '-2.5196389,-44.268388',
}

export const whatsappLink = (mensagem = '') => {
  const base = `https://wa.me/${CONTATO.whatsapp}`
  return mensagem ? `${base}?text=${encodeURIComponent(mensagem)}` : base
}

export const HERO = {
  // Imagem padrão; a cadastrada no Admin (seção HERO) tem prioridade.
  imagem: heroPadrao,
  titulo: 'Instituto de Teologia Zait',
  subtitulo:
    'Formação teológica sólida, com excelência acadêmica e compromisso com a fé.',
}

export const INSTITUICAO = {
  nome: 'Instituto de Teologia Zait',
  sigla: 'ITZ',
  descricao:
    'O Instituto de Teologia Zait forma líderes e ministros com profundidade ' +
    'bíblica, rigor acadêmico e serviço à comunidade.',
}
