import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError, applyAuth, retryUnlessClientError } from '@/shared/api/client';
import { env } from '@/shared/config/env';

/**
 * Generated reports: a snapshot of project data for a type and a period. The project team uses
 * /projects/{id}/reports; a client makes their own under /client/projects/{id}/own-reports (same steps and shapes).
 */
export type ReportKind = 'tasks' | 'milestones' | 'change_requests' | 'project_status' | 'other' | 'steering' | 'ai';
export type PeriodKind = 'custom' | 'weekly' | 'overall';
export type Audience = 'project_manager' | 'account_manager' | 'client' | 'manager';

export interface ReportBrief {
  id: string;
  project_id: string;
  kind: ReportKind;
  title: string;
  period_kind: PeriodKind;
  period_start: string | null;
  period_end: string | null;
  prepared_by: { id: string; name: string };
  /** Made by a client contact: the team can only read and download it. */
  from_client: boolean;
  generated_at: string;
  shared_with: Audience[];
  shared_at: string | null;
  written_by_ai: boolean;
  /** Who confirmed they read this AI report; null until someone did. */
  reviewed_by: { id: string; name: string } | null;
  reviewed_at: string | null;
  version: number;
  created_at: string;
}

/** One of the six cards of a Project status report (the Project Health report's sections, in order). */
export interface ReportSection {
  key: string;
  title: string;
  colour: string | null;
  status: string | null;
  facts: { label: string; value: string; colour: string | null }[];
  table: { columns: string[]; rows: string[][] } | null;
  note: string | null;
}

/** What a report was narrowed to; empty lists mean "no filter". */
export interface ReportFilters {
  status_ids?: string[];
  assignee_ids?: string[];
  unassigned?: boolean;
  sprint_id?: string | null;
  milestone_states?: ('reached' | 'ahead' | 'late')[];
  request_statuses?: string[];
}

/** One section of a report written by AI. */
export interface WrittenSection {
  heading: string;
  text: string;
  table: { columns: string[]; rows: string[][] } | null;
}

export interface ReportContent {
  kpis: { key: string; label: string; value: string }[];
  distribution: { label: string; category: string | null; count: number }[];
  facts: { key: string; label: string; value: string }[];
  sections: ReportSection[];
  tables: { key: string; heading: string; columns: string[]; rows: string[][]; total_rows: number }[];
  /** Other (AI): the written report. */
  written?: WrittenSection[];
  /** The team's Borek page; null for a client's reports and older ones. */
  document?: { language: 'en' | 'de' } | null;
}

/** How the AI wrote the summary. */
export interface ReportAi {
  prompt: string;
  language: 'en' | 'de';
  /** Written only from what the client may see; otherwise it can not be shared with the client. */
  for_client: boolean;
  /** Someone changed the text afterwards. */
  edited: boolean;
}

export interface StaffReport extends ReportBrief {
  project_name: string;
  project_code: string;
  client_name: string | null;
  summary: string | null;
  /** Other (AI): what the author asked for; null for everyone else. */
  prompt: string | null;
  /** False only for an AI report written from the team's data: it cannot go to the client. */
  client_data: boolean;
  filters: ReportFilters;
  content: ReportContent;
  /** Set when the AI wrote the summary from a prompt. */
  ai: ReportAi | null;
}

/** Body of Generate (POST) and Edit (PUT, plus `version`). */
export interface ReportSettings {
  kind: ReportKind;
  period_kind?: PeriodKind;
  period_start?: string | null;
  period_end?: string | null;
  title?: string | null;
  summary?: string | null;
  filters?: ReportFilters;
  /** Type other: what AI should write from the project data. */
  prompt?: string | null;
  client_data?: boolean;
  language?: 'en' | 'de';
  for_client?: boolean;
}

/** The report as text, in reading order. */
export interface BorekDocument {
  language: 'en' | 'de';
  report_type: string;
  title: string;
  subtitle: string;
  cover_columns: { heading: string; text: string }[];
  in_short: string[];
  basis: string;
  project: string;
  client: string;
  manager: string;
  chapters: {
    kicker: string;
    title: string;
    intro: string | null;
    cards: { heading: string; text: string }[];
    figures: { value: string; label: string }[];
    tables: { caption: string; text: string | null; columns: string[]; rows: string[][] }[];
    takeaway: string;
  }[];
  conclusion: { headline: string; summary: string; ask: string; closing_line: string };
  note: string | null;
}

export interface PageImage { name: 'cover' | 'logo_white' | 'logo_dark'; x: number; y: number; w: number; h: number }

/** The report placed on A4 pages (CSS pixels); the PDF is painted from the same positions. */
export interface ReportPages {
  width: number;
  height: number;
  /** Painted in this order: images, rects, the images over them, texts. */
  pages: {
    images: PageImage[];
    rects: { x: number; y: number; w: number; h: number; fill: string; opacity: number }[];
    over: PageImage[];
    texts: { x: number; y: number; text: string; size: number; weight: number; fill: string; spacing: number; width: number; opacity: number }[];
  }[];
  document: BorekDocument;
}

/** Whose reports: the project team's, or the signed-in client's own. */
export type ReportSide = 'team' | 'client';

const base = (projectId: string, side: ReportSide) => (side === 'client' ? `/client/projects/${projectId}/own-reports` : `/projects/${projectId}/reports`);
const key = (projectId: string, side: ReportSide, ...rest: string[]) => [side === 'client' ? 'own-reports' : 'staff-reports', projectId, ...rest];

