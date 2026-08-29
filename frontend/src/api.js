// api.js - Single axios instance talking to the Flask backend.
// withCredentials:true so the Flask session cookie is sent on every request
// (this is how login state is maintained between React and Flask).

import axios from 'axios'

export const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:5000'

const api = axios.create({
  baseURL: API_BASE,
  withCredentials: true,
  headers: { 'Content-Type': 'application/json' },
})

export default api
