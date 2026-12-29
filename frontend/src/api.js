// api.js - Single axios instance talking to the Flask backend.
// withCredentials:true so the Flask session cookie is sent on every request.

import axios from 'axios'

export const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:5000'

const unauthorizedListeners = new Set()

export function onFlaskUnauthorized(listener) {
  unauthorizedListeners.add(listener)
  return () => unauthorizedListeners.delete(listener)
}

const api = axios.create({
  baseURL: API_BASE,
  withCredentials: true,
  headers: { 'Content-Type': 'application/json' },
})

api.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error?.response?.status
    const url = String(error?.config?.url || '')
    if (status === 401 && !url.includes('/auth/login')) {
      unauthorizedListeners.forEach((cb) => cb(error))
    }
    return Promise.reject(error)
  },
)

export default api
