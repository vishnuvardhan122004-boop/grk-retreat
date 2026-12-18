import { Loader2, TriangleAlert } from 'lucide-react'

export const Loading = ({ label = 'Loading…' }) => (
  <div className="flex min-h-[60vh] items-center justify-center gap-3 text-neutral-400" role="status"><Loader2 className="animate-spin" />{label}</div>
)

export const ErrorState = ({ message, onRetry }) => (
  <div className="flex min-h-[60vh] flex-col items-center justify-center gap-4 px-5 text-center" role="alert">
    <TriangleAlert className="text-gold" size={36} />
    <p className="max-w-md text-neutral-300">{message}</p>
    {onRetry && <button className="btn btn-line" onClick={onRetry}>Try again</button>}
  </div>
)
