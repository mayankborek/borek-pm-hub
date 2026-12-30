import { useEffect, useRef, useState, type DragEvent, type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Icon } from '@/features/client/icons';
import { MAX_UPLOAD_MB, refuseFile, size } from '@/features/dataCenter/format';
import { useAuth } from '@/features/auth/AuthContext';
import { ApiError, describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { translate } from '@/shared/prefs/translate';
import { useToast } from '@/shared/ui/Toast';
import { OfferStatusBadge } from './OfferSection';
import { OfferReview } from './OfferReview';
import { useAccepting, useReadOfferAgain, useUploadNewOffer, type Offer, type OfferStatus, type PreProject, type ReadOfferForm } from './preProjectsApi';
import '@/features/reports/reports.css'; // the spinner
import './offerUpload.css';

const STEPS = [
  ['Upload offer', 'Account Manager or Manager'],
  ['Check and send', 'Account Manager or Manager'],
  ['Accept and create project', 'Project Manager'],
  ['Project created', 'Team'],
];

/** The four steps on top of the offer pages; `current` from 1, nothing marked without it. */
export function OfferSteps({ current = 0 }: { current?: number }) {
  const { t } = usePrefs();
  return (
    <ol className="offer-steps" aria-label={t('Steps of an offer')}>
      {STEPS.map(([label, who], i) => {
        const done = i + 1 < current;
        return (
          <li key={label} className={done ? 'is-done' : i + 1 === current ? 'is-current' : undefined} aria-current={i + 1 === current ? 'step' : undefined}>
            <span>{done ? <><span aria-hidden="true">✓</span><span className="offer-sr">{t('Done')}</span></> : `0${i + 1}`}</span>
            <strong>{t(label)}</strong>
            <small>{t(who)}</small>
          </li>
        );
      })}
    </ol>
  );
}

const NOT_A_PDF = 'Upload the offer as a PDF.';

/** Why a chosen file can not be the offer, or undefined. The server checks it again. */
function refuseOffer(file: File): string | undefined {
  if (!/\.pdf$/i.test(file.name) || (file.type && file.type !== 'application/pdf')) return NOT_A_PDF;
  return refuseFile(file);
}

function uploadError(err: unknown): string {
  if (!(err instanceof ApiError)) return translate('No connection to the server. Check your connection and try again.');
  if (err.status === 403) return translate('You are not allowed to upload offers.');
  if (err.status === 409) return translate('There is an offer here already. Nothing was replaced.');
  if (err.status === 413) return translate('The file is larger than 25 MB.');
  if (err.status === 415) return translate(NOT_A_PDF);
  const issue = (err.body as { error?: { details?: { issue?: string }[] } } | undefined)?.error?.details?.[0]?.issue;
  if (err.status === 422 && issue === 'empty') return translate('The file is empty.');
  return describeApiError(err, translate('The offer could not be uploaded.'));
}

/** Step 1: drop or choose the PDF, see what was chosen, upload it. The Pre-Project is made from it (`to`: its page), or is there already (`recordId`). */
export function OfferDropZone({ to, recordId }: { to: (id: string) => string; recordId?: undefined } | { to?: undefined; recordId: string }) {
  const { t } = usePrefs();
  const toast = useToast();
  const navigate = useNavigate();
  const upload = useUploadNewOffer(recordId);
  const input = useRef<HTMLInputElement>(null);
  const submit = useRef<HTMLButtonElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [problem, setProblem] = useState('');
  const [over, setOver] = useState(false);
  const busy = upload.isPending;
  const sending = useRef(false); // `busy` is only known after the next render, a quick second click comes before

  // The element that had the focus is gone once a file is chosen.
  useEffect(() => { if (file) submit.current?.focus(); }, [file]);

  const pick = (files: File[]) => {
    if (busy || !files.length) return;
    const why = files.length > 1 ? 'Upload one offer at a time.' : refuseOffer(files[0]);
    setProblem(why ? t(why) : '');
    if (!why) setFile(files[0]);
  };
  const remove = () => {
    setFile(null);
    setProblem('');
    requestAnimationFrame(() => input.current?.focus());
  };
  const send = () => {
    if (!file || sending.current) return;
    sending.current = true;
    setProblem('');
    upload.mutate(file, {
      onSuccess: (record) => {
        // The same file again gives the record it already has.
        if (record.offer_status !== 'reading') toast.info(t(to ? 'You already uploaded this offer. This is it.' : 'This offer was already uploaded here.'));
        if (to) navigate(to(record.id));
      },
      onError: (err) => {
        setProblem(uploadError(err));
        if (err instanceof ApiError && err.status === 409) toast.error(uploadError(err)); // the page changes to that offer
      },
      onSettled: () => { sending.current = false; },
    });
  };
  const drop = {
    onDragOver: (e: DragEvent) => { e.preventDefault(); if (!busy) setOver(true); },
    onDragLeave: (e: DragEvent) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false); },
    onDrop: (e: DragEvent) => { e.preventDefault(); setOver(false); pick(Array.from(e.dataTransfer.files)); },
  };
  const chooser = (
    <input
      ref={input} type="file" accept=".pdf,application/pdf" disabled={busy} tabIndex={file ? -1 : undefined} aria-hidden={file ? true : undefined}
      aria-describedby={problem ? 'offer-problem' : undefined}
      onChange={(e) => { pick(Array.from(e.target.files ?? [])); e.target.value = ''; }}
    />
  );

  return (
    <section className="offer-upload" aria-label={t('Upload offer')} aria-busy={busy}>
      {file ? (
        <div className={`offer-drop has-file${over ? ' over' : ''}`} {...drop}>
          {chooser}
          <span className="offer-kicker">{t('Step 1')}</span>
          <p className="offer-file"><Icon name="file" /><strong>{file.name}</strong><small>{size(file.size)}</small></p>
          <div className="offer-actions">
            <button ref={submit} type="button" className="btn" disabled={busy} onClick={send}>
              {busy && <i className="rep-spin" aria-hidden="true" />}{t(busy ? 'Uploading…' : 'Upload offer')}
            </button>
            {!busy && <button type="button" className="btn secondary" onClick={() => input.current?.click()}>{t('Choose another file')}</button>}
            {!busy && <button type="button" className="btn secondary" onClick={remove}>{t('Remove')}</button>}
          </div>
        </div>
      ) : (
        <label className={`offer-drop${over ? ' over' : ''}`} {...drop}>
          {chooser}
          <span className="offer-kicker">{t('Step 1')}</span>
          <strong className="offer-title">{t('Drop the offer PDF here')}</strong>
          <span>{t('or click to choose a file')}</span>
          <small>{t('PDF, up to {n} MB', { n: MAX_UPLOAD_MB })}</small>
        </label>
      )}
      {problem && <p id="offer-problem" className="pp-error" role="alert">{problem}</p>}
    </section>
  );
}

