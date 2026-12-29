import type { ReactNode } from 'react'

export interface AlertProps {
  type?: 'info' | 'success' | 'warning' | 'danger'
  role?: string
  children?: ReactNode
}

export default function Alert(props: AlertProps): JSX.Element | null
