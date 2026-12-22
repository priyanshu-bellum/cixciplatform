import { useEffect, useState } from 'react'
import api from '../../../lib/apiClient'

export interface AddJob { id: string; products: number; status: string }

/** Add jobs started from the drawer, followed until they finish, so the buyer sees them complete here. */
export function useAddJobs() {
  const [jobs, setJobs] = useState<AddJob[]>([])
  const pending = jobs.filter(job => !['completed', 'failed', 'cancelled'].includes(job.status)).map(job => job.id).join(',')
  useEffect(() => {
    if (!pending) return
    const timer = window.setInterval(() => {
      for (const id of pending.split(',')) {
        api.get(`/catalog/export-jobs/${id}/`).then(response => {
          setJobs(current => current.map(job => (job.id === id ? { ...job, status: String(response.data?.status || job.status) } : job)))
        }).catch(() => null)
      }
    }, 3000)
    return () => window.clearInterval(timer)
  }, [pending])
  return {
    jobs,
    track: (started: AddJob[]) => setJobs(current => [...started, ...current].slice(0, 5)),
    dismiss: () => setJobs(current => current.filter(job => !['completed', 'failed', 'cancelled'].includes(job.status))),
  }
}