// --- the page of an offer that is read ----------------------------------------------------------

export type UnfinishedStatus = 'reading' | 'failed' | 'draft';
export const isUnfinished = (status: OfferStatus | null | undefined): status is UnfinishedStatus => status === 'reading' || status === 'failed' || status === 'draft';

/** Reading the same file again would end the same way. */
const FINAL = ['unreadable', 'too_long', 'file_missing'];
const AI_ERROR = 'AI could not read this offer right now. Try again in a minute.';

/** An offer that AI reads, from the upload to the project made from it. `offer` is missing for a moment after the upload. */
export function ReadOffer({ record, offer, status, offline, canAdd, list, children }: { record: PreProject; offer: Offer | null; status: UnfinishedStatus | 'sent' | 'accepted'; offline: boolean; canAdd: boolean; list: string; children?: ReactNode }) {
  const { t } = usePrefs();
  const accepting = useAccepting(record.id) && status === 'sent';
  const draft = status === 'draft' ? offer?.draft : status === 'sent' || status === 'accepted' ? (offer?.form as ReadOfferForm | null) : null;
  // Until the client is confirmed, a record made from its offer is named after the file.
  const file = offer?.versions[0]?.file_name ?? (record.made_from_offer ? record.client_name : '');
  const title = draft?.client ?? (record.made_from_offer ? file : record.client_name);
  return (
    <section className="pp pm-pre" aria-label={title}>
      <Link className="pp-back" to={list}>← {t('Pre-Projects')}</Link>
      <header className="pp-head">
        <div>
          <p className="pp-eyebrow">{t('Project Offer')} · {record.code}</p>
          <h1 className="page-title" title={title}>{title}</h1>
        </div>
        <OfferStatusBadge status={accepting ? 'accepting' : status} />
      </header>
      <OfferSteps current={status === 'accepted' ? 4 : status === 'sent' ? 3 : status === 'draft' ? 2 : 1} />
      {status === 'reading' && <Reading file={file} pages={offer?.reading?.page_count ?? null} offline={offline} />}
      {status === 'failed' && offer && <Failed offer={offer} recordId={record.made_from_offer ? undefined : record.id} canAdd={canAdd} list={list} />}
      {draft && offer && <OfferReview recordId={record.id} offer={offer} draft={draft} />}
      {children}
    </section>
  );
}

