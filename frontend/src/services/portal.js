import api from '@/lib/api'

const dados = (p) => p.then((r) => r.data)

export const sessao = () => dados(api.get('/portal/sessao/'))
export const entrar = ({ cpf, senha }) => dados(api.post('/portal/entrar/', { cpf, senha }))
export const sair = () => dados(api.post('/portal/sair/'))
export const esqueciSenha = ({ cpf }) => dados(api.post('/portal/esqueci-senha/', { cpf }))
export const redefinirSenha = (payload) => dados(api.post('/portal/redefinir-senha/', payload))

export const perfil = () => dados(api.get('/portal/perfil/'))
export const salvarPerfil = (payload) => dados(api.patch('/portal/perfil/', payload))
export const trocarSenha = (payload) => dados(api.post('/portal/senha/', payload))

export const matriculas = () => dados(api.get('/portal/matriculas/'))
export const mensalidades = () => dados(api.get('/portal/mensalidades/'))
export const mensalidade = (id) => dados(api.get(`/portal/mensalidades/${id}/`))
export const gerarPix = (id) => dados(api.post(`/portal/mensalidades/${id}/pix/`))
export const gerarBoleto = (id) => dados(api.post(`/portal/mensalidades/${id}/boleto/`))
// Atenção: contém dados de cartão — nunca registrar em log/storage.
export const pagarCartao = ({ id, ...payload }) =>
  dados(api.post(`/portal/mensalidades/${id}/cartao/`, payload))