export const useStaffReports = (projectId: string, side: ReportSide = 'team', enabled = true) =>
  useQuery({
    enabled,
    queryKey: key(projectId, side),
    queryFn: async () => {
      type Page = { items: ReportBrief[]; total: number };
      if (side === 'client') return api<Page>(base(projectId, side));
      // Every report, however many there are: the server gives at most 100 at a time.
      const page = (n: number) => api<Page>(`${base(projectId, side)}?page_size=100&page=${n}`);
      const first = await page(1);
      const rest = await Promise.all(Array.from({ length: Math.ceil(first.total / 100) - 1 }, (_, i) => page(i + 2)));
      return { items: [first, ...rest].flatMap((p) => p.items), total: first.total };
    },
  });

/** Sprints of the project, for the Task report filter. */
export const useReportSprints = (projectId: string, enabled: boolean) =>
  useQuery({
    queryKey: ['staff-reports', projectId, 'sprints'],
    enabled,
    queryFn: () => api<{ items: { id: string; number: number; name: string }[] }>(`/projects/${projectId}/sprints?page_size=100`),
  });

export const useStaffReport = (projectId: string, reportId: string | undefined, side: ReportSide = 'team') =>
  useQuery({
    queryKey: key(projectId, side, reportId ?? ''),
    enabled: !!reportId,
    retry: retryUnlessClientError,
    queryFn: () => api<StaffReport>(`${base(projectId, side)}/${reportId}`),
  });

/** `version`: an edited or reviewed report has other pages. */
export const useReportPages = (projectId: string, reportId: string, version: number) =>
  useQuery({
    queryKey: key(projectId, 'team', reportId, 'pages', String(version)),
    retry: retryUnlessClientError,
    queryFn: () => api<ReportPages>(`${base(projectId, 'team')}/${reportId}/pages`),
  });

/** Mark an AI report as reviewed by the signed-in person. */
export function useReviewReport(projectId: string, report: ReportBrief) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<StaffReport>(`${base(projectId, 'team')}/${report.id}/review`, { method: 'POST', body: JSON.stringify({ version: report.version }) }),
    onSettled: () => qc.invalidateQueries({ queryKey: key(projectId, 'team') }),
  });
}

export function useCreateReport(projectId: string, side: ReportSide) {
  const qc = useQueryClient();
  return useMutation({
    retry: false,
    mutationFn: (d: ReportSettings) => api<StaffReport>(base(projectId, side), { method: 'POST', body: JSON.stringify(d) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key(projectId, side) }),
  });
}

export function useUpdateReport(projectId: string, report: ReportBrief, side: ReportSide) {
  const qc = useQueryClient();
  return useMutation({
    retry: false, // may be a paid AI call
    mutationFn: (d: ReportSettings) =>
      api<StaffReport>(`${base(projectId, side)}/${report.id}`, { method: 'PUT', body: JSON.stringify({ version: report.version, ...d }) }),
    onSettled: () => qc.invalidateQueries({ queryKey: key(projectId, side) }),
  });
}

/** Send report: the full list of audiences that can view it ([] stops sharing). */
export function useShareReport(projectId: string, report: ReportBrief, side: ReportSide) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (audiences: Audience[]) =>
      api<StaffReport>(`${base(projectId, side)}/${report.id}/share`, { method: 'POST', body: JSON.stringify({ version: report.version, audiences }) }),
    onSettled: () => qc.invalidateQueries({ queryKey: key(projectId, side) }),
  });
}

/** Delete: gone for everyone it was sent to as well. */
export function useDeleteReport(projectId: string, report: ReportBrief, side: ReportSide) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<void>(`${base(projectId, side)}/${report.id}`, { method: 'DELETE' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key(projectId, side), exact: true }),
  });
}

/** What a client can filter a Tasks report by, and which roles somebody holds on the project. */
export interface ReportOptions {
  statuses: { id: string; name: string }[];
  assignees: { id: string; name: string }[];
  recipients: Audience[];
  ai: boolean;
}

export const useReportOptions = (projectId: string, enabled: boolean) =>
  useQuery({
    queryKey: ['report-options', projectId],
    enabled,
    queryFn: () => api<ReportOptions>(`/client/projects/${projectId}/report-options`),
  });

/** What the project team's Reports tab offers. */
export const useTeamReportOptions = (projectId: string, enabled = true) =>
  useQuery({
    queryKey: ['staff-reports', projectId, 'options'],
    enabled,
    queryFn: () => api<{ ai: boolean; ai_report: boolean; can_generate: boolean }>(`/projects/${projectId}/reports/options`),
  });

/** Whether AI writes the reports of type other. Without it they hold the author's own notes. */
export function useAiReports(projectId: string, side: ReportSide) {
  const client = useReportOptions(projectId, side === 'client');
  const team = useTeamReportOptions(projectId, side === 'team');
  return (side === 'client' ? client : team).data?.ai ?? false;
}

/** The PDF needs the auth header, so it is fetched and saved from a blob. */
export async function downloadStaffReportPdf(projectId: string, report: ReportBrief, side: ReportSide) {
  const headers = new Headers();
  applyAuth(headers);
  const res = await fetch(`${env.apiBaseUrl}${base(projectId, side)}/${report.id}/pdf`, { headers });
  if (!res.ok) throw new ApiError(res.status, res.statusText);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement('a');
  a.href = url;
  a.download = `${report.kind}-report-${report.generated_at.slice(0, 10)}.pdf`;
  a.click();
  URL.revokeObjectURL(url);
}