function Reading({ file, pages, offline }: { file: string; pages: number | null; offline: boolean }) {
  const { t } = usePrefs();
  return (
    <section className="pp-card offer-card" role="status">
      <p className="offer-kicker">{t('Reading the offer')}</p>
      {file && <h2>{file}</h2>}
      {pages !== null && <p className="pp-muted">{t(pages === 1 ? '1 page' : '{n} pages', { n: pages })}</p>}
      <p className="offer-wait"><i className="rep-spin" aria-hidden="true" />{t('Reading the offer and building the project details…')}</p>
      {offline && <p className="pp-note">{t('The connection was lost. The offer is still being read; this page updates when the connection is back.')}</p>}
    </section>
  );
}

/** `recordId`: the Pre-Project was there before its offer, so whoever may add offers (`canAdd`) reads it again or uploads another file here. */
function Failed({ offer, recordId, canAdd, list }: { offer: Offer; recordId?: string; canAdd: boolean; list: string }) {
  const { t } = usePrefs();
  const toast = useToast();
  const me = useAuth().user?.id;
  const again = useReadOfferAgain(recordId);
  const version = offer.versions[0];
  const retryable = !FINAL.includes(offer.reading?.failure ?? '');
  // Without a record to upload to, the server knows a file again only for the person who uploaded it.
  const mine = recordId ? canAdd : version?.created_by.id === me;
  const retry = () =>
    again.mutate(offer, {
      onError: (err) => toast.error(err instanceof ApiError && err.status === 404 ? t('The stored file could not be opened. Upload the offer again.') : uploadError(err)),
    });
  const card = (
    <section className="pp-card offer-card" role="alert">
      <h2>{t('Could not read the offer')}</h2>
      <p>{t(offer.reading?.message ?? AI_ERROR)}</p>
      {retryable && !mine && !recordId && version && <p className="pp-muted">{t('{who} uploaded this offer and can have it read again.', { who: version.created_by.name })}</p>}
      <div className="pp-actions pp-left">
        {retryable && mine && <button type="button" className="btn" disabled={again.isPending} onClick={retry}>{t(again.isPending ? 'Starting again…' : 'Try again')}</button>}
        <Link className="btn secondary" to={list}>{t('Back to offers')}</Link>
      </div>
    </section>
  );
  return recordId && canAdd ? <>{card}<OfferDropZone recordId={recordId} /></> : card;
}
