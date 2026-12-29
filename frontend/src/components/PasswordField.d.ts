import type { ChangeEventHandler, FocusEventHandler, KeyboardEventHandler, RefObject } from 'react'

export interface PasswordFieldProps {
  id?: string
  label?: string
  value: string
  onChange: ChangeEventHandler<HTMLInputElement>
  inputRef?: RefObject<HTMLInputElement | null>
  autoComplete?: string
  required?: boolean
  keystrokeBind?: {
    onKeyDown?: KeyboardEventHandler<HTMLInputElement>
    onKeyUp?: KeyboardEventHandler<HTMLInputElement>
    onFocus?: FocusEventHandler<HTMLInputElement>
    onBlur?: FocusEventHandler<HTMLInputElement>
  }
  visible?: boolean
  onToggleVisibility?: (nextVisible: boolean) => void
  defaultVisible?: boolean
}

export default function PasswordField(props: PasswordFieldProps): JSX.Element
