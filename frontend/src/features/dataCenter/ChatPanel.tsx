import { useLayoutEffect, useRef, useState } from 'react';
import { initialsOf } from '@/features/projects/MemberPicker';
import { useAuth } from '@/features/auth/AuthContext';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { useToast } from '@/shared/ui/Toast';
import { Composer } from './Composer';
import { downloadDocument, type Side } from './dataCenterApi';
import { describeDocumentError } from './describeDocumentError';
import { ROLE, size, when } from './format';
import { useOlderMessages, type MessageAttachment, type useMessages } from './messagesApi';

/** This close to the end counts as reading the newest message. */
const NEAR_END = 40;

/** The one conversation of the project: client and project team together. */
export function ChatPanel({ side, projectId, query }: { side: Side; projectId: string; query: ReturnType<typeof useMessages> }) {
  const { t } = usePrefs();
  const me = useAuth().user?.id;
  const toast = useToast();
  const older = useOlderMessages(side, projectId);
  const log = useRef<HTMLDivElement>(null);
  const atEnd = useRef(true);
  const shown = useRef<{ first?: string; last?: string; height: number }>({ height: 0 });
  const [unseen, setUnseen] = useState(false);

  const messages = query.data?.items ?? [];
  const first = messages[0]?.id;
  const last = messages.at(-1)?.id;

  const toEnd = () => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
    atEnd.current = true;
    setUnseen(false);
  };

  // Follow the conversation only while its end is in view; otherwise keep the text being read in place.
  useLayoutEffect(() => {
    const box = log.current;
    if (!box) return;
    const before = shown.current;
    if (atEnd.current) box.scrollTop = box.scrollHeight;
    else if (first !== before.first) box.scrollTop += box.scrollHeight - before.height;
    if (!atEnd.current && last !== before.last) setUnseen(true);
    shown.current = { first, last, height: box.scrollHeight };
  }, [first, last]);

  const download = (file: MessageAttachment) =>
    downloadDocument(side, projectId, { id: file.document_id, file_name: file.file_name }).catch((err) =>
      toast.error(describeDocumentError(err, 'The file could not be downloaded.')),
    );

  return (
    <section className="dmc-card dmc-chat" aria-labelledby="dmc-chat-title">
      <header className="dmc-card-head"><h3 id="dmc-chat-title">{t('Chat')}</h3></header>
      <div className="dmc-log-wrap">
        <div
          ref={log}
          className="dmc-log"
          role="log"
          aria-labelledby="dmc-chat-title"
          tabIndex={0}
          onScroll={(e) => {
            const box = e.currentTarget;
            atEnd.current = box.scrollHeight - box.scrollTop - box.clientHeight < NEAR_END;
            if (atEnd.current) setUnseen(false);
          }}
        >
          {query.isPending && <LoadingState title="Loading messages" />}
          {query.isError && !query.data && <ErrorState title="We couldn’t load the messages" onRetry={() => void query.refetch()} />}
          {query.data && messages.length === 0 && <EmptyState title="No messages yet" text="Write the first message to your project team." />}
          {query.data?.has_older && first && (
            <div className="dmc-older">
              <button
                type="button"
                className="dmc-link"
                disabled={older.isPending}
                onClick={() => older.mutate(first, { onError: (err) => toast.error(describeDocumentError(err, 'The older messages could not be loaded.')) })}
              >
                {t(older.isPending ? 'Loading' : 'Load older messages')}
              </button>
            </div>
          )}
          {messages.map((m) => (
            <article key={m.id} className={m.sender.id === me ? 'dmc-msg mine' : 'dmc-msg'}>
              <span className="dmc-avatar" aria-hidden="true">{initialsOf(m.sender.name)}</span>
              <div className="dmc-msg-main">
                <p className="dmc-msg-meta">
                  {m.sender.name} · {t(ROLE[m.sender.role])} · <time dateTime={m.created_at}>{when(m.created_at)}</time>
                </p>
                <div className="dmc-bubble">
                  {m.body && <p>{m.body}</p>}
                  {m.attachments.length > 0 && (
                    <ul>
                      {m.attachments.map((a) => (
                        <li key={a.document_id}>
                          {a.removed ? (
                            <span className="dmc-gone">{a.file_name} <small>{t('No longer available')}</small></span>
                          ) : (
                            <button type="button" className="dmc-link" aria-label={`${t('Download')}: ${a.file_name}`} onClick={() => void download(a)}>
                              {a.file_name} <small>{size(a.size_bytes)}</small>
                            </button>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            </article>
          ))}
        </div>
        {unseen && <button type="button" className="dmc-unseen" onClick={toEnd}>{t('New messages')} ↓</button>}
      </div>
      {query.data &&
        (query.data.can_send ? (
          <Composer side={side} projectId={projectId} onSent={toEnd} />
        ) : (
          <p className="dmc-hint">{t('This project is closed. New messages can not be sent.')}</p>
        ))}
    </section>
  );
}
