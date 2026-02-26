import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

// ──────────────── Health ────────────────
export const getHealth = () => api.get('/health')

// ──────────────── Voices ────────────────
export const getVoices = () => api.get('/voices')

// ──────────────── Tools ────────────────
export const getTools = () => api.get('/tools')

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
export const getConversation = (id) => api.get(`/conversations/${id}`)

export default api
