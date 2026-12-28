import { useRef, useState, type KeyboardEvent } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { describeDocumentError } from './describeDocumentError';
import type { Side } from './dataCenterApi';
import { refuseFile, size } from './format';
import { sendMessage } from './messagesApi';

// The backend's limits: MAX_MESSAGE, MAX_ATTACHMENTS and MAX_MESSAGE_UPLOAD_MB.
const MAX_TEXT = 10_000;
const MAX_FILES = 20;
const MAX_TOTAL = 45 * 1024 * 1024;

/** crypto.randomUUID exists on https only; this also works on a plain http address. */
const newId = () =>
  '10000000-1000-4000-8000-100000000000'.replace(/[018]/g, (c) =>
    (Number(c) ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (Number(c) / 4)))).toString(16),
  );

/** Text, chosen files and Send. What was written stays until the server has saved it. */
export function Composer({ side, projectId, onSent }: { side: Side; projectId: string; onSent: () => void }) {
  const { t } = usePrefs();
  const qc = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [text, setText] = useState('');
  const [files, setFiles] = useState<File[]>([]);
  const [percent, setPercent] = useState<number | null>(null);
  const [problem, setProblem] = useState<{ text: string; retry?: boolean } | null>(null);
  const messageId = useRef<string | null>(null);
  const sending = useRef(false); // set at once, before the next render: a second Enter does nothing
  const busy = percent !== null;
  const empty = !text.trim() && files.length === 0;

  /** Different content is a different message, so it gets its own id. */
  const changed = () => {
    messageId.current = null;
    setProblem(null);
  };

  const attach = (chosen: File[]) => {
    changed();
    const refused = chosen.filter(refuseFile);
    const all = [...files, ...chosen.filter((f) => !refuseFile(f))];
    if (all.length > MAX_FILES) return setProblem({ text: t('Attach at most {n} files.', { n: MAX_FILES }) });
    if (all.reduce((sum, f) => sum + f.size, 0) > MAX_TOTAL) {
      return setProblem({ text: t('The files of one message can have 45 MB together. Send several messages or use “Add documents”.') });
    }
    setFiles(all);
    if (refused.length > 0) setProblem({ text: refused.map((f) => `${f.name}: ${t(refuseFile(f) ?? '')}`).join(' ') });
  };

  const send = async () => {
    if (empty || sending.current) return;
    sending.current = true;
    setProblem(null);
    setPercent(0);
    messageId.current ??= newId();
    try {
      await sendMessage(qc, side, projectId, { id: messageId.current, text, files }, setPercent);
      messageId.current = null;
      setText('');
      setFiles([]);
      onSent();
    } catch (err) {
      setProblem({ text: describeDocumentError(err, 'The message could not be sent.'), retry: true });
    } finally {
      sending.current = false;
      setPercent(null);
    }
  };

  const onKeyDown = (e: KeyboardEvent) => {
    // isComposing: Enter that confirms a word in an input method, not the end of the message
    if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return;
    e.preventDefault();
    void send();
  };

  return (
    <form
      className="dmc-composer"
      onSubmit={(e) => {
        e.preventDefault();
        void send();
      }}
    >
      {problem && (
        <p className="dmc-problem" role="alert">
          {problem.text}{' '}
          {problem.retry && <button type="submit" className="dmc-link">{t('Try again')}</button>}
        </p>
      )}
      {files.length > 0 && (
        <ul className="dmc-pending" aria-label={t('Files to send')}>
          {files.map((f, i) => (
            <li key={`${i}-${f.name}`}>
              <span title={f.name}>{f.name}</span>
              <small>{size(f.size)}</small>
              <button
                type="button"
                className="dmc-link"
                disabled={busy}
                aria-label={`${t('Remove')}: ${f.name}`}
                onClick={() => {
                  changed();
                  setFiles(files.filter((x) => x !== f));
                }}
              >
                {t('Remove')}
              </button>
            </li>
          ))}
        </ul>
      )}
      {busy && files.length > 0 && <progress max={100} value={percent} aria-label={t('Uploading…')} />}
      <textarea
        value={text}
        readOnly={busy}
        maxLength={MAX_TEXT}
        rows={2}
        placeholder={t('Write a message')}
        aria-label={t('Write a message')}
        onChange={(e) => {
          changed();
          setText(e.target.value);
        }}
        onKeyDown={onKeyDown}
      />
      <div className="dmc-composer-acts">
        <input
          ref={input}
          type="file"
          multiple
          hidden
          aria-label={t('Choose files for the message')}
          onChange={(e) => {
            attach([...(e.target.files ?? [])]);
            e.target.value = ''; // so the same file can be chosen again
          }}
        />
        <button type="button" className="dmc-btn secondary" disabled={busy} onClick={() => input.current?.click()}>{t('Attach')}</button>
        <button type="submit" className="dmc-btn" disabled={busy || empty}>{t(busy ? 'Sending…' : 'Send')}</button>
      </div>
    </form>
  );
}
