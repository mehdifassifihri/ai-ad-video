import { useParams } from 'react-router'
import { JobProgress } from '../components/JobProgress'

export function JobPage() {
  const { id = '' } = useParams()
  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <h1 className="text-2xl font-semibold">Making your ads</h1>
      <p className="text-sm text-zinc-400">About 3 minutes for 5 ads. You can leave this page: the run keeps going.</p>
      <JobProgress jobId={id} />
    </div>
  )
}
