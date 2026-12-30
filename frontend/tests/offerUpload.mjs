/**
 * Uploading, checking, editing, sending, finding and accepting an offer, and changing the code of its project (CR 1) in a real browser, with a mocked API: no backend, no database, no AI.
 *
 *   npm run test:offer-upload            (SHOTS=<folder> also saves screenshots; SHARD=1/3 runs a third;
 *                                         VITE_CACHE=<folder> keeps the bundled libraries for the next run)
 *
 * Needs nothing but an installed Edge or Chrome (BROWSER=<path> for another one). Vite serves the app; the
 * plugin below answers everything under /api itself, so no request can reach a server.
 */
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const dir = mkdtempSync(join(tmpdir(), 'offer-upload-'));
const shots = process.env.SHOTS;
if (shots) mkdirSync(shots, { recursive: true });

// --- the mocked API -----------------------------------------------------------------------------

const person = (id, name) => ({ id, name, email: `${id}@example.com` });
const USERS = {
  am: { ...person('am', 'Alex Account'), role: 'account_manager' },
  am2: { ...person('am2', 'Sam Second'), role: 'account_manager' },
  manager: { ...person('manager', 'Mika Manager'), role: 'manager' },
  pm: { ...person('pm', 'Pat Projects'), role: 'pm' },
  admin: { ...person('admin', 'Ada Admin'), role: 'admin' },
  pm2: { ...person('pm2', 'Lee Leads'), role: 'pm' },
  developer: { ...person('developer', 'Dev Eloper'), role: 'developer' },
};
let db;
const reset = () => {
  db = { records: [], calls: [], polls: [], sent: [], mode: '', hold: null, tab: true, notes: [], lists: [], accept: null, warnings: [], hidden: [] };
  add({ client_name: 'Nordwind AG', contact_name: 'Kim Example', account_manager: person('am', 'Alex Account'), status: 'Qualified' });
};
function add(values) {
  const n = db.records.length + 1;
  const record = {
    id: `r${n}`, code: `PP-000${n}`, client_name: '', contact_name: null, account_manager: null, project_manager: null, project_type: null, size_tier: null, status: 'New',
    decision_date: null, offer_status: null, offer_missing: true, project_id: null, updated_at: '2027-01-11T09:00:00Z', client_organisation_id: null, contact_position: null,
    problem_statement: null, second_meeting_date: null, source_ref: null, version: 1, created_at: '2027-01-11T09:00:00Z', ...values,
  };
  db.records.unshift(record);
  return record;
}
const phase = (name, start_date, end_date, page = 27, description = null) => ({ name, start_date, end_date, description, page });
const milestone = (title, phaseName, due_date, deliverable = null, page = 27) => ({ title, phase: phaseName, due_date, deliverable, page });
const DRAFT = {
  project_name: 'Acme Order Portal', client: 'Acme GmbH', summary: 'A portal where Acme’s customers order online.',
  description: 'Customers order by phone and e-mail today. The portal shows prices and stock from the ERP and passes orders on to it.', start_date: '2027-01-11', end_date: '2027-06-11',
  phases: [
    phase('Platform', '2027-01-11', '2027-03-19', 27, 'Foundation, security, first end-to-end run'), phase('Discovery', '2027-01-11', '2027-01-29', 12, 'Access, rules, reference set'),
    phase('Stage 1 · Catalogue', '2027-01-25', '2027-03-05'), phase('Stage 2 · Orders', '2027-02-22', '2027-04-09'), phase('Pilot and rollout', '2027-04-19', '2027-06-11', null),
  ],
  milestones: [
    milestone('Specification', 'Discovery', '2027-01-29', 'Specification approved', 12), milestone('Catalogue live', 'stage 1 · catalogue', '2027-03-05', 'At least 95% of products shown correctly'),
    milestone('Platform MVP', 'Platform', '2027-03-19'), milestone('Go-live', 'Pilot and rollout', '2027-05-28', 'Pilot accepted'), milestone('Handover', 'Pilot and rollout', '2027-06-11', 'Operating documents handed over', null),
  ],
  client_contacts: [{ name: 'Robin Client', role: 'Key user, purchasing' }, { name: 'Kim Muster', role: null }],
};
const GAPS = {
  ...DRAFT, project_name: null, client: null, summary: null, description: null, start_date: '2027-02-01',
  phases: [phase('Design', null, null, 5), phase('Build', '2027-05-01', '2027-04-01', 6), phase('Test', '2027-04-05', null, 7), phase('Rollout', '2027-01-20', '2027-06-30', 8)],
  milestones: [milestone('Draft ready', 'Design', null), milestone('Kick-off', null, '2027-02-03', 'Everyone has access'), milestone('Sign-off', 'Closing', '2027-06-01')],
  client_contacts: [],
};
const PHASE_DATES = 'Every phase needs a start and an end date, and the end can’t be before the start.';
const OUTSIDE = 'This date is outside the project period.';
/** As the server answers for GAPS. */
const GAPS_CHECK = {
  ready: false,
  issues: [
    ['project_name', 'missing', 'Add a project name.'], ['client', 'missing', 'Add the client.'], ['phases.0.start_date', 'missing', PHASE_DATES], ['phases.0.end_date', 'missing', PHASE_DATES],
    ['phases.1.end_date', 'before_start', PHASE_DATES], ['phases.2.end_date', 'missing', PHASE_DATES], ['milestones.0.due_date', 'missing', 'Every milestone needs a due date.'],
    ['milestones.2.phase', 'unknown_phase', 'Milestone “Sign-off”: the phase “Closing” is not in the list.'],
  ].map(([field, issue, message]) => ({ field, issue, message })),
  warnings: [['phases.3.start_date', 'outside_project', OUTSIDE], ['phases.3.end_date', 'outside_project', OUTSIDE], ['account_manager_id', 'no_account_manager', 'No Account Manager is assigned. A Manager can choose one.']]
    .map(([field, issue, message]) => ({ field, issue, message })),
};
const CLIENTS = [{ id: 'c1', name: 'Acme Group' }, { id: 'c2', name: 'Borealis AG' }];
/** The rules of the server, as far as the tests need them. */
function checkOf(d) {
  const issues = [];
  const bad = (field, issue) => issues.push({ field, issue, message: `RAW ${field}` });
  if (!d.project_name) bad('project_name', 'missing');
  if (!d.client) bad('client', 'missing');
  d.phases.forEach((p, i) => { if (!p.start_date) bad(`phases.${i}.start_date`, 'missing'); if (!p.end_date) bad(`phases.${i}.end_date`, 'missing'); });
  d.milestones.forEach((m, i) => { if (!m.due_date) bad(`milestones.${i}.due_date`, 'missing'); });
  return { ready: !issues.length, issues, warnings: [] };
}
/** PATCH: rows keep the page of the row they were, blank ones are dropped, milestones follow a renamed phase and are sorted. */
function edit(r, sent) {
  const old = r.draft;
  const bad = [];
  const say = (field, issue) => bad.push({ field, issue, message: 'RAW' });
  if (!('project_name' in sent ? sent.project_name : old.project_name)) say('project_name', 'missing');
  (sent.phases ?? old.phases).forEach((p, i) => {
    if (!p.name) return;
    for (const k of ['start_date', 'end_date']) if (!p[k]) say(`phases.${i}.${k}`, 'missing');
    if (p.start_date && p.end_date && p.end_date < p.start_date) say(`phases.${i}.end_date`, 'before_start');
  });
  (sent.milestones ?? old.milestones).forEach((m, i) => { if (m.title && !m.due_date) say(`milestones.${i}.due_date`, 'missing'); });
  if (bad.length) return bad;
  const { version, client_organisation_id: client, account_manager_id: am, ...rest } = sent;
  const d = { ...old, ...rest };
  const row = (list) => ({ saved_index: i, ...x }) => ({ ...x, page: i === null ? null : old[list][i].page });
  if (sent.phases) d.phases = sent.phases.filter((p) => p.name).map(row('phases'));
  if (sent.phases && !sent.milestones) {
    const names = Object.fromEntries(sent.phases.filter((p) => p.saved_index !== null).map((p) => [old.phases[p.saved_index].name.toLowerCase(), p.name]));
    d.milestones = old.milestones.map((m) => ({ ...m, phase: names[m.phase?.toLowerCase()] ?? null }));
  }
  if (sent.milestones) d.milestones = sent.milestones.filter((m) => m.title).map(row('milestones')).sort((a, b) => (a.due_date ?? '9').localeCompare(b.due_date ?? '9'));
  if (sent.client_contacts) d.client_contacts = sent.client_contacts.filter((c) => c.name);
  if ('client_organisation_id' in sent) r.client = CLIENTS.find((c) => c.id === client) ?? null;
  if ('account_manager_id' in sent) r.account_manager = am ? person(am, USERS[am].name) : null;
  Object.assign(r, { draft: d, check: checkOf(d), offer_version: (r.offer_version ?? 1) + 1, client_name: d.client ?? r.file });
  return null;
}
/** A record with an offer that was read, and what the server says about it. */
const checked = (draft = DRAFT, more = {}) => add({
  client_name: draft.client ?? 'offer', offer_status: 'draft', offer_missing: false, by: person('am', 'Alex Account'), account_manager: person('am', 'Alex Account'), file: 'Acme_Offer_v1.pdf', bytes: Buffer.from('%PDF-1.4 x'), draft,
  reading: { page_count: 27, pages_without_text: [], failure: null, message: null }, check: { ready: true, issues: [], warnings: [] }, client: CLIENTS[0], ...more,
});
/** AI is done with a record: what the background job of the server does. */
function finish(record, status, failure, message) {
  record.offer_status = status;
  record.reading = { page_count: 27, pages_without_text: [], failure: failure ?? null, message: message ?? null };
  if (status !== 'draft') return;
  if (!record.existing) return void (record.client_name = DRAFT.client);
  record.draft = { ...DRAFT, client: record.client_name };
  record.reading.client = DRAFT.client;
  record.check = { ready: true, issues: [], warnings: [{ field: 'client', issue: 'client_differs', message: 'RAW' }] };
}
const takes = (r, user) => r.offer_status === 'sent' && user.role === 'pm' && r.project_manager?.id === user.id;
const offerOf = (r, user) => ({
  offer: r.offer_status && {
    id: `o-${r.id}`, pre_project_id: r.id, project_id: r.project_id, status: r.offer_status, current_version: 1, version: r.offer_version ?? 1, form: ['sent', 'accepted'].includes(r.offer_status) ? r.draft ?? null : null, draft: r.offer_status === 'draft' ? r.draft ?? DRAFT : null,
    send_check: r.offer_status === 'draft' ? r.check ?? { ready: true, issues: [], warnings: [] } : null, assignment: { client_organisation: r.client ?? null, account_manager: r.account_manager, project_manager: r.project_manager, suggested_project_manager: r.idea ?? null, suggested_account_manager: r.am_idea ?? null, can_assign_account_manager: user.role === 'manager' && r.offer_status === 'draft' }, can_edit: r.offer_status === 'draft',
    reading: r.reading ?? null, team: [], can_send: r.offer_status === 'draft' && (r.check?.ready ?? true), can_accept: takes(r, user) && !r.accept_issues?.length, accept_issues: takes(r, user) ? r.accept_issues ?? [] : [], updated_at: r.updated_at,
    versions: [{ id: 'v1', number: 1, source: 'uploaded', file_name: r.file, size_bytes: 1000, created_by: r.by, created_at: r.created_at, edited_by: r.edited_by ?? null, sent_by: r.sent_by ?? null, sent_at: r.sent_at ?? null, has_phases: false }],
  },
  can_add: ['am', 'am2', 'manager'].includes(user.id) && (r.offer_missing || (!!r.existing && r.offer_status === 'failed')), missing: r.offer_missing, not_sent: false,
});

/** What the list says about an offer. */
const cardOf = (r, visible) => {
  if (!r.offer_status || !visible) return null;
  const d = ['reading', 'failed'].includes(r.offer_status) ? {} : r.draft ?? DRAFT;
  return {
    file_name: r.file ?? null, created_by: r.by ?? null, created_at: r.created_at, client: d.client ?? null, project_name: d.project_name ?? null, summary: d.summary ?? null, start_date: d.start_date ?? null, end_date: d.end_date ?? null,
    phases: d.phases?.length ?? 0, milestones: d.milestones?.length ?? 0, sent_by: r.sent_by ?? null, sent_at: r.sent_at ?? null,
  };
};
/** The delivery project made from an accepted offer. */
const projectOf = (r) => ({
  id: r.project_id, code: 'AOP', name: (r.draft ?? DRAFT).project_name, description: null, status: 'planned', start_date: (r.draft ?? DRAFT).start_date, target_end_date: (r.draft ?? DRAFT).end_date, version: 1, type: 'external',
  client_organisation: { id: 'c1', name: 'Acme Group' }, members: [{ user_id: 'pm', project_role: 'project_lead' }], made_from_offer: true, ...r.project,
});
/** An offer that was sent to a Project Manager. */
const delivered = (pm = 'pm', draft = DRAFT, more = {}) => checked(draft, { offer_status: 'sent', project_manager: person(pm, USERS[pm].name), sent_by: person('am', 'Alex Account'), sent_at: '2027-01-12T10:00:00Z', ...more });

