import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError, applyAuth, retryUnlessClientError } from '@/shared/api/client';
import { env } from '@/shared/config/env';

/** Staff side of generated reports (/projects/{id}/reports): a snapshot of project data for a type and a period. */
export type ReportKind = 'tasks' | 'milestones' | 'change_requests' | 'project_status' | 'other';
export type PeriodKind = 'custom' | 'weekly' | 'overall';
export type Audience = 'account_manager' | 'client' | 'manager';

export interface ReportBrief {
  id: string;
  project_id: string;
  kind: ReportKind;
  title: string;
  period_kind: PeriodKind;
  period_start: string | null;
  period_end: string | null;
  prepared_by: { id: string; name: string };
  generated_at: string;
  shared_with: Audience[];
  shared_at: string | null;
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

export interface ReportContent {
  kpis: { key: string; label: string; value: string }[];
  distribution: { label: string; category: string | null; count: number }[];
  facts: { key: string; label: string; value: string }[];
  sections: ReportSection[];
  tables: { key: string; heading: string; columns: string[]; rows: string[][]; total_rows: number }[];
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
  /** Only type other, instead of `summary`: the AI writes the summary from the project's data. */
  prompt?: string;
  language?: 'en' | 'de';
  for_client?: boolean;
}

const base = (projectId: string) => `/projects/${projectId}/reports`;
const key = (projectId: string | undefined, ...rest: string[]) => ['staff-reports', projectId, ...rest];

export const useStaffReports = (projectId: string) =>
  useQuery({
    queryKey: key(projectId),
    queryFn: () => api<{ items: ReportBrief[]; total: number; ai_available: boolean }>(`${base(projectId)}?page_size=100`),
  });

/** Sprints of the project, for the Task report filter. */
export const useReportSprints = (projectId: string, enabled: boolean) =>
  useQuery({
    queryKey: ['staff-reports', projectId, 'sprints'],
    enabled,
    queryFn: () => api<{ items: { id: string; number: number; name: string }[] }>(`/projects/${projectId}/sprints?page_size=100`),
  });

export const useStaffReport = (projectId: string, reportId: string | undefined) =>
  useQuery({
    queryKey: key(projectId, reportId ?? ''),
    enabled: !!reportId,
    retry: retryUnlessClientError,
    queryFn: () => api<StaffReport>(`${base(projectId)}/${reportId}`),
  });

export function useCreateReport(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    retry: false, // may be a paid AI call
    mutationFn: (d: ReportSettings) => api<StaffReport>(base(projectId), { method: 'POST', body: JSON.stringify(d) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key(projectId) }),
  });
}

export function useUpdateReport(projectId: string, report: ReportBrief) {
  const qc = useQueryClient();
  return useMutation({
    retry: false, // may be a paid AI call
    mutationFn: (d: ReportSettings) =>
      api<StaffReport>(`${base(projectId)}/${report.id}`, { method: 'PUT', body: JSON.stringify({ version: report.version, ...d }) }),
    onSettled: () => qc.invalidateQueries({ queryKey: key(projectId) }),
  });
}

/** Send report: the full list of audiences that can view it ([] stops sharing). */
export function useShareReport(projectId: string, report: ReportBrief) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (audiences: Audience[]) =>
      api<StaffReport>(`${base(projectId)}/${report.id}/share`, { method: 'POST', body: JSON.stringify({ version: report.version, audiences }) }),
    onSettled: () => qc.invalidateQueries({ queryKey: key(projectId) }),
  });
}

/** The PDF needs the auth header, so it is fetched and saved from a blob. */
export async function downloadStaffReportPdf(projectId: string, report: ReportBrief) {
  const headers = new Headers();
  applyAuth(headers);
  const res = await fetch(`${env.apiBaseUrl}${base(projectId)}/${report.id}/pdf`, { headers });
  if (!res.ok) throw new ApiError(res.status, res.statusText);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement('a');
  a.href = url;
  a.download = `${report.kind}-report-${report.generated_at.slice(0, 10)}.pdf`;
  a.click();
  URL.revokeObjectURL(url);
}
