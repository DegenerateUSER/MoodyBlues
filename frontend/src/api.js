import axios from 'axios'
import { authenticatedSession, tenantFor } from './supabase'

const api = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

api.interceptors.request.use(async (config) => {
  const session = await authenticatedSession()
  config.headers.Authorization = `Bearer ${session.access_token}`
  config.headers['X-Tenant-ID'] = tenantFor(session)
  return config
})

// ──────────────── Health ────────────────
export const getHealth = () => api.get('/health')
export const getSession = () => api.get('/session')

// ──────────────── Voices ────────────────
export const getVoices = () => api.get('/voices')

// ──────────────── Tools ────────────────
export const getTools = () => api.get('/tools')

// ──────────────── Tenant ────────────────
export const getTenant = () => api.get('/tenant')
export const updateTenant = (tenant) =>
  api.put('/tenant', {
    ...tenant,
    azure_subscription_id: tenant.azure_subscription_id || null,
  })

// ──────────────── Knowledge Base ────────────────
export const getKnowledge = () => api.get('/knowledge')

export const uploadKnowledge = (file, onProgress) => {
  const formData = new FormData()
  formData.append('file', file)
  return api.post('/knowledge/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 120000,
    onUploadProgress: onProgress,
  })
}

export const deleteKnowledge = (docId) => api.delete(`/knowledge/${docId}`)

// ──────────────── Settings ────────────────
export const getSettings = () => api.get('/settings')
export const updateSettings = (settings) => api.put('/settings', settings)

// ──────────────── Conversations / Logs ────────────────
export const getConversations = (params) => api.get('/conversations', { params })

export default api
