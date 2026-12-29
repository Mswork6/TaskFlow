import { useLocation } from 'react-router-dom'
import { InboxSection } from '../components/InboxSection'
import { WorkspacePage } from './WorkspacePages'

export function InboxPage() {
  const { state } = useLocation()
  return <WorkspacePage title="Входящие">
    {state?.unavailable && <p className="inline-notice" role="status">Доска больше недоступна.</p>}
    <InboxSection />
  </WorkspacePage>
}
