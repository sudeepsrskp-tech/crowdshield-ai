import type { AxiosInstance } from 'axios'

export declare const API_BASE: string
export declare function onFlaskUnauthorized(listener: (err: unknown) => void): () => void
declare const api: AxiosInstance
export default api
