import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import { ApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ErrorState } from '@/shared/ui/States';
import { ChatPanel } from './ChatPanel';
import { useDocuments } from './dataCenterApi';
import { DocumentsPanel } from './DocumentsPanel';
import { useMessages } from './messagesApi';
import './dataCenter.css';

/** Data Management Center of a project: client, lead Project Manager, Account Manager and Manager. The server decides who gets in. */
export function DataCenterPage() {
  const { projectId = '' } = useParams();
  // A new project starts with an empty search, upload list and message.
  return <DataCenter key={projectId} projectId={projectId} />;
}

function DataCenter({ projectId }: { projectId: string }) {
  const { t } = usePrefs();
  const role = useAuth().user?.role;
  const side = role === 'client' ? 'client' : 'staff';
  const [search, setSearch] = useState('');
  const query = useDocuments(side, projectId, search);
  const messages = useMessages(side, projectId);

  // Opened by its address on an internal project, or by someone without access (403, 404, 409).
  if ([query.error, messages.error].some((e) => e instanceof ApiError && [403, 404, 409].includes(e.status))) {
    return (
      <ErrorState
        title="The Data Management Center is not available"
        text="It is for client projects only: the client, the leading Project Manager, the Account Manager and the Manager."
      />
    );
  }

  return (
    <div className="dmc">
      <h2>{t('Data Management Center')}</h2>
      {role !== 'pm' && <p className="dmc-intro">{t('Share documents with your project team and talk to them here.')}</p>}
      <div className="dmc-cols">
        <DocumentsPanel side={side} projectId={projectId} query={query} search={search} onSearch={setSearch} />
        <ChatPanel side={side} projectId={projectId} query={messages} />
      </div>
    </div>
  );
}