async function answer(req, res) {
  const url = new URL(req.url, 'http://x');
  const path = url.pathname.replace('/api/v1', '');
  const user = USERS[req.headers['x-dev-user-id']];
  const chunks = [];
  for await (const c of req) chunks.push(c);
  const body = Buffer.concat(chunks);
  db.calls.push(`${req.method} ${path}`);
  if (path.endsWith('/offer') && req.method === 'GET') db.polls.push(url.search);
  const json = (value, status = 200) => {
    res.writeHead(status, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify(value));
  };
  const refuse = (status, code, message, details) => json({ error: { code, message, details }, request_id: 'req-1' }, status);
  if (path === '/auth/config') return json({ mode: 'dev' });
  if (!user) return refuse(401, 'UNAUTHENTICATED', 'Sign in.');
  if (path === '/auth/me') return json(user);
  if (path === '/me/permissions') return json({ role: user.role, permissions: { pre_projects: db.tab } });
  if (path === '/me/notifications') return json({ items: db.notes, next_cursor: null, unread_count: db.notes.filter((n) => !n.read_at).length });
  if (path === '/me/notifications/read-all') { for (const n of db.notes) n.read_at = '2027-01-13T10:00:00Z'; return json({ marked: db.notes.length }); }
  const read = /^\/me\/notifications\/(\w+)\/read$/.exec(path);
  if (read) return json(Object.assign(db.notes.find((n) => n.id === read[1]), { read_at: '2027-01-13T10:00:00Z' }));
  const made = db.records.filter((r) => r.project_id && (user.role === 'manager' || r.project_manager?.id === user.id || (user.role === 'account_manager' && !db.hidden.includes(user.id))));
  if (path === '/projects') return json({ items: made.map(projectOf), total: made.length, page: 1, page_size: 200 });
  const [, projectId, screen] = /^\/projects\/(\w+)(?:\/([\w-]+))?$/.exec(path) ?? [];
  if (projectId) {
    const r = made.find((m) => m.project_id === projectId);
    if (!r) return refuse(404, 'NOT_FOUND', 'RAW');
    const d = r.draft ?? DRAFT;
    if (!screen && req.method === 'PATCH') {
      const { version, ...change } = JSON.parse(body.toString());
      db.sent.push({ version, ...change });
      if (db.hold) await db.hold;
      const refusal = db.accept;
      db.accept = null;
      if (refusal) return refuse(...refusal);
      if (version !== projectOf(r).version) return refuse(409, 'VERSION_CONFLICT', 'RAW');
      r.project = { ...r.project, ...change, version: version + 1 };
    }
    if (!screen) return json(projectOf(r));
    if (screen === 'task-stats') return json({ today: '2027-01-13', total: 0, open: 0, completed: 0, progress_percent: null, overall_progress: null, due_this_week: 0, overdue: 0, blocked: 0, team_members: 1, team_functions: 1, next_milestone: null, by_status: [], by_priority: [] });
    if (screen === 'members') return json([{ user_id: 'pm', name: 'Pat Projects', email: 'pm@example.com', project_role: 'project_lead' }]);
    if (screen === 'stakeholders') return json(d.client_contacts.map((c, i) => ({ id: `s${i}`, name: c.name, role_title: c.role, email: null })));
    if (screen === 'tasks') return json({ items: [], total: 0, page: 1, page_size: 50 });
    if (screen === 'offer') return json({ ...offerOf(r, user), offer: { ...offerOf(r, user).offer, assignment: null } });
    if (screen === 'roadmap') {
      const of = (name) => d.milestones.filter((m) => (m.phase ?? '').toLowerCase() === (name ?? '').toLowerCase()).map((m) => ({ id: m.title, code: 'MS', name: m.title, due_date: m.due_date, deliverable: m.deliverable, status: 'planned', progress: null, owner: null, at_risk: false, client_visible: false, version: 1 }));
      return json({ today: '2027-01-13', range_start: d.start_date, range_end: d.end_date, overall_progress: null, unphased_milestones: of(null), phases: d.phases.map((p, i) => ({ id: `ph${i}`, status: 'not_started', is_late: false, progress: null, ...p, milestones: of(p.name) })) });
    }
    return refuse(404, 'NOT_FOUND', 'RAW');
  }
  if (path === '/pre-projects/options') return json({ project_types: [], size_tiers: [], statuses: ['New', 'Qualified', 'Won'], project_managers: [person('pm', 'Pat Projects'), person('pm2', 'Lee Leads')], account_managers: [person('am', 'Alex Account'), person('am2', 'Sam Second')], team: [] });
  if (path === '/organisations') return json({ items: CLIENTS, total: CLIENTS.length });
  const seesOffer = (r) => user.role !== 'pm' || ['sent', 'accepted'].includes(r.offer_status);
  const mine = db.records.filter((r) => user.role !== 'pm' || r.project_manager?.id === user.id);
  const out = (r) => ({ ...r, offer_status: seesOffer(r) ? r.offer_status : null, made_from_offer: !r.existing && !!r.offer_status && r.offer_status !== 'locked', can_assign: user.role === 'manager' });
  if (path === '/pre-projects/waiting-offers') return db.tab ? json({ waiting: user.role === 'pm' ? mine.filter((r) => r.offer_status === 'sent').length : 0 }) : refuse(403, 'FORBIDDEN', 'RAW');
  if (path === '/pre-projects') {
    db.lists.push(url.search);
    if (db.mode === 'offline') return res.destroy();
    const status = url.searchParams.get('offer_status');
    const [own, q] = ['status', 'q'].map((k) => url.searchParams.get(k));
    const none = url.searchParams.get('without_offer') === 'true';
    const found = mine.filter((r) => (!status || (seesOffer(r) && r.offer_status === status)) && (!none || !r.offer_status || !seesOffer(r)) && (!own || r.status === own) && (!q || r.client_name.toLowerCase().includes(q.toLowerCase())));
    const [page, size] = ['page', 'page_size'].map((k) => Number(url.searchParams.get(k)));
    return json({ items: found.slice((page - 1) * size, page * size).map((r) => ({ ...out(r), offer: cardOf(r, seesOffer(r)) })), total: found.length, page, page_size: size, can_create: user.role === 'manager' });
  }
  const onRecord = db.records.find((r) => path === `/pre-projects/${r.id}/offer/from-file`);
  if (path === '/pre-projects/from-offer' || onRecord) {
    if (db.hold) await db.hold;
    if (db.mode === 'offline') return res.destroy();
    if (db.mode === '403') return refuse(403, 'FORBIDDEN', 'No.');
    if (db.mode === '413') return refuse(413, 'FILE_TOO_LARGE', 'Files can be at most 25 MB.');
    if (db.mode === '500') return refuse(500, 'INTERNAL_ERROR', 'Something went wrong.');
    const start = body.indexOf('\r\n\r\n');
    const file = /filename="([^"]+)"/.exec(body.subarray(0, start).toString())[1];
    const hash = createHash('sha256').update(body.subarray(start + 4, body.lastIndexOf('\r\n--'))).digest('hex');
    if (onRecord?.offer_status && onRecord.offer_status !== 'failed' && onRecord.hash !== hash) return refuse(409, 'OFFER_EXISTS', 'RAW');
    if (onRecord) {
      const repeated = !!onRecord.offer_status;
      if (!repeated || onRecord.offer_status === 'failed') Object.assign(onRecord, { existing: true, offer_missing: false, file, hash, by: person(user.id, user.name), bytes: body.subarray(start + 4, body.lastIndexOf('\r\n--')), offer_status: 'reading', reading: { page_count: 27, pages_without_text: [], failure: null, message: null } });
      return json(out(onRecord), repeated ? 200 : 201);
    }
    let record = db.records.find((r) => r.hash === hash && r.by.id === user.id);
    const found = !!record;
    record ??= add({ client_name: file.replace(/\.pdf$/i, ''), offer_missing: false, account_manager: user.role === 'account_manager' ? person(user.id, user.name) : null, file, hash, by: person(user.id, user.name), bytes: body.subarray(start + 4, body.lastIndexOf('\r\n--')) });
    if (!found || record.offer_status === 'failed') Object.assign(record, { offer_status: 'reading', reading: { page_count: 27, pages_without_text: [], failure: null, message: null } });
    return json(out(record), found ? 200 : 201);
  }
  const file = /^\/offers\/o-(\w+)\/versions\/1\/file$/.exec(path);
  if (file) {
    if (db.records.find((r) => r.id === file[1]).fileGone) return refuse(404, 'FILE_MISSING', 'The stored file is missing.');
    res.writeHead(200, { 'Content-Type': 'application/pdf' });
    return res.end(db.records.find((r) => r.id === file[1]).bytes);
  }
  const [, id, part] = /^\/pre-projects\/(\w+)(?:\/(\w+)(?:\/(?:send|accept))?)?$/.exec(path) ?? [];
  const record = db.records.find((r) => r.id === id);
  if (!record) return refuse(404, 'NOT_FOUND', 'Not found.');
  if (path.endsWith('/offer/accept')) {
    db.sent.push(JSON.parse(body.toString()));
    if (db.hold) await db.hold;
    const mode = db.accept;
    if (mode !== 'lost') db.accept = null; // the browser itself asks again when a connection breaks
    if (Array.isArray(mode)) return refuse(...mode, 'RAW backend text');
    if (mode === 'lost') return res.destroy();
    if (record.offer_status === 'accepted') return refuse(409, 'ALREADY_CREATED', 'RAW');
    if (!takes(record, user)) return refuse(403, 'FORBIDDEN', 'RAW');
    if (db.sent.at(-1).version !== (record.offer_version ?? 1)) return refuse(409, 'VERSION_CONFLICT', 'RAW');
    Object.assign(record, { offer_status: 'accepted', project_id: 'p1' });
    if (mode === 'late') return res.destroy(); // created, but the answer never arrives
    return json({ project_id: 'p1', code: 'AOP', phases: record.draft.phases.length, milestones: record.draft.milestones.length, team: 0, stakeholders: record.draft.client_contacts.length, warnings: db.warnings }, 201);
  }
  const act = /^\/pre-projects\/(\w+)\/offer(\/send)?$/.exec(path);
  if (act && req.method !== 'GET') {
    const sent = JSON.parse(body.toString());
    db.sent.push(sent);
    if (db.hold) await db.hold;
    if (db.mode === 'offline') return res.destroy();
    if (db.mode) return refuse(...db.mode);
    if (record.offer_status !== 'draft') return act[2] ? refuse(409, 'OFFER_STATUS', 'RAW') : refuse(409, 'OFFER_LOCKED', 'RAW');
    if (sent.version !== (record.offer_version ?? 1)) return refuse(409, 'VERSION_CONFLICT', 'RAW');
    if (act[2]) Object.assign(record, { offer_status: 'sent', offer_version: sent.version + 1, project_manager: person(sent.project_manager_id, USERS[sent.project_manager_id].name), sent_by: person(user.id, user.name), sent_at: '2027-01-12T10:00:00Z' });
    else {
      const bad = edit(record, sent);
      if (bad) return refuse(422, 'VALIDATION_ERROR', 'RAW', bad);
      record.edited_by = person(user.id, user.name);
    }
    return json(offerOf(record, user));
  }
  if (part === 'offer') return db.mode === 'offline' ? res.destroy() : db.mode === '403' ? refuse(403, 'FORBIDDEN', 'No.') : json(offerOf(record, user));
  if (part === 'documents') return user.role === 'account_manager' && record.account_manager?.id !== user.id ? refuse(403, 'FORBIDDEN', 'No.') : json({ items: [], can_upload: false });
  return json(out(record));
}

// --- the browser, over its own protocol ----------------------------------------------------------

const exe = process.env.BROWSER ?? [
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  '/usr/bin/google-chrome', '/usr/bin/chromium', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
].find(existsSync);
if (!exe) throw new Error('No Edge or Chrome found: set BROWSER.');

const root = fileURLToPath(new URL('..', import.meta.url));
const server = await createServer({
  root, configFile: join(root, 'vite.config.ts'), cacheDir: process.env.VITE_CACHE ?? join(dir, 'vite'), logLevel: 'error',
  server: { port: 3417, strictPort: false, host: '127.0.0.1', hmr: false, watch: null },
  plugins: [{ name: 'mock-api', configureServer: (s) => void s.middlewares.use((req, res, next) => (req.url.startsWith('/api') ? answer(req, res).catch((e) => { console.error(e); res.destroy(); }) : next())) }],
});
await server.listen();
const base = server.resolvedUrls.local[0].replace(/\/$/, '');

