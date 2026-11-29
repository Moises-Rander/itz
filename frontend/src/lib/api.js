import axios from 'axios'
import { API_URL } from '@/lib/config'

// Instância central do Axios. A URL base vem de VITE_API_URL.
// withCredentials: o portal do aluno usa a sessão em cookie (HttpOnly) da API.
export const api = axios.create({
  baseURL: API_URL,
  headers: { 'Content-Type': 'application/json' },
  withCredentials: true,
})

// CSRF: o cookie é da API (outro subdomínio), então o front não consegue lê-lo;
// o token vem de /portal/csrf/ e vai no header das requisições que alteram dados.
let csrfToken = null
let buscandoCsrf = null
const METODOS_SEGUROS = ['get', 'head', 'options']

async function obterCsrf(renovar = false) {
  if (renovar) csrfToken = null
  if (csrfToken) return csrfToken
  buscandoCsrf ??= axios
    .get(`${API_URL}/portal/csrf/`, { withCredentials: true })
    .then((r) => (csrfToken = r.data.csrf))
    .finally(() => (buscandoCsrf = null))
  return buscandoCsrf
}

api.interceptors.request.use(async (config) => {
  if (!METODOS_SEGUROS.includes((config.method || 'get').toLowerCase())) {
    config.headers['X-CSRFToken'] = await obterCsrf()
  }
  return config
})

// Token velho (ex.: sessão trocada no login): busca outro e repete uma vez.
api.interceptors.response.use(undefined, async (error) => {
  const { config, response } = error
  const falhaCsrf = response?.status === 403 && /csrf/i.test(response?.data?.detail || '')
  if (falhaCsrf && config && !config._repetiuCsrf) {
    config._repetiuCsrf = true
    config.headers['X-CSRFToken'] = await obterCsrf(true)
    return api(config)
  }
  return Promise.reject(error)
})

// Mensagem de erro amigável (sem expor detalhes técnicos ao usuário).
export function mensagemErro(error, fallback = 'Não foi possível carregar as informações. Tente novamente em instantes.') {
  const status = error?.response?.status
  if (status === 404) return 'Conteúdo não encontrado.'
  if (status >= 500) return 'Nossos servidores estão indisponíveis no momento. Tente novamente mais tarde.'
  return fallback
}

// Primeira mensagem de erro de um campo (ou geral) devolvida pelo DRF.
export function erroDoCampo(error, campo) {
  const valor = error?.response?.data?.[campo]
  if (Array.isArray(valor)) return String(valor[0])
  return typeof valor === 'string' ? valor : undefined
}

export default api
