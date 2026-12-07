import type { ReactNode } from 'react'
import {
  AlertTriangle,
  Check,
  ChevronRight,
  CircleDashed,
  CircleSlash,
  Radio,
} from 'lucide-react'
export function Pill({
  children,
  tone = '',
  dot = false,
}: {
  children: ReactNode
  tone?: string
  dot?: boolean
}) {
  return (
    <span className={'pill ' + tone}>
      {dot && <i />}
      {children}
    </span>
  )
}
export function Details({
  title,
  children,
  open = false,
}: {
  title: string
  children: ReactNode
  open?: boolean
}) {
  return (
    <details open={open || undefined}>
      <summary>
        <ChevronRight size={14} />
        {title}
      </summary>
      <div className="detail-body">{children}</div>
    </details>
  )
}
export function Json({ data }: { data: unknown }) {
  return <pre>{JSON.stringify(data, null, 2)}</pre>
}
export function Notice({ children }: { children: ReactNode }) {
  return (
    <div className="notice" role="status">
      <AlertTriangle size={16} />
      <div>{children}</div>
    </div>
  )
}
export function Empty({ children }: { children: ReactNode }) {
  return (
    <p className="empty">
      <Radio size={17} />
      {children}
    </p>
  )
}
export function Outcome({
  value,
  adverse = false,
}: {
  value?: boolean | null
  adverse?: boolean
}) {
  if (value == null)
    return (
      <span className="muted inline">
        <CircleDashed size={13} />
        Unavailable
      </span>
    )
  const Icon = value ? Check : CircleSlash
  return (
    <span className={'inline ' + (adverse ? (value ? 'bad' : 'good') : '')}>
      <Icon size={14} />
      {value ? 'Yes' : 'No'}
    </span>
  )
}