const browser = spawn(exe, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${join(dir, 'profile')}`, '--no-first-run', '--disable-extensions', 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe'] });
const endpoint = await new Promise((resolve, reject) => {
  let text = '';
  browser.stderr.on('data', (d) => { text += d; const m = /ws:\/\/[^\s]+/.exec(text); if (m) resolve(m[0]); });
  browser.on('exit', () => reject(new Error(`The browser ended: ${text}`)));
});
const socket = new WebSocket(endpoint);
await new Promise((r) => socket.addEventListener('open', r, { once: true }));
let next = 0;
let session;
const pending = new Map();
const problems = [];
socket.addEventListener('message', ({ data }) => {
  const m = JSON.parse(data);
  if (m.id) { const p = pending.get(m.id); pending.delete(m.id); return m.error ? p.reject(new Error(m.error.message)) : p.resolve(m.result); }
  if (m.method === 'Runtime.exceptionThrown') problems.push(m.params.exceptionDetails.exception?.description ?? m.params.exceptionDetails.text);
  if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') problems.push(m.params.args.map((a) => a.value ?? a.description).join(' '));
});
const cdp = (method, params = {}) => new Promise((resolve, reject) => { pending.set(++next, { resolve, reject }); socket.send(JSON.stringify({ id: next, method, params, ...(session && { sessionId: session }) })); });
const { targetId } = await cdp('Target.createTarget', { url: 'about:blank' });
session = (await cdp('Target.attachToTarget', { targetId, flatten: true })).sessionId;
await Promise.all(['Page', 'Runtime', 'DOM', 'Network'].map((d) => cdp(`${d}.enable`)));

const run = async (code) => {
  const r = await cdp('Runtime.evaluate', { expression: `(async () => { ${code} })()`, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description);
  return r.result.value;
};
const text = () => run('return document.body.innerText');
async function until(check, what, ms = 8000) {
  for (const end = Date.now() + ms; Date.now() < end; await wait(50)) if (await check()) return;
  throw new Error(`Timed out: ${what}\n--- page ---\n${await text()}`);
}
const see = (s, ms) => until(async () => (await text()).includes(s), `“${s}”`, ms);
const gone = (s) => until(async () => !(await text()).includes(s), `no “${s}”`);
const size = (width, height = 1000) => cdp('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false });
const shot = async (name, whole = false) => {
  if (!shots) return;
  await wait(250);
  // The whole page: the app scrolls inside itself, so the window grows for the picture.
  const [w, h] = await run("const m = [...document.querySelectorAll('*')].find((e) => e.scrollHeight > e.clientHeight + 20 && /auto|scroll/.test(getComputedStyle(e).overflowY)); return [innerWidth, innerHeight + (m ? m.scrollHeight - m.clientHeight : document.documentElement.scrollHeight - innerHeight)]");
  if (whole) { await size(w, h); await wait(250); }
  writeFileSync(join(shots, `offer-${/^(review|edit|send|cards|list|notification|accept|settings)-/.test(name) ? '' : 'upload-'}${name}.png`), Buffer.from((await cdp('Page.captureScreenshot', { format: 'png' })).data, 'base64'));
};
const HOME = { am: '/account-manager/pre-projects', am2: '/account-manager/pre-projects', manager: '/manager/pre-projects', pm2: '/pre-projects', pm: '/pre-projects', admin: '/admin/pre-projects', developer: '/pre-projects' };
async function open(who, { path = HOME[who], lang = 'en', theme = 'light', ready = 'h1, h2' } = {}) {
  await cdp('Page.navigate', { url: `${base}/api/v1/blank` });
  await wait(150);
  await until(() => run(`return location.origin === ${JSON.stringify(base)}`), 'the origin');
  await run(`sessionStorage.setItem('borek.dev-user', '${who}'); for (const k of [COOKIES]) document.cookie = k; `.replace('COOKIES', PREFS(lang, theme, who).map((c) => JSON.stringify(c)).join(',')));
  await cdp('Page.navigate', { url: base + path });
  await until(() => run(`return !!document.querySelector('${ready}')`), 'the page', 45000);
}
const PREFS = (lang, theme, who) => [`lang=${lang}; path=/`, `theme=${theme}; path=/`, `theme_${who}=${theme}; path=/`];
const pdf = (name, content = name) => { const p = join(dir, name); writeFileSync(p, `%PDF-1.4 ${content}`); return p; };
async function choose(...files) {
  const { root: doc } = await cdp('DOM.getDocument');
  const { nodeId } = await cdp('DOM.querySelector', { nodeId: doc.nodeId, selector: '.offer-drop input' });
  await cdp('DOM.setFileInputFiles', { nodeId, files });
}
const drop = (name, type, bytes = 20) => run(`const d = new DataTransfer(); d.items.add(new File([new Uint8Array(${bytes})], ${JSON.stringify(name)}, { type: ${JSON.stringify(type)} }));
  const z = document.querySelector('.offer-drop'); z.dispatchEvent(new DragEvent('dragover', { bubbles: true, cancelable: true, dataTransfer: d })); z.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: d }));`);
const click = (label, selector = 'button, a') => run(`const e = [...document.querySelectorAll('${selector}')].find((x) => x.textContent.trim() === ${JSON.stringify(label)}); if (!e) throw new Error('No ' + ${JSON.stringify(label)}); e.click();`);
const path = () => run('return location.pathname');
const key = async (k, code) => { for (const type of ['keyDown', 'keyUp']) await cdp('Input.dispatchKeyEvent', { type, key: k, code: k, windowsVirtualKeyCode: code, ...(k === 'Enter' && type === 'keyDown' && { text: '\r' }) }); };
const calls = (what) => db.calls.filter((c) => c === what).length;
const UPLOAD = 'POST /pre-projects/from-offer';
const review = async (record, who = 'am', options) => {
  await open(who, { path: `${HOME[who]}/${record.id}`, ...options });
  await until(() => run("return !!document.querySelector('.offer-review')"), 'the review');
};
const texts = (selector) => run(`return [...document.querySelectorAll(${JSON.stringify(selector)})].map((e) => e.innerText.trim())`);
/** The rows of the timeline: name, bar and diamonds in pixels, and the names next to the diamonds. */
const lanes = () => run(`const box = (e) => { const b = e.getBoundingClientRect(); return { x: b.left, r: b.right, y: b.top, b: b.bottom }; };
  return [...document.querySelectorAll('.offer-gantt .ms-group')].map((g) => ({ name: g.getAttribute('aria-label'), bar: [...g.querySelectorAll('.ms-bar')].map(box)[0] ?? null, gap: g.querySelector('.offer-gap')?.textContent ?? null,
    marks: [...g.querySelectorAll('.offer-mark')].map((m) => ({ title: m.textContent, ...box(m), at: (box(m.previousSibling).x + box(m.previousSibling).r) / 2 })) }))`);
/** Types into the input with this label (in a row, when given), or picks in a select. */
const fill = (label, value, row = '.offer-review') => run(`const e = [...document.querySelectorAll(${JSON.stringify(row)} + ' :is(input, select, textarea)')].find((x) => (x.getAttribute('aria-label') ?? x.closest('label').childNodes[0].textContent) === ${JSON.stringify(label)});
  if (!e) throw new Error('No field ' + ${JSON.stringify(label)}); if (e.tagName === 'SELECT') { const o = [...e.options].find((x) => x.text === ${JSON.stringify(value)}); if (!o) throw new Error('No option'); }
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(e), 'value').set.call(e, e.tagName === 'SELECT' ? [...e.options].find((x) => x.text === ${JSON.stringify(value)}).value : ${JSON.stringify(value)});
  e.dispatchEvent(new Event(e.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }));`);
const press = (label) => run(`const e = document.querySelector('button[aria-label="' + ${JSON.stringify(label)} + '"]'); if (!e) throw new Error('No ' + ${JSON.stringify(label)}); e.click();`);
const editing = async (record, who, options) => {
  await review(record, who, options);
  // Native questions would stop the browser: they are written down and answered.
  await run("window.asked = []; window.answer = false; window.confirm = (m) => { window.asked.push(m); return window.answer; }; document.querySelector('.offer-head .btn').click();");
  await until(() => run("return !!document.querySelector('.offer-edit')"), 'the form');
};
const closed = () => until(() => run("return !document.querySelector('.offer-edit')"), 'the form closed');
const last = (list) => `.offer-edit li[data-row^=new]:last-child${list === 'milestones' ? '.is-milestone' : list === 'contacts' ? '.is-contact' : ':not(.is-milestone, .is-contact)'}`;
const SEND = 'Send project offer to Project Manager';
const sendable = () => run(`return ![...document.querySelectorAll('button')].find((b) => b.textContent === '${SEND}').disabled`);
const ACCEPT = 'Accept and create project';
const acceptable = () => run("return document.querySelector('.offer-send .btn')?.disabled === false");
/** The four lines while the project is created: mark and label. */
const LINES = ['Project with name, client and dates', 'Phases', 'Milestones with acceptance', 'Project Manager and client contacts'];
const lines = () => run("return [...document.querySelectorAll('.offer-progress li')].map((e) => [e.querySelector('i').textContent, e.querySelector('span').childNodes[0].textContent])");
/** Notes every state of the marks that was on the page. */
const record_marks = () => run("window.marks = []; new MutationObserver(() => { const m = [...document.querySelectorAll('.offer-progress i')].map((e) => e.textContent || '.').join(''); if (m && window.marks.at(-1) !== m) window.marks.push(m); }).observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true })");
/** A new record that is being read, opened by the uploader. */
async function uploaded(who = 'am', name = 'Acme_Offer_v1.pdf') {
  await open(who);
  await see('Drop the offer PDF here');
  await choose(pdf(name));
  await see(name);
  await click('Upload offer');
  await see('Reading the offer and building');
  return db.records[0];
}

/** A notification about an offer, as the server keeps it. */
const note = (r, more = {}) => ({
  id: 'n1', type: 'offer.sent', project: null, entity_type: 'pre_project', entity_id: r.id, params: { code: r.code, client: 'Acme GmbH' }, actor: person('am', 'Alex Account'), created_at: new Date(Date.now() - 300_000).toISOString(), read_at: null, ...more,
});

// --- the tests ----------------------------------------------------------------------------------

const tests = {
  async 'the Account Manager and the Manager see the same upload, the Manager also creates by hand'() {
    const seen = [];
    for (const who of ['am', 'manager']) {
      await open(who);
      await see('Nordwind AG');
      const page = await text();
      for (const s of ['Upload an offer, the project builds itself', 'Drop the offer PDF here', 'or click to choose a file', 'PDF, up to 25 MB', 'All offers', 'Project Offer missing']) assert.ok(page.includes(s), `${who}: ${s}`);
      assert.equal(page.includes('Create Pre-Project'), who === 'manager');
      seen.push(await run("return document.querySelector('.offer-start').innerHTML"));
      if (who === 'manager') await shot('1-start-manager');
      else await shot('1-start');
    }
    assert.equal(seen[0], seen[1]);
    await click('Create Pre-Project');
    await see('Client’s target decision date');
  },
  async 'nobody else sees it'() {
    for (const who of ['pm', 'admin', 'developer']) {
      await open(who);
      await wait(600);
      assert.equal(await run("return document.querySelectorAll('.offer-drop, .offer-steps').length"), 0, who);
      assert.ok(!(await text()).includes('Upload an offer'), who);
    }
    db.tab = false; // the Administrator switched the tab off for the role
    await open('am');
    await wait(600);
    assert.equal(await run("return document.querySelectorAll('.offer-drop').length"), 0);
  },
  async 'only one PDF of a sensible size can be chosen'() {
    await open('am');
    await see('Drop the offer PDF here');
    for (const [name, type, bytes, message] of [
      ['offer.docx', 'application/msword', 20, 'Upload the offer as a PDF.'],
      ['offer.pdf', 'image/png', 20, 'Upload the offer as a PDF.'],
      ['empty.pdf', 'application/pdf', 0, 'The file is empty.'],
      ['big.pdf', 'application/pdf', 25 * 1024 * 1024 + 1, 'The file is larger than 25 MB.'],
    ]) {
      await drop(name, type, bytes);
      await see(message);
      assert.ok(!(await text()).includes('Choose another file'), name);
    }
    await shot('2-invalid-file');
    await drop('offer.pdf', 'application/pdf', 1536 * 1024);
    await see('1.5 MB');
    await gone('larger than');
    assert.equal(await run('return document.activeElement.textContent'), 'Upload offer');
    await drop('notes.txt', 'text/plain');
    await see('Upload the offer as a PDF.');
    assert.ok((await text()).includes('offer.pdf')); // the good one stays
    await choose(pdf('Other.pdf'));
    await see('Other.pdf');
    await shot('3-file-chosen');
    await click('Remove');
    await see('Drop the offer PDF here');
    assert.equal(calls(UPLOAD), 0);
  },
  async 'it works with the keyboard'() {
    await open('am');
    await see('Drop the offer PDF here');
    await run("document.querySelector('.offer-drop input').focus()");
    assert.notEqual(await run("return getComputedStyle(document.querySelector('.offer-drop')).outlineStyle"), 'none');
    await choose(pdf('Keyboard.pdf'));
    await until(() => run("return document.activeElement.textContent === 'Upload offer'"), 'focus on the button');
    await key('Enter', 13);
    await see('Reading the offer and building');
  },
  async 'uploading opens the record, reading ends with the result'() {
    await open('am');
    await see('Drop the offer PDF here');
    await choose(pdf('Acme_Offer_v1.pdf'));
    await see('Acme_Offer_v1.pdf');
    let release;
    db.hold = new Promise((r) => (release = r));
    await run("const b = [...document.querySelectorAll('.offer-actions button')][0]; b.click(); b.click(); b.click();");
    await see('Uploading…');
    assert.equal(await run("return document.querySelectorAll('.offer-actions button:not(:disabled)').length"), 0);
    await shot('4-uploading');
    release();
    await see('Reading the offer and building the project details…');
    assert.equal(calls(UPLOAD), 1);
    const record = db.records[0];
    assert.equal(await path(), `/account-manager/pre-projects/${record.id}`);
    await see('27 pages');
    assert.equal(await run("return document.querySelector('.pp-head .pp-badge').textContent"), 'Reading');
    const page = await text();
    assert.ok(!/\d ?%|locked/i.test(page));
    assert.equal(await run("return document.querySelector('[aria-current=step] strong').textContent"), 'Upload offer');
    await shot('5-reading');
    const asked = calls(`GET /pre-projects/${record.id}/offer`);
    await wait(3600);
    assert.equal(calls(`GET /pre-projects/${record.id}/offer`), asked + 1); // every 3 seconds
    assert.deepEqual([db.polls[0], ...new Set(db.polls.slice(1))], ['', '?poll=true']); // opened once, then it only asks
    finish(record, 'draft');
    await see('Offer read. Check the result and send it to the Project Manager.');
    await see('Acme Order Portal');
    assert.equal(await run("return document.querySelector('.pp-head .pp-badge').textContent"), 'Check and send');
    assert.equal(await run("return document.querySelector('[aria-current=step] strong').textContent"), 'Check and send');
    assert.ok(!/locked|Send to Project Manager/.test(await text()));
    await shot('6-read');
    const after = calls(`GET /pre-projects/${record.id}/offer`);
    await wait(3600);
    assert.equal(calls(`GET /pre-projects/${record.id}/offer`), after); // and then no more
  },
  async 'leaving stops asking, and the offer is there when coming back'() {
    const record = await uploaded();
    await click('← Pre-Projects');
    await see('Client not known yet');
    assert.ok((await text()).includes('Acme_Offer_v1.pdf'));
    await shot('7-list-reading');
    const asked = calls(`GET /pre-projects/${record.id}/offer`);
    await wait(3600);
    assert.equal(calls(`GET /pre-projects/${record.id}/offer`), asked);
    db.polls = [];
    await run("document.querySelector('.offer-unnamed').click()");
    await see('Reading the offer and building');
    await until(() => db.polls.length > 1, 'two questions', 9000);
    assert.deepEqual(db.polls.slice(0, 2), ['', '?poll=true']); // opened again
  },
  async 'a failure is explained, keeps the record and is tried again on it'() {
    const record = await uploaded();
    finish(record, 'failed', 'unavailable', 'AI could not read this offer right now. Try again in a minute.');
    await see('Could not read the offer');
    await see('AI could not read this offer right now. Try again in a minute.');
    await shot('8-failed');
    await click('Try again');
    await see('Reading the offer and building');
    assert.equal(calls(UPLOAD), 2);
    assert.equal(db.records.length, 2); // Nordwind and this one
    assert.equal(record.offer_status, 'reading');
    finish(record, 'failed', 'unreadable', 'This file could not be read. Upload the offer as a PDF.');
    await see('This file could not be read. Upload the offer as a PDF.');
    assert.ok(!(await text()).includes('Try again')); // it would end the same way
    await click('Back to offers');
    await see('Drop the offer PDF here');
    await see('Could not read');
    await open('manager', { path: `/manager/pre-projects/${record.id}` });
    await see('Could not read the offer');
    record.reading.failure = 'timeout';
    await open('manager', { path: `/manager/pre-projects/${record.id}` });
    await see('Alex Account uploaded this offer and can have it read again.');
    assert.ok(!(await text()).includes('Try again\n'));
  },
  async 'existing: the offer is uploaded inside the Pre-Project, which stays as it was'() {
    const record = db.records[0];
    Object.assign(record, { source_ref: 'pitch-7', problem_statement: 'Orders arrive by phone.', project_manager: person('pm', 'Pat Projects') });
    const ON = `POST /pre-projects/${record.id}/offer/from-file`;
    for (const who of ['am', 'manager']) {
      await open(who, { path: `${HOME[who]}/${record.id}` });
      await see('Drop the offer PDF here');
      const page = await text();
      for (const s of ['Nordwind AG', 'Project Offer missing', 'Orders arrive by phone.', 'Kim Example', 'No documents yet']) assert.ok(page.includes(s), `${who}: ${s}`);
      assert.ok(!/Create offer|Project code|lock/i.test(page), who);
      assert.equal(await run("return document.querySelector('[aria-current=step] strong').textContent"), 'Upload offer');
    }
    await shot('11-existing-start', true);
    await size(1440);
    await choose(pdf('Nordwind_v1.pdf'));
    await see('Nordwind_v1.pdf');
    await run("const b = document.querySelector('.offer-actions button'); b.click(); b.click();");
    await see('Reading the offer and building');
    assert.deepEqual([calls(ON), calls(UPLOAD), db.records.length], [1, 0, 1]);
    assert.equal(await path(), `/manager/pre-projects/${record.id}`);
    assert.equal(await run("return document.querySelector('h1').textContent"), 'Nordwind AG');
    await see('Orders arrive by phone.');
    assert.ok(!/lock/i.test(await text()));
    await shot('12-existing-reading', true);
    await size(1440);
    await click('← Pre-Projects');
    await see('All offers');
    await see('Nordwind AG');
    assert.ok(!(await text()).includes('Client not known yet'));
    await open('manager', { path: `/manager/pre-projects/${record.id}` });
    await see('Reading the offer and building');

    // Not readable: the same page takes another file, also from somebody else.
    finish(record, 'failed', 'unreadable', 'This file could not be read. Upload the offer as a PDF.');
    await see('This file could not be read. Upload the offer as a PDF.');
    await see('Drop the offer PDF here');
    assert.ok(!(await text()).includes('Try again'));
    await shot('13-existing-failed', true);
    await size(1440);
    record.reading.failure = 'timeout';
    await open('am', { path: `/account-manager/pre-projects/${record.id}` });
    await see('Could not read the offer');
    await click('Try again');
    await see('Reading the offer and building');
    assert.deepEqual([calls(ON), calls(UPLOAD), db.records.length], [2, 0, 1]);
    finish(record, 'draft');
    await see('Offer read. Check the result and send it to the Project Manager.');
    await see('Acme Order Portal');
    await see('The offer names the client “Acme GmbH”. The client of this Pre-Project was kept.');
    assert.equal(await run("return document.querySelector('h1').textContent"), 'Nordwind AG');
    for (const s of ['Orders arrive by phone.', 'No documents yet', 'Different in the offer']) await see(s);
    assert.equal(await sendable(), true);
    assert.ok(!/lock/i.test(await text()));
    await shot('14-existing-review', true);
    await size(1440);
    // The same form, and sending as for every offer.
    await press('Edit the project details');
    await fill('Project name', 'Nordwind Portal');
    await click('Save changes');
    await closed();
    await click(SEND);
    await see('Project offer sent to Pat Projects.');
    await see('Orders arrive by phone.');
    assert.equal(db.records.length, 1);
  },
  async 'existing: somebody else was faster, and who can not upload'() {
    const record = db.records[0];
    for (const who of ['admin', 'pm']) {
      record.project_manager = person('pm', 'Pat Projects');
      await open(who, { path: `${HOME[who]}/${record.id}` });
      await see('Project Offer missing');
      assert.equal(await run("return document.querySelectorAll('.offer-drop, .offer-steps').length"), 0, who);
    }
    await open('am', { path: `/account-manager/pre-projects/${record.id}` });
    await see('Drop the offer PDF here');
    await choose(pdf('Mine.pdf'));
    await see('Mine.pdf');
    Object.assign(record, { existing: true, offer_missing: false, file: 'Theirs.pdf', hash: 'x', by: person('manager', 'Mika Manager'), offer_status: 'draft', draft: { ...DRAFT, client: 'Nordwind AG' }, reading: { page_count: 1, pages_without_text: [], failure: null, message: null } });
    await click('Upload offer');
    await see('There is an offer here already. Nothing was replaced.');
    await see('Theirs.pdf');
    assert.equal(record.file, 'Theirs.pdf');
    // An older offer that has to be completed keeps its own form.
    Object.assign(record, { offer_status: 'incomplete', reading: null });
    await open('admin', { path: `/admin/pre-projects/${record.id}` });
    await see('This offer was saved before offers held the project name, code and team.');
    assert.equal(await run("return document.querySelectorAll('.offer-drop').length"), 0);
  },
  async 'existing: German, dark and small'() {
    const record = db.records[0];
    await open('am', { path: `/account-manager/pre-projects/${record.id}`, lang: 'de', theme: 'dark' });
    await size(390, 900);
    await see('Projektangebot fehlt');
    await see('Angebots-PDF hier ablegen');
    const fits = async () => assert.equal(await run('return document.documentElement.scrollWidth <= innerWidth'), true);
    await fits();
    await shot('15-existing-small-german-dark', true);
    await size(390, 900);
    await choose(pdf('Nordwind.pdf'));
    await see('Nordwind.pdf');
    await click('Angebot hochladen');
    await until(() => record.offer_status === 'reading', 'the upload');
    finish(record, 'draft');
    await see('Das Angebot nennt den Kunden „Acme GmbH“. Der Kunde dieses Vorprojekts wurde beibehalten.');
    await see('Im Angebot anders');
    await fits();
    await shot('16-existing-review-small-german-dark', true);
    await size(1440);
  },
  async 'the same file opens the record it already has'() {
    const record = await uploaded();
    finish(record, 'draft');
    await open('am');
    await see('Acme GmbH');
    await choose(pdf('Acme_Offer_v1.pdf'));
    await see('Acme_Offer_v1.pdf');
    await click('Upload offer');
    await see('You already uploaded this offer. This is it.');
    assert.equal(await path(), `/account-manager/pre-projects/${record.id}`);
    assert.equal(db.records.length, 2);
  },
  async 'a refused or lost upload says why and keeps the file'() {
    await open('am');
    await see('Drop the offer PDF here');
    await choose(pdf('Offer.pdf'));
    await see('Offer.pdf');
    for (const [mode, message] of [
      ['offline', 'No connection to the server. Check your connection and try again.'],
      ['403', 'You are not allowed to upload offers.'], ['413', 'The file is larger than 25 MB.'], ['500', 'Something went wrong. (request req-1)'],
    ]) {
      db.mode = mode;
      await click('Upload offer');
      await see(message);
      assert.ok((await text()).includes('Offer.pdf'), mode);
      if (mode === 'offline') await shot('9-no-connection');
    }
    db.mode = '';
    await click('Upload offer');
    await see('Reading the offer and building');
    await see('27 pages'); // the first answer is there
    db.mode = 'offline';
    await see('The connection was lost.', 12000);
    db.mode = '';
    finish(db.records[0], 'draft');
    await see('Acme Order Portal', 12000);
  },
  async 'no more questions once the access is gone'() {
    const record = await uploaded();
    db.mode = '403';
    await see('We couldn’t load the offer');
    const asked = calls(`GET /pre-projects/${record.id}/offer`);
    await wait(3600);
    assert.equal(calls(`GET /pre-projects/${record.id}/offer`), asked);
  },
  async 'the list shows one status: of the offer, or without one of the record'() {
    const by = person('am', 'Alex Account');
    for (const [s, name] of [['reading', 'offer_one'], ['failed', 'offer_two'], ['draft', 'Draft GmbH'], ['sent', 'Sent GmbH'], ['accepted', 'Accepted GmbH'], ['locked', 'Locked GmbH']]) add({ client_name: name, file: `${name}.pdf`, offer_status: s, offer_missing: false, by, account_manager: by, status: 'New' });
    await open('manager');
    await see('Accepted GmbH');
    const page = await text();
    for (const s of ['Reading', 'Could not read', 'Check and send', 'With Project Manager', 'Locked', 'Project Offer missing', 'Qualified', 'offer_one']) assert.ok(page.includes(s), s);
    assert.equal(await run("return [...document.querySelectorAll('tbody th a')].filter((a) => a.textContent === 'Client not known yet').length"), 2);
    assert.deepEqual((await texts('.offer-status-cell')).sort(), ['Accepted · project created', 'Check and send', 'Could not read', 'Locked', 'Qualified', 'Reading', 'With Project Manager']); // never "New"
    await shot('10-list-statuses');
  },
  async 'documents are only shown to those who may read them'() {
    const record = db.records[0];
    await open('am2', { path: `/account-manager/pre-projects/${record.id}` });
    await see('Problem statement');
    await wait(500);
    assert.equal(calls(`GET /pre-projects/${record.id}/documents`), 0);
    assert.equal(await run("return document.querySelectorAll('.pp-docs').length"), 0);
    await open('am', { path: `/account-manager/pre-projects/${record.id}` });
    await see('No documents yet');
  },
  async 'review: the complete offer, the same for both roles'() {
    const record = checked(DRAFT, { edited_by: person('manager', 'Mika Manager') });
    const seen = [];
    for (const who of ['am', 'manager']) {
      await review(record, who);
      await until(() => run("return [...document.querySelectorAll('.offer-review option')].some((o) => o.text === 'Lee Leads')"), 'the people to choose from');
      seen.push(await run("return document.querySelector('.offer-review').innerText"));
    }
    assert.equal(seen[0], seen[1]);
    assert.equal(await run("return document.querySelector('h1').textContent"), 'Acme GmbH');
    for (const s of [
      'Acme Order Portal', DRAFT.summary, DRAFT.description, 'Acme Group', 'Alex Account', '11 Jan 2027 – 11 Jun 2027 · 151 days', '5 phases · 5 milestones', 'Send to the Project Manager',
      'Robin Client', 'Key user, purchasing', 'No role in the offer', 'Acme_Offer_v1.pdf', '11 Jan 2027 · Alex Account · read by AI', 'Edited by Mika Manager', 'At least 95% of products shown correctly', 'Foundation, security, first end-to-end run',
    ]) assert.ok(seen[0].includes(s), s);
    assert.ok(!/lock/i.test(await text()));
    assert.equal((await texts('.offer-flag')).length, 0);
    await see('You can edit anything before you send it.');
    // Pages only where the draft has one.
    assert.deepEqual(await texts('.offer-table td:last-child'), ['p. 12', 'p. 27', 'p. 27', 'p. 27', 'No page']);
    assert.deepEqual((await texts('.offer-gantt .offer-page')), ['p. 27', 'p. 12', 'p. 27', 'p. 27']);
    const rows = await lanes();
    assert.deepEqual(rows.map((r) => r.marks.map((m) => m.title)), [['Platform MVP'], ['Specification'], ['Catalogue live'], [], ['Go-live', 'Handover']]);
    // Overlapping phases: same start, same scale, each on its own row; a milestone on the last day ends the bar.
    assert.ok(Math.abs(rows[0].bar.x - rows[1].bar.x) < 1 && rows[0].bar.r > rows[2].bar.x && rows[0].bar.b < rows[1].bar.y);
    assert.ok(Math.abs((rows[0].bar.r - rows[0].bar.x) / (rows[1].bar.r - rows[1].bar.x) - 68 / 19) < 0.05);
    for (const r of [rows[0], rows[1], rows[2]]) assert.ok(Math.abs(r.marks[0].at - r.bar.r) < 4, r.name);
    await shot('review-1-complete', true);
  },
  async 'review: what is missing is named, listed and found'() {
    await review(checked(GAPS, { account_manager: null, client: null, check: GAPS_CHECK }), 'manager');
    await see('Complete what is missing, then you can send the offer.');
    assert.equal(await run("return document.querySelector('h1').textContent"), 'Acme_Offer_v1.pdf');
    const blocking = await run("return document.querySelector('.offer-issues:not(.is-warning)').innerText");
    const warning = await run("return document.querySelector('.offer-issues.is-warning').innerText");
    for (const i of GAPS_CHECK.issues) assert.ok(blocking.includes(i.message) && !warning.includes(i.message), i.message);
    for (const i of GAPS_CHECK.warnings) assert.ok(warning.includes(i.message) && !blocking.includes(i.message), i.message);
    assert.ok(warning.includes('The offer can be sent all the same.'));
    assert.equal(blocking.split(PHASE_DATES).length, 2); // once, with its three phases
    assert.deepEqual(await texts('#offer-project .offer-flag, #offer-client .offer-flag'), ['Project name missing', 'Client missing']);
    assert.deepEqual(await texts('#offer-phases-0 .offer-flag'), ['Start date missing', 'End date missing']);
    assert.deepEqual(await texts('#offer-phases-1 .offer-flag'), ['End is before the start']);
    assert.deepEqual(await texts('#offer-phases-3 .offer-flag.is-warning'), ['Outside the project period']);
    assert.deepEqual(await texts('.offer-table .offer-flag'), ['Due date missing', 'Phase not in the list']);
    const rows = await lanes();
    assert.deepEqual(rows.map((r) => r.gap), ['No dates in the offer', 'Can’t be drawn: check the dates', 'Can’t be drawn: check the dates', null, null]);
    assert.deepEqual([rows[4].name, rows[4].marks.map((m) => m.title)], ['Milestones without a phase', ['Kick-off', 'Sign-off']]);
    await see('1 milestone has no date and is only in the table.');
    await see('No client contacts in the offer');
    await shot('review-2-incomplete', true);
    await size(1440);
    await run("[...document.querySelectorAll('.offer-issues button')].find((b) => b.textContent === 'Sign-off').click()");
    assert.equal(await run('return document.activeElement.id'), 'offer-milestones-2');
  },
  async 'review: nothing is made up for an empty offer'() {
    const nothing = Object.fromEntries(Object.keys(DRAFT).map((k) => [k, Array.isArray(DRAFT[k]) ? [] : null]));
    await review(checked({ ...nothing, project_name: 'Acme Order Portal', client: 'Acme GmbH' }, { client: null }));
    await see('0 phases · 0 milestones');
    await see('There are no phases or milestones in this offer. It can be sent without them.');
    for (const s of ['No summary in the offer', 'No existing client selected', 'Not in the offer', 'No client contacts in the offer']) await see(s);
    assert.equal(await run("return document.querySelectorAll('.offer-gantt, .offer-table').length"), 0);
    await shot('review-3-empty', true);
    // Phases without any date: rows, but no scale.
    await review(checked({ ...DRAFT, phases: [phase('Design', null, null)], milestones: [] }));
    assert.deepEqual((await lanes()).map((r) => [r.name, r.bar, r.gap]), [['Design', null, 'No dates in the offer']]);
    assert.equal(await run("return document.querySelectorAll('.offer-gantt .tick').length"), 0);
  },
  async 'review: names stay readable on close dates, one-day and very long plans'() {
    const close = ['01', '02', '03', '20', '28'].map((d, i) => milestone(`Quite a long milestone name ${i + 1}`, i % 2 ? null : 'Build', `2027-06-${d}`));
    for (const [draft, most] of [
      [{ ...DRAFT, phases: [phase('Build', '2027-01-04', '2027-06-30')], milestones: close }, 8],
      [{ ...DRAFT, start_date: null, end_date: null, phases: [phase('Workshop', '2027-03-03', '2027-03-03')], milestones: [milestone('Done', 'Workshop', '2027-03-03')] }, 2],
      [{ ...DRAFT, start_date: '2027-01-01', end_date: '2044-12-31', phases: [phase('Operation', '2027-01-01', '2044-12-31')], milestones: [] }, 20],
    ]) {
      await review(checked(draft));
      for (const width of [1440, 390]) {
        await size(width);
        await wait(100);
        for (const { name, marks, bar } of await lanes()) {
          assert.ok(!bar || bar.r - bar.x >= 4, name);
          marks.forEach((a, i) => marks.slice(i + 1).forEach((b) => assert.ok(a.r <= b.x + 1 || b.r <= a.x + 1 || a.b <= b.y + 1 || b.b <= a.y + 1, `${width}: ${a.title} / ${b.title}`)));
        }
        const ticks = await run("return [...document.querySelectorAll('.offer-gantt .tick')].map((e) => e.getBoundingClientRect()).map((b) => [b.left, b.right])");
        assert.ok(ticks.length >= 1 && ticks.length <= most, `${ticks.length} dates`);
        ticks.slice(1).forEach(([left], i) => assert.ok(left >= ticks[i][1], 'dates touch'));
      }
      await size(1440);
    }
  },
  async 'review: a milestone on the first and on the last day of the timeline is fully visible'() {
    const draft = { ...DRAFT, start_date: '2027-03-01', end_date: '2027-08-31', phases: [phase('Build', '2027-03-01', '2027-08-31')], milestones: [milestone('Kick-off', 'Build', '2027-03-01'), milestone('Go-live', 'Build', '2027-08-31')] };
    await review(checked(draft));
    for (const width of [1440, 390]) {
      await size(width);
      await wait(100);
      for (const [i, title] of ['Kick-off', 'Go-live'].entries()) {
        // Scrolled to its end of the timeline, no box around the diamond or its name cuts anything off.
        const cut = await run(`const g = document.querySelector('.offer-gantt'); g.scrollLeft = ${i} * g.scrollWidth; const name = [...g.querySelectorAll('.offer-mark')].find((e) => e.textContent === '${title}');
          return [name.previousSibling, name].flatMap((e) => { const a = e.getBoundingClientRect(), out = []; for (let p = e.parentElement; p !== g.parentElement; p = p.parentElement) { const b = p.getBoundingClientRect(); if (getComputedStyle(p).overflowX !== 'visible' && (a.left < b.left - 0.5 || a.right > b.right + 0.5)) out.push(p.className); } return out; })`);
        assert.deepEqual(cut, [], `${width}: ${title}`);
      }
    }
    await size(1440);
  },
  async 'review: a page number opens the PDF at that page'() {
    const record = checked();
    await review(record);
    // A stand-in for the new tab, so that the address can be read.
    await run("window.tabs = []; window.open = () => { const tab = { location: { href: '' }, close() { this.closed = true; } }; window.tabs.push(tab); return tab; };");
    const opened = async (n) => { await until(() => run(`return !!window.tabs[${n}]?.location.href`), 'the PDF'); return run(`return window.tabs[${n}].location.href`); };
    await click('p. 12');
    assert.match(await opened(0), /^blob:.*#page=12$/);
    await click('Open the PDF');
    assert.match(await opened(1), /^blob:[^#]*$/);
    const file = `GET /offers/o-${record.id}/versions/1/file`;
    assert.equal(calls(file), 1); // fetched once
    await review(record);
    record.bytes = undefined;
    record.fileGone = true;
    await run("window.open = () => (window.tab = { location: {}, close() { this.closed = true; } });");
    await click('Open the PDF');
    await see('The file could not be opened.');
    assert.equal(await run('return window.tab.closed'), true);
  },
  async 'review: German, dark and small'() {
    const more = { account_manager: null, client: null, check: GAPS_CHECK };
    const names = [...GAPS.phases.map((p) => p.name), ...GAPS.milestones.map((m) => m.title)];
    await review(checked(GAPS, more), 'manager', { lang: 'de' });
    const page = await text();
    for (const s of ['An den Projektmanager senden', 'Muss ergänzt werden', 'Bitte prüfen', 'Jede Phase braucht ein Start- und ein Enddatum', 'Die Phase „Closing“ ist nicht in der Liste.', 'Projektname fehlt', 'Zum Feld', 'Meilensteine ohne Phase', 'Keine Daten im Angebot', 'Ergänzen Sie die fehlenden Angaben, dann können Sie das Angebot senden.', 'S. 27']) assert.ok(page.includes(s), s);
    for (const i of [...GAPS_CHECK.issues, ...GAPS_CHECK.warnings]) assert.ok(!page.includes(i.message), i.message);
    assert.ok(names.every((n) => page.includes(n)));
    await shot('review-4-german', true);
    await size(1440);
    await review(checked(), 'am', { theme: 'dark' });
    await shot('review-5-dark', true);
    for (const [draft, m, name, options] of [[DRAFT, {}, '6-small', {}], [GAPS, more, '7-small-german-dark', { lang: 'de', theme: 'dark' }]]) {
      await size(390, 900);
      await review(checked(draft, m), 'manager', options);
      assert.equal(await run('return document.documentElement.scrollWidth <= innerWidth'), true);
      const [inner, outer, wide] = await run("const g = document.querySelector('.offer-gantt'); return [g.scrollWidth, g.clientWidth, [...document.querySelectorAll('.offer-review > *, .offer-main > *')].some((e) => e.getBoundingClientRect().right > innerWidth)]");
      assert.ok(inner > outer && !wide); // the timeline scrolls, the page does not
      await run("document.querySelector('.offer-gantt').scrollLeft = 200");
      assert.ok(await run("return document.querySelector('.offer-gantt .ms-gname strong').getBoundingClientRect().left >= 0")); // names stay
      await run("document.querySelector('.offer-gantt').scrollLeft = 0");
      await shot(`review-${name}`, true);
    }
  },
  async 'edit: only what changed is saved, and the page shows what was saved'() {
    const record = checked();
    await editing(record, 'am');
    assert.equal(await run("return document.querySelectorAll('.offer-gantt').length"), 0);
    assert.equal(await sendable(), false);
    await see('Save or cancel your changes first.');
    assert.equal(await run('return document.documentElement.scrollHeight <= innerHeight'), true); // the app scrolls inside itself
    assert.deepEqual(await run("return [...document.querySelectorAll('.offer-row')].filter((r) => { const x = [...r.children].slice(0, 3).map((c) => c.querySelector('.input')).filter(Boolean).map((e) => e.getBoundingClientRect()); return x.some((b, i) => i && b.left < x[i - 1].right + 4); }).length"), 0);
    await shot('edit-1-form', true);
    await fill('Project name', 'Acme Portal 2');
    await fill('Client (legal name)', 'Acme Holding GmbH');
    await see('Not saved yet');
    await click('Save changes');
    await see('Changes saved.');
    await closed();
    assert.deepEqual(db.sent, [{ version: 1, project_name: 'Acme Portal 2', client: 'Acme Holding GmbH' }]);
    for (const s of ['Acme Portal 2', 'Edited by Alex Account']) await see(s);
    assert.equal(await run("return document.querySelector('h1').textContent"), 'Acme Holding GmbH');
    assert.equal(await run('return document.activeElement.textContent'), 'Edit');
    // The next save uses the new version; nothing changed sends nothing.
    await press('Edit the plan');
    await click('Save changes');
    await closed();
    assert.equal(db.sent.length, 1);
    await press('Edit the project details');
    await fill('Short summary', '');
    await click('Save changes');
    await closed();
    assert.deepEqual(db.sent[1], { version: 2, summary: null });
  },
  async 'edit: phases, milestones and contacts are added, changed and removed, pages stay'() {
    const record = checked();
    await editing(record, 'manager');
    // Renamed: its milestone follows, although milestones are not sent.
    await fill('Phase', 'Stage 1 · Shop', '#offer-phases-2');
    assert.equal(await run("const s = document.querySelector('#offer-milestones-1 select'); return s.selectedOptions[0].text"), 'Stage 1 · Shop');
    await click('Save changes');
    await closed();
    assert.deepEqual(Object.keys(db.sent[0]), ['version', 'phases']);
    assert.deepEqual(db.sent[0].phases.map((p) => p.saved_index), [0, 1, 2, 3, 4]);
    assert.ok(!('page' in db.sent[0].phases[0]));
    assert.deepEqual((await lanes())[2].marks.map((m) => m.title), ['Catalogue live']);
    // Removed: its milestones stay without a phase. Added: no page.
    await press('Edit the plan');
    await press('Remove Pilot and rollout');
    assert.equal(await run("return document.querySelector('#offer-milestones-3 select').value"), '');
    await press('Remove Specification');
    await click('+ Add phase');
    await fill('Phase', 'Operation', last('phases'));
    await fill('Start', '2027-06-14', last('phases'));
    await fill('End', '2027-07-30', last('phases'));
    await fill('Description', 'Support', last('phases'));
    await click('+ Add milestone');
    await fill('Milestone', 'Review', last('milestones'));
    await fill('Due', '2027-02-01', last('milestones'));
    await fill('Phase', 'Operation', last('milestones'));
    await fill('Acceptance criterion', 'All agree', last('milestones'));
    await click('+ Add milestone'); // stays blank and is dropped
    await press('Remove Kim Muster');
    await click('+ Add contact');
    await fill('Name', 'Toni Neu', last('contacts'));
    await fill('Role', 'IT', last('contacts'));
    await click('Save changes');
    await closed();
    const sent = db.sent[1];
    assert.deepEqual(sent.phases.map((p) => p.saved_index), [0, 1, 2, 3, null]);
    assert.deepEqual(sent.milestones.map((m) => [m.saved_index, m.phase]), [[1, 'Stage 1 · Shop'], [2, 'Platform'], [3, null], [4, null], [null, 'Operation'], [null, null]]);
    assert.deepEqual(sent.client_contacts, [{ name: 'Robin Client', role: 'Key user, purchasing' }, { name: 'Toni Neu', role: 'IT' }]);
    await see('5 phases · 5 milestones');
    assert.deepEqual((await texts('.offer-table tbody th')).map((x) => x.split('\n')[0]), ['Review', 'Catalogue live', 'Platform MVP', 'Go-live', 'Handover']);
    assert.deepEqual(await texts('.offer-table td:last-child'), ['No page', 'p. 27', 'p. 27', 'p. 27', 'No page']);
    const rows = await lanes();
    assert.deepEqual(rows.at(-1).marks.map((m) => m.title), ['Go-live', 'Handover']);
    assert.deepEqual([rows[4].name, rows[4].marks[0].title], ['Operation', 'Review']);
    // Everything removed is a plan too.
    await press('Edit the plan');
    await run("for (let b; (b = document.querySelector('.offer-row:not(.is-contact) .offer-drop-row')); ) { b.click(); await new Promise((r) => setTimeout(r, 20)); }");
    await click('Save changes');
    await see('0 phases · 0 milestones');
    assert.deepEqual([db.sent[2].phases, db.sent[2].milestones], [[], []]);
    assert.equal(await run("return document.querySelectorAll('.offer-gantt').length"), 0);
  },
  async 'edit: cancelling and leaving ask first when something is not saved'() {
    const record = checked();
    await editing(record, 'am');
    await click('Cancel');
    await closed();
    assert.deepEqual(await run('return window.asked'), []);
    await press('Edit the project details');
    await fill('Project name', 'Not wanted');
    assert.equal(await run("return !window.dispatchEvent(new Event('beforeunload', { cancelable: true }))"), true);
    await click('← Pre-Projects');
    await wait(200);
    await click('Cancel');
    assert.deepEqual(await run('return window.asked'), Array(2).fill('Discard your changes? They are not saved.'));
    assert.equal(await path(), `/account-manager/pre-projects/${record.id}`);
    assert.equal(await run("return document.querySelector('#offer-project_name input').value"), 'Not wanted');
    await run('window.answer = true');
    await click('Cancel');
    await closed();
    assert.ok((await text()).includes('Acme Order Portal') && !db.sent.length);
    await press('Edit the project details');
    await fill('Project name', 'Not wanted');
    await click('← Pre-Projects');
    await see('Drop the offer PDF here');
  },
  async 'edit: client and Account Manager'() {
    const warn = { field: 'client_organisation_id', issue: 'client_exists', message: 'RAW' };
    const record = checked(DRAFT, { client: null, account_manager: null, am_idea: person('am2', 'Sam Second'), check: { ready: true, issues: [], warnings: [warn] } });
    await editing(record, 'manager');
    await see('Client exists already');
    await see('There is a client “Acme GmbH” already.');
    await see('Suggested: Sam Second');
    assert.equal(await run("return document.querySelector('#offer-account_manager_id select').value"), ''); // not applied
    await until(() => run("return [...document.querySelectorAll('.offer-review option')].some((o) => o.text === 'Acme Group')"), 'the clients to choose from');
    await fill('Client organisation', 'Acme Group');
    await gone('Select Sam Second'); // it was about the saved client
    await click('Save changes');
    await closed();
    assert.deepEqual(db.sent[0], { version: 1, client_organisation_id: 'c1' });
    assert.equal(record.draft.client, 'Acme GmbH');
    await press('Edit the project details');
    await click('Select Sam Second');
    await fill('Client organisation', 'No existing client selected');
    await click('Save changes');
    await closed();
    assert.deepEqual(db.sent[1], { version: 2, client_organisation_id: null, account_manager_id: 'am2' });
    // An Account Manager reads who it is.
    await editing(record, 'am');
    await see('Only a Manager can change this.');
    assert.equal(await run("return document.querySelectorAll('#offer-account_manager_id select, #offer-account_manager_id button').length"), 0);
    assert.equal(await run("return document.querySelectorAll('#offer-client_organisation_id select').length"), 1);
  },
  async 'edit: what is refused is marked, and nothing typed is lost'() {
    const record = checked();
    await editing(record, 'am');
    await fill('End', '2027-01-01', '#offer-phases-1');
    await fill('Project name', 'Kept');
    await click('Save changes');
    await see('Check the marked fields. Nothing is saved yet.');
    assert.deepEqual(await texts('.offer-edit .offer-flag'), [PHASE_DATES]);
    await until(() => run("return document.activeElement === document.querySelector('#offer-phases-1 .is-end_date input')"), 'focus on the wrong date');
    await shot('edit-2-refused', true);
    await size(1440);
    await fill('Start', '2026-12-01', '#offer-phases-1');
    assert.equal((await texts('.offer-edit .offer-flag')).length, 0);
    for (const [mode, message] of [
      ['offline', 'No connection to the server.'], [[500, 'INTERNAL_ERROR', 'RAW'], 'Your changes could not be saved.'], [[403, 'FORBIDDEN', 'RAW'], 'You can’t change this offer any more.'],
      [[422, 'VALIDATION_ERROR', 'RAW', [{ field: 'client_organisation_id', issue: 'unknown_client', message: 'RAW' }]], 'Not active any more'],
    ]) {
      db.mode = mode;
      await click('Save changes');
      await see(message);
      assert.equal(await run("return document.querySelector('#offer-project_name input').value"), 'Kept');
      assert.ok(!/RAW|req-1/.test(await text()), message);
      db.mode = '';
    }
    let release;
    db.hold = new Promise((r) => (release = r));
    const before = db.sent.length;
    await run("const b = [...document.querySelectorAll('button')].find((x) => x.textContent === 'Save changes'); b.click(); b.click(); b.form.requestSubmit();");
    await see('Saving…');
    release();
    await closed();
    assert.equal(db.sent.length, before + 1);
  },
  async 'edit: a missing name or date is said at its field and nothing is saved'() {
    const DUE = 'Every milestone needs a due date.';
    const flags = () => texts('.offer-edit .offer-flag');
    const invalid = () => run("return [...document.querySelectorAll('.offer-edit [aria-invalid=true]')].map((e) => [e.closest('[id^=offer-]')?.id ?? 'new', e.closest('label').innerText.trim(), document.getElementById(e.getAttribute('aria-describedby'))?.textContent])");
    const focused = (selector) => until(() => run(`return document.activeElement === document.querySelector(${JSON.stringify(selector)})`), `focus on ${selector}`);
    const record = checked();
    await editing(record, 'am');
    await fill('Project name', '   ');
    await fill('Start', '', '#offer-phases-1');
    await fill('End', '', '#offer-phases-1');
    await fill('Due', '', '#offer-milestones-2');
    await fill('Short summary', 'Typed and kept');
    await click('+ Add phase'); // without a name: dropped, so it needs no dates
    await fill('Start', '2027-06-14', last('phases'));
    await click('+ Add milestone');
    await click('Save changes');
    await see('Check the marked fields. Nothing is saved yet.');
    assert.deepEqual(await flags(), ['Add a project name.', PHASE_DATES, DUE]); // one sentence for both dates of a row
    assert.deepEqual(await invalid(), [['offer-project_name', 'Project name', 'Add a project name.'], ['offer-phases-1', 'Start', PHASE_DATES], ['offer-phases-1', 'End', PHASE_DATES], ['offer-milestones-2', 'Due', DUE]]);
    await focused('#offer-project_name input');
    assert.deepEqual(await run("return [document.querySelector('#offer-summary textarea').value, document.querySelector('#offer-milestones-2 input').value, document.querySelectorAll('.offer-row:not(.is-milestone):not(.is-contact)').length]"), ['Typed and kept', 'Platform MVP', 6]);
    assert.deepEqual([record.draft, record.offer_version ?? 1], [DRAFT, 1]);
    await shot('edit-6-missing', true);
    await size(1440);

    // What is settled is no longer marked; what is still missing is.
    await fill('Project name', 'Acme Portal');
    assert.deepEqual(await flags(), [PHASE_DATES, DUE]);
    await fill('Start', '2027-01-11', '#offer-phases-1');
    assert.deepEqual((await invalid()).map((x) => x[1]), ['End', 'Due']);
    await click('Save changes');
    await until(() => run("return !document.querySelector('.offer-edit fieldset').disabled"), 'the answer');
    await focused('#offer-phases-1 .is-end_date input');
    await fill('End', '2027-01-29', '#offer-phases-1');
    await press('Remove Platform MVP'); // the row and what was wrong in it
    assert.deepEqual(await flags(), []);
    assert.ok(!(await text()).includes('Check the marked fields.'));
    await click('Save changes');
    await see('Changes saved.');
    await closed();
    assert.deepEqual([record.draft.project_name, record.draft.summary, record.draft.phases.length, record.draft.milestones.length, record.offer_version], ['Acme Portal', 'Typed and kept', 5, 4, 2]);
    await shot('edit-7-saved', true);
    await size(1440);

    // What AI left open: shown at once, and saving without a change says so instead of closing.
    await editing(checked({ ...DRAFT, project_name: null }, { check: checkOf({ ...DRAFT, project_name: null }) }), 'manager', { lang: 'de', theme: 'dark' });
    await size(390, 900);
    const german = ['Ergänzen Sie einen Projektnamen.', 'Jede Phase braucht ein Start- und ein Enddatum, und das Ende darf nicht vor dem Start liegen.', 'Jeder Meilenstein braucht ein Fälligkeitsdatum.'];
    assert.deepEqual(await flags(), german.slice(0, 1));
    await click('Änderungen speichern');
    await see('Prüfen Sie die markierten Felder.');
    await focused('#offer-project_name input');
    await fill('Ende', '', '#offer-phases-0');
    await fill('Fällig', '', '#offer-milestones-0');
    await fill('Projektname', 'Portal');
    await click('Änderungen speichern');
    await see(german[2]);
    await focused('#offer-phases-0 .is-end_date input');
    assert.deepEqual(await flags(), german.slice(1));
    assert.equal(await run("const b = document.querySelector('.offer-row .offer-flag').getBoundingClientRect(); return b.left >= 0 && b.right <= innerWidth && b.bottom <= innerHeight && b.top >= 0"), true);
    assert.equal(await run('return document.documentElement.scrollWidth <= innerWidth'), true);
    await shot('edit-8-missing-german-dark-small');

    // Saved from the top while the wrong field is far below: it is not left behind the bar with the buttons.
    await fill('Ende', '2027-03-19', '#offer-phases-0');
    await fill('Fällig', '2027-01-29', '#offer-milestones-0');
    await fill('Fällig', '', '#offer-milestones-3');
    await run("document.querySelector('#offer-project_name input').focus(); document.querySelector('#offer-project_name').scrollIntoView();");
    await click('Änderungen speichern');
    await focused('#offer-milestones-3 .is-due_date input');
    await wait(300);
    assert.equal(await run("return document.querySelector('.offer-row .offer-flag').getBoundingClientRect().bottom <= document.querySelector('.offer-savebar').getBoundingClientRect().top"), true, 'behind the bar');
  },
  async 'edit: a change by someone else is not overwritten'() {
    const record = checked();
    await editing(record, 'am');
    await fill('Project name', 'Mine');
    Object.assign(record, { draft: { ...DRAFT, project_name: 'Theirs' }, offer_version: 2 });
    await click('Save changes');
    await see('Someone else changed this offer in the meantime. Your changes are not saved.');
    await wait(400); // the current offer has arrived; the inputs stay
    assert.equal(await run("return document.querySelector('#offer-project_name input').value"), 'Mine');
    assert.equal(record.draft.project_name, 'Theirs');
    assert.equal(await run("return [...document.querySelectorAll('button')].find((b) => b.textContent === 'Save changes').disabled"), true);
    await shot('edit-3-conflict');
    await run('window.answer = true');
    await click('Load the current offer');
    await see('Theirs');
    await press('Edit the project details');
    await fill('Project name', 'Both');
    await click('Save changes');
    await closed();
    assert.equal(db.sent.at(-1).version, 2);
    // Sent by someone else while it is edited: the text stays until it is given up.
    await press('Edit the project details');
    await fill('Project name', 'Too late');
    Object.assign(record, { offer_status: 'sent', project_manager: person('pm', 'Pat Projects'), sent_by: person('manager', 'Mika Manager'), sent_at: '2027-01-12T10:00:00Z' });
    await click('Save changes');
    await see('This offer was sent in the meantime');
    await wait(400);
    assert.equal(await run("return document.querySelector('#offer-project_name input').value"), 'Too late');
    await click('Load the current offer');
    await see('This offer was sent to Pat Projects on 12 Jan 2027');
    assert.ok(!(await texts('button')).includes('Edit'));
  },
  async 'send: who is chosen at first'() {
    const chosen = () => run("return document.querySelector('.offer-send select').value");
    const idea = person('pm2', 'Lee Leads');
    const note = 'Suggested: Lee Leads leads the most projects of this client.';
    const ready = async (record) => { await review(record, 'am'); await until(() => run("return document.querySelectorAll('.offer-send option').length > 1"), 'the Project Managers'); };
    // Suggested: selected and named as such, but neither assigned nor sent.
    const record = checked(DRAFT, { idea });
    await ready(record);
    await until(async () => (await chosen()) === 'pm2', 'the suggestion');
    await see(note);
    await see('Lee Leads gets the offer and a notification.');
    assert.ok(!(await text()).includes('Select Lee Leads'));
    assert.equal(await sendable(), true);
    await shot('send-4-suggested', true);
    await size(1440);
    assert.deepEqual([db.sent, record.project_manager, record.offer_status], [[], null, 'draft']);
    // Another choice stays when the offer comes again, also with another suggestion, and an empty one as well.
    for (const [name, id] of [['Pat Projects', 'pm'], ['Choose a Project Manager', '']]) {
      await fill('Project Manager', name);
      await see(note);
      await see('Select Lee Leads');
      await press('Edit the project details');
      await fill('Project name', `Portal ${id}`);
      await click('Save changes');
      await closed();
      assert.equal(await chosen(), id);
    }
    assert.equal(await sendable(), false);
    await see('Choose the Project Manager who gets the offer.');
    await click('Select Lee Leads');
    assert.equal(await chosen(), 'pm2');
    // Refused, and meanwhile somebody else is suggested: who was confirmed stays.
    Object.assign(record, { offer_version: 9, idea: person('pm', 'Pat Projects') });
    await click(SEND);
    await see('It was not sent. Check it again, then send it.');
    await see('Suggested: Pat Projects');
    assert.equal(await chosen(), 'pm2');
    await until(sendable, 'the button again');
    await click(SEND);
    await see('Project offer sent to Lee Leads.');
    assert.equal(db.sent.at(-1).project_manager_id, 'pm2');

    // Somebody is assigned: nobody else is suggested.
    await ready(checked(DRAFT, { project_manager: person('pm', 'Pat Projects'), idea }));
    assert.equal(await chosen(), 'pm');
    assert.ok(!(await text()).includes('Suggested:'));
    // Nobody to suggest (a new client, a tie), and somebody who can not get offers.
    for (const none of [null, person('gone', 'Gina Gone')]) {
      await ready(checked(DRAFT, { idea: none }));
      assert.deepEqual([await chosen(), await sendable()], ['', false]);
      await see('Choose the Project Manager who gets the offer.');
      assert.ok(!/Suggested:|Gina Gone/.test(await text()));
    }
  },
  async 'send: the suggestion is only a suggestion, and sending ends the editing'() {
    const record = checked(DRAFT, { idea: person('pm2', 'Lee Leads'), check: { ready: true, issues: [], warnings: [{ field: 'phases.0.start_date', issue: 'outside_project', message: 'This date is outside the project period.' }] } });
    await review(record, 'am');
    await see('Suggested: Lee Leads leads the most projects of this client.');
    await see('Lee Leads gets the offer and a notification. After that, nobody can change it.');
    assert.equal(await sendable(), true); // a warning does not stop it
    await fill('Project Manager', 'Pat Projects');
    await see('Pat Projects gets the offer');
    await shot('send-1-ready', true);
    await size(1440);
    let release;
    db.hold = new Promise((r) => (release = r));
    await run(`const b = [...document.querySelectorAll('button')].find((x) => x.textContent === '${SEND}'); b.click(); b.click(); b.click();`);
    await see('Sending…');
    release();
    await see('Project offer sent to Pat Projects.');
    assert.deepEqual(db.sent, [{ version: 1, project_manager_id: 'pm' }]);
    await see('This offer was sent to Pat Projects on 12 Jan 2027 and can’t be changed.');
    assert.equal(await run("return document.querySelector('.pp-head .pp-badge').textContent"), 'With Project Manager');
    assert.equal(await run("return document.querySelector('[aria-current=step] strong').textContent"), 'Accept and create project');
    assert.deepEqual(await texts('.offer-check dd'), ['Pat Projects', 'Alex Account', '12 Jan 2027']);
    assert.equal(await run("return document.querySelectorAll('.offer-send, .offer-edit, .offer-head .btn').length"), 0);
    for (const s of ['Acme Order Portal', DRAFT.description, '5 phases · 5 milestones', 'Robin Client']) await see(s);
    assert.ok(!/lock/i.test(await text()));
    await shot('send-2-sent', true);
    await size(1440);
    // Opened again, by the Manager too, it only reads. The Project Manager can accept it on the same page.
    await review(record, 'manager');
    assert.equal(await run("return document.querySelectorAll('.offer-send, .offer-head .btn').length"), 0);
    await open('pm', { path: `/pre-projects/${record.id}` });
    await see('Accept and create the project');
    assert.equal(await run("return document.querySelectorAll('.offer-review').length"), 1);
  },
  async 'send: blocked while something is missing, open once it is saved'() {
    const record = checked({ ...DRAFT, project_name: null }, { project_manager: person('pm', 'Pat Projects') });
    record.check = checkOf(record.draft);
    record.check.issues[0].message = 'Add a project name.';
    await review(record, 'manager');
    assert.equal(await run("return document.querySelector('.offer-send select').selectedOptions[0].text"), 'Pat Projects');
    assert.equal(await sendable(), false);
    await see('Complete what is missing, then you can send the offer.');
    await press('Edit the project details');
    await until(() => run("return !!document.querySelector('.offer-edit')"), 'the form');
    assert.deepEqual(await texts('#offer-project_name .offer-flag'), ['Add a project name.']);
    await fill('Project name', 'Named');
    await click('Save changes');
    await closed();
    await until(sendable, 'the button');
    assert.equal(await run("return document.querySelectorAll('.offer-issues').length"), 0);
  },
  async 'send: a refusal is explained and can be tried again'() {
    const record = checked(DRAFT, { project_manager: person('gone', 'Gina Gone') });
    await review(record, 'am');
    await see('Not active any more'); // assigned, but not in the list of active ones
    assert.equal(await sendable(), false);
    await fill('Project Manager', 'Pat Projects');
    for (const [mode, message] of [
      ['offline', 'No connection to the server.'], [[409, 'VERSION_CONFLICT', 'RAW'], 'It was not sent. Check it again, then send it.'], [[422, 'OFFER_NOT_READY', 'RAW'], 'The offer is not complete yet.'],
      [[409, 'NO_PROJECT_MANAGER', 'RAW'], 'Choose the Project Manager who gets the offer.'], [[422, 'VALIDATION_ERROR', 'RAW', [{ field: 'project_manager_id', issue: 'wrong_role', message: 'RAW' }]], 'This Project Manager can’t get the offer.'],
      [[409, 'OFFER_STATUS', 'RAW'], 'This offer can’t be sent any more.'], [[500, 'INTERNAL_ERROR', 'RAW'], 'The offer could not be sent. Try again.'],
    ]) {
      db.mode = mode;
      await click(SEND);
      await see(message);
      db.mode = '';
      await until(sendable, 'the button again');
      assert.ok(!/RAW|req-1/.test(await text()), message);
      await run("document.querySelectorAll('.toast button').forEach((b) => b.click())");
    }
    record.draft = { ...DRAFT, project_name: 'Theirs' };
    record.offer_version = 2;
    await click(SEND);
    await see('Theirs'); // what changed is on the page before it is sent
    assert.equal(record.offer_status, 'draft');
    await until(sendable, 'the button again');
    await click(SEND);
    await see('This offer was sent to Pat Projects');
    assert.equal(db.sent.at(-1).version, 2);
  },
  async 'edit and send: German, dark and small'() {
    const record = checked(GAPS, { check: GAPS_CHECK, idea: person('pm2', 'Lee Leads'), account_manager: null, client: null });
    await editing(record, 'manager', { lang: 'de', theme: 'dark' });
    for (const s of ['Projektdetails', 'Kunde (rechtlicher Name)', 'Ergänzen Sie einen Projektnamen.', '+ Phase hinzufügen', 'Änderungen speichern', 'Speichern oder verwerfen Sie zuerst Ihre Änderungen.', 'Closing (nicht in der Liste)', 'Vorschlag: Lee Leads leitet die meisten Projekte dieses Kunden.']) await see(s);
    await shot('edit-4-german-dark', true);
    await size(390, 900);
    await wait(200);
    assert.equal(await run('return document.documentElement.scrollWidth <= innerWidth'), true);
    assert.deepEqual(await run("return [...document.querySelectorAll('.offer-review :is(input, select, textarea, button)')].filter((e) => { const b = e.getBoundingClientRect(); return b.right > innerWidth || b.left < 0; }).map((e) => e.outerHTML)"), []);
    await shot('edit-5-small-german-dark', true);
    await size(1440);
    const ready = checked(DRAFT, { project_manager: person('pm', 'Pat Projects') });
    await review(ready, 'am', { lang: 'de' });
    await click('Projektangebot an Projektmanager senden');
    await see('Projektangebot an Pat Projects gesendet.');
    await see('Dieses Angebot wurde am 12. Jan. 2027 an Pat Projects gesendet');
    for (const s of ['Gesendet an', 'Gesendet von', 'Gesendet am', 'Beim Projektmanager']) await see(s);
    await size(390, 900);
    assert.equal(await run('return document.documentElement.scrollWidth <= innerWidth'), true);
    await shot('send-3-small-german', true);
  },
  async 'German, dark and small'() {
    await size(390, 900);
    await open('am', { lang: 'de', theme: 'dark' });
    await see('Angebots-PDF hier ablegen');
    assert.equal(await run('return document.documentElement.scrollWidth <= innerWidth'), true);
    await shot('11-german-dark-small');
    await size(1440);
    await choose(pdf('Angebot_Acme.pdf'));
    await see('Andere Datei wählen');
    await click('Angebot hochladen');
    await see('Das Angebot wird gelesen und die Projektdetails werden erstellt…');
    await shot('12-german-reading');
    finish(db.records[0], 'failed', 'timeout', 'AI could not read this offer right now. Try again in a minute.');
    await see('Die KI konnte dieses Angebot gerade nicht lesen.');
    for (const s of ['Erneut versuchen', 'Zurück zu den Angeboten']) await see(s);
    await size(390, 900);
    assert.equal(await run('return document.documentElement.scrollWidth <= innerWidth'), true);
    await shot('13-german-failed-small');
  },
  async 'cards: a Project Manager finds the offers sent to them'() {
    delivered();
    delivered('pm', { ...DRAFT, client: 'Borealis AG', project_name: 'Service Desk', summary: `${'A long summary that says a lot about the project. '.repeat(6)}`, phases: DRAFT.phases.slice(0, 1), milestones: DRAFT.milestones.slice(0, 1) }, { sent_by: person('manager', 'Mika Manager'), sent_at: '2027-01-13T10:00:00Z' });
    delivered('pm2', { ...DRAFT, client: 'Somebody else' });
    checked({ ...DRAFT, client: 'Secret draft' }, { client_name: 'Planned AG', project_manager: person('pm', 'Pat Projects') });
    delivered('pm', { ...DRAFT, client: 'Done GmbH' }, { offer_status: 'accepted', project_id: 'p1' });
    await open('pm');
    await see('2 offers ready to become a project');
    await see('Planned AG');
    const items = await texts('.offer-item');
    assert.equal(items.length, 2);
    for (const s of ['From Mika Manager · 13 Jan 2027', 'Borealis AG', 'Service Desk', '1 phase · 1 milestone']) assert.ok(items[0].includes(s), s);
    for (const s of ['From Alex Account · 12 Jan 2027', 'Acme GmbH', 'Acme Order Portal', 'A portal where', '5 phases · 5 milestones', '11 Jan 2027 to 11 Jun 2027']) assert.ok(items[1].includes(s), s);
    const page = await text();
    for (const s of ['Somebody else', 'Secret draft', 'Upload an offer']) assert.ok(!page.includes(s), s);
    assert.deepEqual((await texts('.pm-list tbody th a')).sort(), ['Acme GmbH', 'Borealis AG', 'Done GmbH', 'Planned AG'].sort()); // everything of theirs is still in the list
    assert.ok(page.includes('Offer not sent yet'));
    assert.equal(db.calls.filter((c) => /pre-projects\/r\d/.test(c)).length, 0); // no request per card
    assert.equal(db.lists.filter((l) => l.includes('offer_status=sent')).length, 1);
    await shot('cards-1-waiting', true);
    await size(1440);
    await run("document.querySelectorAll('.offer-item a')[1].click()");
    await until(async () => (await path()) === '/pre-projects/r2', 'the offer');
    await see('Acme Order Portal');
  },
  async 'cards: nothing waiting, several pages, and no connection'() {
    await open('pm');
    await see('No offers are waiting for you');
    await see('When an Account Manager sends you an offer, it appears here in Pre-Projects and in your notifications.');
    assert.equal(await run("return document.querySelector('#pm-pre-title').textContent"), 'Pre-Projects');
    assert.equal(await run("return document.querySelectorAll('.client-nav-count').length"), 0);
    await shot('cards-2-empty');
    for (let i = 1; i <= 8; i++) delivered('pm', { ...DRAFT, client: `Client ${i}` });
    await open('pm');
    await see('8 offers ready to become a project');
    await see('Showing 1–6 of 8 offers');
    await run("[...document.querySelectorAll('.offer-cards nav button')].at(-1).click()");
    await see('Showing 7–8 of 8 offers');
    assert.equal(await run("return document.querySelectorAll('.offer-item').length"), 2);
    db.mode = 'offline';
    await open('pm');
    await see('We couldn’t load your offers');
    db.mode = '';
    await run("document.querySelector('.offer-cards-note button').click()");
    await see('8 offers ready to become a project');
  },
  async 'badge: the number follows the server and stops with the session'() {
    const WAITING = 'GET /pre-projects/waiting-offers';
    const badge = () => run("return document.querySelector('.client-nav-count')?.textContent ?? null");
    // Half a minute passes in half a second.
    const { identifier } = await cdp('Page.addScriptToEvaluateOnNewDocument', { source: 'const every = window.setInterval; window.setInterval = (f, ms, ...a) => every(f, ms === 30000 ? 500 : ms, ...a);' });
    try {
      const first = delivered();
      db.notes = [note(first), note(first, { id: 'n2' }), note(first, { id: 'n3' })]; // unread notifications are another number
      await open('pm', { path: '/projects', ready: '.nt-bell' });
      await until(async () => (await badge()) === '1', 'one waiting');
      assert.equal(await run("return document.querySelector('.client-nav-count').getAttribute('aria-label')"), '1 offer waiting for you');
      assert.equal(await run("return document.querySelector('.client-nav-count').closest('a').getAttribute('href')"), '/pre-projects');
      delivered();
      await until(async () => (await badge()) === '2', 'the next one by itself');
      await run("document.querySelector('.client-nav-count').closest('a').click()");
      await see('2 offers ready to become a project');
      first.offer_status = 'accepted';
      await until(async () => (await badge()) === '1', 'one less');
      await see('1 offer ready to become a project'); // the cards follow the number
      await click('Log out');
      await until(async () => (await path()) === '/login', 'signed out');
      const asked = calls(WAITING);
      await wait(1300);
      assert.equal(calls(WAITING), asked);
      for (const who of ['am', 'manager', 'admin', 'developer']) {
        await open(who);
        await wait(700);
        assert.equal(await badge(), null, who);
      }
      db.tab = false;
      await open('pm', { path: '/projects', ready: '.nt-bell' });
      await wait(700);
      assert.equal(await badge(), null);
      assert.equal(calls(WAITING), asked); // only a Project Manager with the tab asks
    } finally {
      await cdp('Page.removeScriptToEvaluateOnNewDocument', { identifier });
    }
  },
  async 'list: file, upload and offer status for the Account Manager and the Manager'() {
    checked({ ...DRAFT, client: null }, { client_name: 'Scan_0815', file: 'Scan_0815.pdf', by: person('manager', 'Mika Manager') });
    delivered('pm', DRAFT, { status: 'Won', project_type: 'Fixed price', size_tier: 'M', decision_date: '2027-02-01' });
    for (const who of ['am', 'manager']) {
      await open(who);
      await see('Acme_Offer_v1.pdf');
      const heads = await texts('.pm-list thead th');
      assert.deepEqual(heads, ['Client', 'File', 'Uploaded', 'Project Manager', 'Account Manager', 'Status']);
      const rows = await run("return [...document.querySelectorAll('.pm-list tbody tr')].map((r) => Object.fromEntries([...r.children].map((c, i) => [document.querySelectorAll('.pm-list thead tr > *')[i].innerText, c.innerText.replace(/\\s*\\n\\s*/g, ' | ')])))");
      const [sent, unknown, bare] = rows;
      assert.deepEqual([sent.File, sent.Uploaded, sent['Project Manager'], sent['Account Manager'], sent.Status], ['Acme_Offer_v1.pdf', '11 Jan 2027 | Alex Account', 'Pat Projects', 'Alex Account', 'With Project Manager']);
      assert.ok(sent.Client.includes('Fixed price · M'));
      assert.ok(unknown.Client.startsWith('Client not known yet') && !unknown.Client.includes('Scan_0815'), unknown.Client);
      assert.deepEqual([unknown.File, unknown.Uploaded, unknown.Status], ['Scan_0815.pdf', '11 Jan 2027 | Mika Manager', 'Check and send']);
      assert.deepEqual([bare.Client.split(' | ')[0], bare.File, bare.Uploaded, bare.Status], ['Nordwind AG', 'Project Offer missing', '–', 'Qualified']);
      await shot(`list-1-${who}`, true);
      await size(1440);
    }
    assert.equal(db.calls.filter((c) => /pre-projects\/r\d/.test(c)).length, 0);
  },
  async 'list: the filter goes by the status that is shown, with search and pages'() {
    for (let i = 0; i < 17; i++) checked({ ...DRAFT, client: `Acme ${i}` });
    delivered('pm', DRAFT, { client_name: 'Sent GmbH' });
    delivered('pm', DRAFT, { client_name: 'Done GmbH', offer_status: 'accepted', project_id: 'p1' });
    add({ client_name: 'Old GmbH', offer_status: 'locked', offer_missing: false, by: person('am', 'Alex Account'), file: null });
    add({ client_name: 'Lead GmbH', status: 'New' });
    const names = () => run("return [...document.querySelectorAll('.pm-list tbody th a')].map((a) => a.textContent)");
    const pick = async (value, expected) => {
      await run(`const e = document.querySelector('.pm-list-tools select'); e.value = ${JSON.stringify(value)}; e.dispatchEvent(new Event('change', { bubbles: true }));`);
      await until(async () => JSON.stringify(await names()) === JSON.stringify(expected), `${value}: ${expected}`);
    };
    const options = () => run("return [...document.querySelectorAll('.pm-list-tools optgroup')].map((g) => [g.label, ...[...g.children].map((o) => o.textContent)])");
    for (const who of ['am', 'manager']) {
      await open(who);
      await see('Acme 1');
      const [offer, bare] = await options();
      assert.deepEqual(offer, ['Project Offer', 'Reading', 'Could not read', 'Check and send', 'With Project Manager', 'Accepted · project created', 'Locked', 'Incomplete']);
      assert.deepEqual(bare.slice(0, 2), ['Without an offer', 'All without an offer']);
      await pick('offer:sent', ['Sent GmbH']);
      await pick('offer:accepted', ['Done GmbH']);
      assert.deepEqual(await texts('.offer-status-cell'), ['Accepted · project created']);
      await pick('offer:locked', ['Old GmbH']);
      await pick('offer:reading', []);
      await see('No Pre-Projects match');
      await run(`const e = document.querySelector('.pm-list-tools select'); e.value = 'offer:draft'; e.dispatchEvent(new Event('change', { bubbles: true }));`);
      await see('of 17 Pre-Projects');
      assert.equal((await names()).length, 15);
      await run("[...document.querySelectorAll('.workdesk-list-footer button, .workdesk-list nav button')].filter((b) => !b.disabled).at(-1).click()");
      await until(async () => (await names()).length === 2, 'the second page');
      await run(`const e = document.querySelector('.pm-list-tools input'); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(e, 'acme 3'); e.dispatchEvent(new Event('input', { bubbles: true }));`);
      await until(async () => JSON.stringify(await names()) === '["Acme 3"]', 'search within the status');
      if (who === 'am') await shot('list-3-filtered');
    }
    assert.equal(db.calls.filter((c) => /pre-projects\/r\d/.test(c)).length, 0); // nothing is asked per row
    db.records = db.records.filter((r) => !r.offer_status);
    await open('manager');
    await see('Lead GmbH');
    await pick('none', await names());
    await pick('status:New', ['Lead GmbH']);

    // The Project Manager: only what was sent to them; the rest counts as no offer.
    db.records = [];
    checked(DRAFT, { client_name: 'Hidden GmbH', status: 'Qualified', project_manager: person('pm', 'Pat Projects') });
    delivered('pm', DRAFT, { client_name: 'Done GmbH', offer_status: 'accepted', project_id: 'p1' });
    delivered('pm2', DRAFT, { client_name: 'Other GmbH' });
    await open('pm');
    await see('Hidden GmbH');
    assert.deepEqual((await options())[0], ['Project Offer', 'With Project Manager', 'Accepted · project created']);
    const page = await text();
    for (const s of ['Qualified', 'Offer not sent yet', 'Accepted · project created']) assert.ok(page.includes(s), s);
    for (const s of ['Check and send', 'Other GmbH']) assert.ok(!page.includes(s), s);
    assert.ok(!(await texts('.pm-list tbody td')).includes('New'));
    await pick('none', ['Hidden GmbH']);
    await pick('offer:accepted', ['Done GmbH']);
    await shot('list-4-pm');

    // While the project is being created the list says so too; it is not a status of the server.
    db.records = [];
    const record = delivered();
    await open('pm', { path: `/pre-projects/${record.id}` });
    await see('Accept and create project');
    let release;
    db.hold = new Promise((r) => (release = r));
    await click('Accept and create project');
    await see('Creating the project…');
    await run("document.querySelector('.pp-back').click()");
    await see('Accepting');
    assert.ok((await texts('.pm-list tbody .pp-badge')).includes('Accepting'));
    assert.equal(record.offer_status, 'sent');
    db.hold = null;
    release();
    await until(async () => (await texts('.pm-list tbody .pp-badge')).includes('Accepted · project created') || (await path()).startsWith('/projects/'), 'accepted');
  },
  async 'notification: who sent it, for which client, and it opens the offer'() {
    const record = delivered();
    db.notes = [note(record)];
    await open('pm', { path: '/projects', ready: '.nt-bell' });
    await until(() => run("return document.querySelector('.client-nav-count')?.textContent === '1'"), 'the number');
    await run("document.querySelector('.nt-bell').click()");
    await see('New offer from Alex Account');
    assert.ok((await texts('.nt-meta'))[0].startsWith('Acme GmbH · '), (await texts('.nt-meta'))[0]);
    await shot('notification-1');
    await run("document.querySelector('.nt-item').click()");
    await until(async () => (await path()) === `/pre-projects/${record.id}`, 'the offer');
    await see('Acme Order Portal');
    await until(() => run("return document.querySelector('.nt-bell').getAttribute('aria-label') === 'Notifications'"), 'read');
    assert.equal(await run("return document.querySelector('.client-nav-count').textContent"), '1'); // read, but still waiting

    // Accepted meanwhile: the same link shows what became of it.
    Object.assign(record, { offer_status: 'accepted', project_id: 'p1' });
    await open('pm', { path: '/projects', ready: '.nt-bell' });
    await run("document.querySelector('.nt-bell').click()");
    await see('New offer from Alex Account');
    await run("document.querySelector('.nt-item').click()");
    await see('Open project');
    await see('AOP');
    assert.ok(!(await text()).includes('Accept and create the project'));

    // Who sent it reads that it is theirs; the others, and everybody for one from before, which offer it was.
    const told = (more) => note(record, { type: 'offer.accepted', actor: person('pm', 'Pat Projects'), params: { code: record.code, client: 'Acme GmbH', project: 'AOP', name: 'Acme Order Portal', ...more } });
    const WHICH = 'The offer for Acme GmbH was accepted. The project Acme Order Portal was created.';
    for (const [who, more, line, meta] of [
      ['am', { sent_by: 'am' }, 'Your project offer was accepted', 'Acme Order Portal · Acme GmbH · 5 minutes ago'],
      ['manager', { sent_by: 'am' }, WHICH, `${record.code} · 5 minutes ago`],
      ['am', {}, WHICH, `${record.code} · 5 minutes ago`],
    ]) {
      db.notes = [told(more)];
      await open(who);
      await run("document.querySelector('.nt-bell').click()");
      await see(line);
      assert.deepEqual([await texts('.nt-line'), await texts('.nt-meta')], [[line], [meta]]);
      if (more.sent_by === who) await shot('notification-2-accepted');
      await run("document.querySelector('.nt-item').click()");
      await until(async () => (await path()) === `${HOME[who]}/${record.id}`, 'the Pre-Project');
    }
  },
  async 'notification: the panel in German and English, on every width'() {
    const record = delivered('pm', DRAFT, { offer_status: 'accepted', project_id: 'p1' });
    const long = { name: 'Kundenportal für Bestellungen und Lieferungen 2027', client: 'Thomas Beispiel Handelsgesellschaft mbH & Co. KG' };
    const notes = () => [
      note(record, { type: 'offer.accepted', actor: person('pm', 'Pat Projects'), params: { code: record.code, client: 'Acme GmbH', project: 'AOP', name: 'Acme Order Portal', sent_by: 'am' } }),
      note(record, { id: 'n2', type: 'offer.accepted', actor: person('pm', 'Pat Projects'), params: { code: record.code, project: 'KBL', sent_by: 'am', ...long } }),
    ];
    // Nothing in the panel is cut or lies on something else.
    const measured = () => run(`const box = (e) => e.getBoundingClientRect(); const panel = document.querySelector('.nt-panel'), p = box(panel);
      const [title, count, button] = ['h2', '.nt-count', 'button'].map((s) => box(panel.querySelector('.nt-head ' + s)));
      const parts = [...panel.querySelectorAll('.nt-head > *, .nt-line, .nt-meta, .nt-dot')];
      return { inside: parts.every((e) => box(e).left >= p.left && box(e).right <= p.right && e.scrollWidth <= e.clientWidth + 1), screen: p.left >= 0 && p.right <= innerWidth,
        apart: button.top >= title.bottom || button.left >= count.right, oneLine: button.top < title.bottom, head: Math.round(box(panel.querySelector('.nt-head')).height), dots: panel.querySelectorAll('.nt-dot').length }`);
    for (const [lang, theme, width] of [['en', 'light', 1440], ['de', 'light', 1440], ['en', 'dark', 390], ['de', 'dark', 390], ['de', 'light', 320]]) {
      const where = `${lang} ${theme} ${width}`;
      db.notes = notes();
      await size(width, 800);
      await cdp('Emulation.setScrollbarsHidden', { hidden: width < 600 }); // as on a phone
      await open('am', { lang, theme, ready: '.nt-bell' });
      await run("document.querySelector('.nt-bell').click()");
      await see(lang === 'de' ? 'Ihr Projektangebot wurde angenommen' : 'Your project offer was accepted');
      const m = await measured();
      assert.deepEqual([m.inside, m.screen, m.apart, m.dots], [true, true, true, 2], where);
      if (lang === 'en') assert.deepEqual([m.oneLine, m.head], [true, 53], where); // as before
      else assert.equal(await run("return document.querySelector('.nt-head button').textContent"), 'Alle als gelesen markieren');
      assert.ok((await texts('.nt-meta'))[1].endsWith(lang === 'de' ? 'vor 5 Minuten' : '5 minutes ago'), where);
      await shot(`notification-3-${where.replaceAll(' ', '-')}`);
    }
    // With the keyboard: from the bell to the button.
    await run("document.querySelector('.nt-bell').focus()");
    await key('Tab', 9);
    assert.equal(await run('return document.activeElement.textContent'), 'Alle als gelesen markieren');
    await key('Enter', 13);
    await until(() => run("return !document.querySelector('.nt-dot') && !document.querySelector('.nt-count')"), 'all read');
    assert.equal(calls('POST /me/notifications/read-all'), 1);
    await cdp('Emulation.setScrollbarsHidden', { hidden: false });
    await size(1440);
  },
  async 'cards and list: German, dark and small'() {
    const record = delivered();
    delivered('pm', { ...DRAFT, client: 'Donaudampfschifffahrtsgesellschaft Beteiligungsverwaltungs GmbH' });
    db.notes = [note(record)];
    await open('pm', { lang: 'de', theme: 'dark' });
    for (const s of ['2 Angebote können zum Projekt werden', 'Von Alex Account · 12. Jan. 2027', '5 Phasen · 5 Meilensteine', '11. Jan. 2027 bis 11. Juni 2027', 'Angebot öffnen']) await see(s);
    await run("document.querySelector('.nt-bell').click()");
    await see('Neues Angebot von Alex Account');
    await shot('cards-3-german-dark');
    await run("document.querySelector('.nt-bell').click()");
    await size(390, 900);
    await wait(300);
    assert.equal(await run('return document.documentElement.scrollWidth <= innerWidth'), true);
    await shot('cards-4-german-dark-small', true);
    await size(390, 900);
    await run("document.querySelector('.client-menu-toggle').click()");
    await until(() => run("return document.querySelector('.client-nav-count')?.getBoundingClientRect().width > 0"), 'the number in the menu');
    await shot('cards-5-menu-small');
    db.records = [];
    await open('pm', { lang: 'de' });
    await see('Es warten keine Angebote auf Sie');
    await size(1440);
    checked();
    await open('am', { lang: 'de', theme: 'dark' });
    for (const s of ['Alle Angebote', 'Datei', 'Hochgeladen', 'Prüfen und senden', 'Acme_Offer_v1.pdf']) await see(s);
    assert.ok((await run("return document.querySelector('.pm-list-tools select').textContent")).includes('Angenommen · Projekt erstellt'));
    await size(390, 900);
    assert.equal(await run('return document.documentElement.scrollWidth <= innerWidth'), true);
    await shot('list-2-german-dark-small', true);
  },
  async 'accept: from the card to the new project'() {
    const record = delivered();
    delivered('pm', { ...DRAFT, client: 'Borealis AG' });
    db.warnings = [{ field: 'account_manager_id', issue: 'not_their_client', message: 'RAW' }];
    await open('pm');
    await see('2 offers ready to become a project');
    await run("document.querySelectorAll('.offer-item a')[1].click()");
    await see('Accept and create the project');
    const page = await text();
    for (const s of ['Acme Order Portal', DRAFT.description, 'Acme Group', '5 phases · 5 milestones', 'Robin Client', 'Specification approved', 'Acme_Offer_v1.pdf', 'Open the PDF', 'p. 27', 'Step 3 · your turn', 'With Project Manager', 'Alex Account', '12 Jan 2027',
      'When you accept, the project is created with everything on this page: 5 phases, 5 milestones and 2 client contacts. Nothing to type.']) assert.ok(page.includes(s), s);
    for (const s of ['Send to the Project Manager', SEND, 'Suggested', 'Details are locked']) assert.ok(!page.includes(s), s);
    assert.equal(await run("return document.querySelectorAll('.pm-pre :is(input, select, textarea), .offer-head .btn').length"), 0);
    assert.equal(await run("return document.querySelector('[aria-current=step] strong').textContent"), 'Accept and create project');
    await shot('accept-1-review', true);
    await size(1440);

    let release;
    db.hold = new Promise((r) => (release = r));
    await run(`const b = [...document.querySelectorAll('button')].find((x) => x.textContent === '${ACCEPT}'); b.focus(); b.click(); b.click(); b.click();`);
    await see('Creating the project…');
    await see('Offer accepted · creating the project');
    assert.deepEqual(await lines(), LINES.map((l) => ['', l]));
    assert.ok(!/None in this offer|No client contacts/.test((await texts('.offer-check'))[0]));
    assert.equal(await run("return document.querySelector('.pp-head .pp-badge').textContent"), 'Accepting');
    assert.ok(!/%/.test((await texts('.offer-check'))[0]));
    // Leaving and coming back does not offer it a second time.
    await run("document.querySelector('.pp-back').click()");
    await see('2 offers ready');
    await run("document.querySelectorAll('.offer-item a')[1].click()");
    await see('Creating the project…');
    assert.equal(await run("return document.querySelector('.offer-send .btn').disabled"), true);
    await shot('accept-2-accepting');
    assert.deepEqual(db.sent, [{ version: 1 }]);
    db.hold = null;
    release();
    await until(async () => (await text()).includes('Accepted · project created'), 'accepted');
    assert.equal(await run("return document.querySelector('.client-nav-count').textContent"), '1');

    // The usual way, without leaving: it lands on the project.
    Object.assign(record, { offer_status: 'sent', project_id: null });
    await review(record, 'pm');
    await record_marks();
    db.hold = new Promise((r) => (release = r));
    await click(ACCEPT);
    await wait(600);
    assert.deepEqual(await run('return window.marks'), ['....']);
    db.hold = null;
    release();
    await until(async () => (await path()) === '/projects/p1', 'the project');
    assert.deepEqual(await run('return window.marks'), ['....', '✓✓✓✓']); // together, and only with the answer
    await see('Offer accepted and project created: 5 phases, 5 milestones and 2 client contacts.');
    for (const s of ['Acme Order Portal · AOP', 'Next: add the team and split the first milestone into tasks.', 'Alex Account is not an Account Manager of “Acme Group” and will not see the project.']) await see(s);
    await until(async () => { const p = await text(); return ['Project code', 'Start date', 'Acme Group', 'Pat Projects', 'Specification'].every((s) => p.includes(s)); }, 'the details');
    await until(() => run("return document.querySelector('.client-nav-count')?.textContent === '1'"), 'one less waiting');
    await shot('accept-3-project');
    await click('See the plan');
    await until(async () => (await path()) === '/projects/p1/milestones', 'the plan');
    await see('Specification');
    await run("document.querySelector('.tabs a[href$=\"/offer\"]').click()");
    await see('Robin Client');
    for (const s of ['Specification approved', DRAFT.description, 'Open the PDF', 'This offer was accepted and can’t be changed.']) await see(s);
    await shot('accept-4-project-offer', true);
    await size(1440);
    await run("document.querySelector('a[href=\"/pre-projects\"]').click()");
    await see('1 offer ready to become a project');
    await until(async () => (await texts('.offer-item')).length === 1, 'one card');
  },
  async 'accept: an empty plan, and what stands in the way'() {
    const bare = delivered('pm', { ...DRAFT, phases: [], milestones: [], client_contacts: [] });
    await review(bare, 'pm');
    await see('0 client contacts. Nothing to type. There are no phases or milestones in this offer.');
    assert.ok(!(await text()).includes('can be sent without'));
    await record_marks();
    let release;
    db.hold = new Promise((r) => (release = r));
    await click(ACCEPT);
    await see('No client contacts in the offer');
    assert.deepEqual(await lines(), LINES.map((l, i) => [i === 1 || i === 2 ? '–' : '', l]));
    assert.equal((await texts('.offer-progress small')).filter((s) => s === 'None in this offer').length, 2);
    await shot('accept-10-accepting-empty');
    db.hold = null;
    release();
    await see('Offer accepted and project created: 0 phases, 0 milestones and 0 client contacts. Next: add the team and the first tasks.');
    assert.deepEqual(await run('return window.marks'), ['.––.', '✓––✓']);

    const stuck = delivered('pm', DRAFT, { accept_issues: [{ field: 'client_organisation_id', issue: 'unknown_client', message: 'RAW' }, { field: 'phases.1.end_date', issue: 'before_start', message: PHASE_DATES }] });
    await review(stuck, 'pm');
    await see('The project can’t be created yet');
    await see('“Acme Group” is not an active client any more. An Administrator has to activate it again.');
    await see(PHASE_DATES);
    assert.equal(await run("return document.querySelector('.offer-send .btn').disabled"), true);
    await run("document.querySelector('.offer-issues li:nth-child(2) button').click()");
    assert.equal(await run('return document.activeElement.id'), 'offer-phases-1');
    await shot('accept-5-blocked');
    assert.equal(db.sent.length, 1);
  },
  async 'accept: a refusal is explained, and the page shows how things are'() {
    const record = delivered();
    await review(record, 'pm');
    for (const [mode, message] of [
      [[409, 'OFFER_OUTDATED'], 'the client or a team member is not active any more'], [[409, 'DUPLICATE_CODE'], 'Another project was created at the same moment.'],
      [[422, 'OFFER_NOT_READY'], 'The offer is not complete, so the project can’t be created from it.'], [[429, 'RATE_LIMITED'], 'Too many requests.'], [[409, 'SOMETHING_NEW'], 'The project could not be created. Try again.'],
    ]) {
      const loaded = calls(`GET /pre-projects/${record.id}/offer`);
      db.accept = mode;
      await click(ACCEPT);
      await see(message);
      await until(acceptable, 'ready again');
      assert.deepEqual(await lines(), [], message);
      assert.ok((await text()).includes('Step 3 · your turn'), message);
      assert.ok(calls(`GET /pre-projects/${record.id}/offer`) > loaded, message); // looked again first
      assert.ok(!(await text()).includes('RAW'));
      assert.equal(await run("return document.querySelector('.pp-head .pp-badge').textContent"), 'With Project Manager');
    }
    Object.assign(record, { offer_version: 2, draft: { ...DRAFT, project_name: 'Changed name' } });
    await click(ACCEPT);
    await see('This offer has changed in the meantime.');
    await see('Changed name');
    await until(acceptable, 'ready again');
    await click(ACCEPT);
    await see('Changed name · AOP');
    assert.equal(db.sent.at(-1).version, 2);

    // Accepted in another window.
    const other = delivered();
    await review(other, 'pm');
    Object.assign(other, { offer_status: 'accepted', project_id: 'p2' });
    await click(ACCEPT);
    await see('The project was already created from this offer.');
    await see('Open project');
    assert.equal(await run("return document.querySelectorAll('.offer-send').length"), 0);

    // Not theirs any more.
    const moved = delivered();
    await review(moved, 'pm');
    moved.project_manager = person('pm2', 'Lee Leads');
    await click(ACCEPT);
    await see('You can’t accept this offer any more.');
  },
  async 'accept: without a clear answer it looks before it asks again'() {
    const record = delivered();
    await review(record, 'pm');
    await record_marks();
    db.accept = 'lost';
    db.mode = 'offline'; // the offer can't be loaded either
    await click(ACCEPT);
    await see('There was no clear answer from the server.');
    assert.deepEqual(await lines(), []);
    assert.equal(await acceptable(), false);
    await see('The offer could not be loaded again.', 15000);
    assert.equal(await acceptable(), false);
    await shot('accept-6-uncertain');
    db.mode = '';
    db.accept = null;
    await click('Check again');
    await see('The project has not been created yet. You can try again; it is only created once.');
    assert.equal(await acceptable(), true);
    db.accept = [502, 'BAD_GATEWAY'];
    const before = db.sent.length;
    await click(ACCEPT);
    await until(async () => db.sent.length > before && (await acceptable()), 'ready again');
    await see('The project has not been created yet.');
    // This time the project was made, only the answer got lost.
    db.accept = 'late';
    await click(ACCEPT);
    await see('Accepted · project created');
    assert.ok(!(await run('return window.marks')).some((m) => m.includes('✓'))); // never ticked without an answer
    await see('Open project');
    assert.equal(await run("return document.querySelectorAll('.offer-send').length"), 0);
  },
  async 'accept: only the Project Manager can, and an accepted offer stays readable'() {
    const record = delivered();
    for (const who of ['am', 'manager', 'admin']) {
      await review(record, who);
      await see('Sent to');
      assert.equal(await run("return document.querySelectorAll('.offer-send, .offer-head .btn').length"), 0, who);
      assert.ok(!(await text()).includes('your turn'), who);
    }
    Object.assign(record, { offer_status: 'accepted', project_id: 'p1' });
    db.hidden = ['am2'];
    for (const [who, link] of [['pm', '/projects/p1'], ['am', '/account-manager/projects/p1'], ['manager', '/manager/projects/p1'], ['am2', null], ['admin', null]]) {
      await review(record, who);
      await see('This offer was accepted and can’t be changed.');
      await until(() => run("const c = document.querySelector('.offer-check'); return !!c.querySelector('a.btn') || /access/.test(c.innerText) || " + (who === 'admin')), 'the project');
      assert.equal(await run("return document.querySelector('.offer-check a.btn')?.getAttribute('href') ?? null"), link, who);
      const page = await text();
      for (const s of ['Accepted · project created', 'Acme Order Portal', 'Robin Client', 'Open the PDF']) assert.ok(page.includes(s), `${who}: ${s}`);
      assert.equal(await run("return document.querySelectorAll('.offer-send, .offer-head .btn, .pp-assign, .pm-pre :is(input, select)').length"), 0, who);
      if (who === 'pm') await shot('accept-7-accepted', true);
      await size(1440);
    }
    // Saved with the form, before AI read offers: the page and the button from before.
    const old = delivered('pm', DRAFT, { reading: null });
    await open('pm', { path: `/pre-projects/${old.id}` });
    await see('Details are locked');
    await see('Accept offer');
    // Another Project Manager's offer.
    db.mode = '403';
    await open('pm2', { path: `/pre-projects/${old.id}`, ready: '.nt-bell' });
    await see('We couldn’t load the offer');
    assert.ok(!(await text()).includes('Accept offer'));
  },
  async 'accept: German, dark and small, with the keyboard'() {
    const record = delivered();
    db.warnings = [{ field: 'account_manager_id', issue: 'not_their_client', message: 'RAW' }];
    await review(record, 'pm', { lang: 'de', theme: 'dark' });
    for (const s of ['Schritt 3 · Sie sind dran', 'Wenn Sie annehmen, wird das Projekt mit allem auf dieser Seite erstellt: 5 Phasen, 5 Meilensteine und 2 Kundenkontakte. Sie müssen nichts eingeben.']) await see(s);
    await size(390, 900);
    assert.equal(await run('return document.documentElement.scrollWidth <= innerWidth'), true);
    await shot('accept-8-german-dark-small', true);
    await size(390, 900);
    db.accept = [409, 'OFFER_OUTDATED'];
    await click('Annehmen und Projekt erstellen');
    await see('Das Projekt kann nicht erstellt werden');
    await until(acceptable, 'ready again');
    await run("document.querySelector('.offer-send .btn').focus()");
    let release;
    db.hold = new Promise((r) => (release = r));
    await key('Enter', 13);
    await see('Projekt wird erstellt…');
    await see('Wird angenommen');
    await see('Angebot angenommen · Projekt wird erstellt');
    assert.deepEqual((await lines()).map((l) => l[1]), ['Projekt mit Name, Kunde und Terminen', 'Phasen', 'Meilensteine mit Abnahme', 'Projektmanager und Kundenkontakte']);
    assert.equal(await run('return document.documentElement.scrollWidth <= innerWidth'), true);
    await run("document.querySelector('.offer-progress').scrollIntoView({ block: 'center' })");
    await shot('accept-11-accepting-german-dark-small');
    release();
    await see('Angebot angenommen und Projekt erstellt: 5 Phasen, 5 Meilensteine und 2 Kundenkontakte.');
    await see('Alex Account ist kein Account Manager von „Acme Group“');
    assert.equal(await run('return document.documentElement.scrollWidth <= innerWidth'), true);
    await shot('accept-9-project-german-dark-small');
    await press('Schließen');
    await gone('Angebot angenommen und Projekt erstellt');
  },
  async 'settings: the Project Manager changes the project code'() {
    const record = delivered('pm', DRAFT, { offer_status: 'accepted', project_id: 'p1' });
    const input = (what = 'value') => run(`const e = document.querySelector('#ps-code'); return e && e.${what}`);
    const hint = () => run("return document.querySelector('#ps-code-hint').textContent");
    const settings = async (options) => { await open('pm', { path: '/projects/p1/settings', ready: '#ps-code', ...options }); };
    await settings();
    assert.equal(await input(), 'AOP');
    assert.equal(await hint(), '2 to 20 characters: letters, digits, “_” or “-”. Existing tasks keep their numbers; new tasks start with the new code.');
    const off = () => run("return document.querySelector('.ps-btn.primary').disabled");
    assert.equal(await off(), true);
    await shot('settings-1', true);
    await size(1440);
    for (const [value, message] of [['', 'Project code is required.'], ['A', '2 to 20 characters'], ['A B', '2 to 20 characters'], ['-AB', '2 to 20 characters'], ['ÄÖ', '2 to 20 characters']]) {
      await type(value);
      await click('Save changes');
      await until(async () => (await hint()).startsWith(message), `${value}: ${message}`);
      assert.equal(await run("return document.activeElement.id + document.activeElement.getAttribute('aria-invalid')"), 'ps-codetrue');
    }
    assert.equal(db.sent.length, 0);

    // Refused: said in words, and what was typed stays.
    await type('taken');
    for (const [refusal, message] of [
      [[409, 'DUPLICATE_CODE', 'RAW'], 'This project code is already used by a project or another offer.'],
      [[422, 'VALIDATION_ERROR', 'RAW', [{ field: 'code', issue: 'invalid', message: 'RAW' }]], '2 to 20 characters: letters, digits, “_” or “-”.'],
    ]) {
      db.accept = refusal;
      await click('Save changes');
      await until(async () => (await hint()) === message, message);
      assert.equal(await input(), 'taken');
      assert.ok(!(await text()).includes('RAW'));
      if (refusal[0] === 409) await shot('settings-2-taken');
    }
    db.accept = [500, 'INTERNAL_ERROR', 'Something went wrong.'];
    await click('Save changes');
    await see('Something went wrong.');
    assert.equal(await input(), 'taken');

    // Somebody else changed the status: it is loaded, the typed code stays and is saved on top.
    record.project = { status: 'active', version: 2 };
    await click('Save changes');
    await see('The project was changed in the meantime and has been loaded again.');
    await until(() => run("return document.querySelector('.ps select').value === 'active'"), 'the new status');
    assert.equal(await input(), 'taken');
    await type(' shop-1 ');
    let release;
    db.hold = new Promise((r) => (release = r));
    const before = db.sent.length;
    await run("const b = document.querySelector('.ps-btn.primary'); b.click(); b.click(); b.form.requestSubmit();");
    await see('Saving…');
    db.hold = null;
    release();
    await until(async () => (await path()) === '/projects/p1', 'the Overview');
    assert.deepEqual(db.sent.slice(before), [{ version: 2, code: 'SHOP-1' }]);
    await see('SHOP-1');
    await shot('settings-3-overview');
    await run("document.querySelector('.client-nav-count, a[href=\"/pre-projects\"]').closest('a').click()");
    await see('Acme GmbH');
    await run(`document.querySelector('a[href="/pre-projects/${record.id}"]').click()`);
    await see('Open project');
    await see('SHOP-1');

    // Cancel takes the typed code back; German, dark and small.
    await settings({ lang: 'de', theme: 'dark' });
    await size(390, 900);
    await type('x');
    await click('Änderungen speichern');
    await see('2 bis 20 Zeichen');
    await click('Abbrechen');
    assert.equal(await input(), 'SHOP-1');
    await see('Bestehende Aufgaben behalten ihre Nummern; neue Aufgaben beginnen mit dem neuen Kürzel.');
    await see('Projektkürzel und Projektstatus können Sie weiterhin ändern.');
    assert.equal(await run('return document.documentElement.scrollWidth <= innerWidth'), true);
    await shot('settings-4-german-dark-small', true);
    await size(1440);
    db.accept = [409, 'DUPLICATE_CODE', 'RAW'];
    await type('TAKEN');
    await click('Änderungen speichern');
    await see('Dieses Projektkürzel wird schon von einem Projekt oder einem anderen Angebot verwendet.');
    // Nobody else gets this page.
    await open('manager', { path: '/projects/p1/settings', ready: '.nt-bell' });
    assert.equal(await input(), null);
  },
};

const type = (value) => run(`const e = document.querySelector('#ps-code'); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(e, ${JSON.stringify(value)}); e.dispatchEvent(new Event('input', { bubbles: true }));`);

const [part, parts] = (process.env.SHARD ?? '1/1').split('/').map(Number);
let failed = 0;
let passed = 0;
try {
  for (const [name, test] of Object.entries(tests).filter((_, i) => i % parts === part - 1)) {
    if (process.argv[2] && !name.includes(process.argv[2])) continue;
    reset();
    problems.length = 0;
    await size(1440);
    try {
      await test();
      // Refused requests are logged by the browser itself; anything React says is a mistake.
      assert.deepEqual(problems, []);
      passed++;
      console.log(`ok    ${name}`);
    } catch (e) {
      failed++;
      console.log(`FAIL  ${name}\n${e.message}`);
    }
  }
} finally {
  await cdp('Browser.close').catch(() => {});
  socket.close();
  await server.close();
  await wait(500);
  try { rmSync(dir, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 }); } catch { console.log(`left behind: ${dir}`); } // the browser may still hold a file
}
console.log(`${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
