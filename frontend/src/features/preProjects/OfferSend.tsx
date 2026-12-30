import { useRef, useState } from 'react';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useToast } from '@/shared/ui/Toast';
import { codeOf, offerProblem } from './offerTexts';
import { useOfferMutations, usePreProjectOptions, type Offer } from './preProjectsApi';

const SEND_PROBLEMS: Record<string, string> = {
  VERSION_CONFLICT: 'Someone else changed this offer in the meantime. It was not sent. Check it again, then send it.',
  OFFER_NOT_READY: 'The offer is not complete yet. Complete what is marked, then send it.',
  NO_PROJECT_MANAGER: 'Choose the Project Manager who gets the offer.',
  OFFER_STATUS: 'This offer can’t be sent any more. The page shows its current status.',
  OFFER_LOCKED: 'This offer can’t be sent any more. The page shows its current status.',
  VALIDATION_ERROR: 'This Project Manager can’t get the offer. Choose another one.',
};

/** Who gets the offer, and the button. The list starts with the assigned one, else with the suggested one (CR 1), else empty; what the user picks stays. Nobody is assigned before the button is pressed. */
export function OfferSend({ recordId, offer, editing }: { recordId: string; offer: Offer; editing: boolean }) {
  const { t } = usePrefs();
  const toast = useToast();
  const { send } = useOfferMutations(recordId);
  const options = usePreProjectOptions();
  const [chosen, setChosen] = useState<string | null>(null);
  const sending = useRef(false);
  const { project_manager: assigned, suggested_project_manager: idea } = offer.assignment ?? {};
  const active = options.data?.project_managers;
  // Only somebody who can get the offer is suggested, and only while nobody is assigned.
  const suggested = !assigned && idea && active?.some((p) => p.id === idea.id) ? idea : null;
  const inactive = !!assigned && !!active && !active.some((p) => p.id === assigned.id);
  const people = assigned && !active?.some((p) => p.id === assigned.id) ? [assigned, ...(active ?? [])] : (active ?? []);
  // Somebody who was picked and is not in the list any more is not replaced by anybody: the user chooses again.
  const value = chosen === null ? (assigned ?? suggested)?.id ?? '' : people.some((p) => p.id === chosen) ? chosen : '';
  const recipient = people.find((p) => p.id === value);
  const refused = inactive && value === assigned.id;
  const ready = !editing && offer.can_send && !!recipient && !refused;

  const submit = () => {
    if (!ready || sending.current) return;
    sending.current = true;
    setChosen(recipient.id); // confirmed: a reload after a refusal does not put somebody else here
    send.mutate({ version: offer.version, project_manager_id: recipient.id }, {
      onSuccess: () => toast.success(t('Project offer sent to {name}.', { name: recipient.name })),
      onError: (err) => {
        if (codeOf(err) === 'VALIDATION_ERROR') void options.refetch();
        toast.error(offerProblem(err, SEND_PROBLEMS, 'The offer could not be sent. Try again.'));
      },
      onSettled: () => { sending.current = false; },
    });
  };
  const hint = editing ? 'Save or cancel your changes first.' : !offer.can_send ? 'Complete what is missing, then you can send the offer.' : !recipient ? 'Choose the Project Manager who gets the offer.' : '';

  return (
    <div className="offer-send pp-form">
      <label>{t('Project Manager')}
        <select className="input" value={value} disabled={send.isPending} onChange={(e) => setChosen(e.target.value)}>
          <option value="">{t('Choose a Project Manager')}</option>
          {people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
      </label>
      {options.isError && <p className="pp-muted">{t('The Project Managers could not be loaded.')} <button type="button" className="pp-link" onClick={() => void options.refetch()}>{t('Try again')}</button></p>}
      {refused && <span className="offer-flag">{t('Not active any more')}</span>}
      {suggested && <p className="pp-muted">{t('Suggested: {name} leads the most projects of this client.', { name: suggested.name })}{value !== suggested.id && <> <button type="button" className="pp-link" disabled={send.isPending} onClick={() => setChosen(suggested.id)}>{t('Select {name}', { name: suggested.name })}</button></>}</p>}
      {recipient && !refused && <p className="pp-muted">{t('{name} gets the offer and a notification. After that, nobody can change it.', { name: recipient.name })}</p>}
      <button type="button" className="btn" disabled={!ready || send.isPending} aria-describedby={hint ? 'offer-send-hint' : undefined} onClick={submit}>{t(send.isPending ? 'Sending…' : 'Send project offer to Project Manager')}</button>
      {hint && <p id="offer-send-hint" className="pp-muted">{t(hint)}</p>}
    </div>
  );
}
