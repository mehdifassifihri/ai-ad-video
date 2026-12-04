import { createContext, useContext } from 'react'

export type Toast = { id: number; text: string; tone: 'ok' | 'error' }
export const ToastContext = createContext<(text: string, tone?: Toast['tone']) => void>(() => {})
export const useToast = () => useContext(ToastContext)
