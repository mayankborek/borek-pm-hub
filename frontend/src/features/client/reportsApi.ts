import { useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError, applyAuth, retryUnlessClientError } from '@/shared/api/client';
import { env } from '@/shared/config/env';
import { useAuth } from '@/features/auth/AuthContext';
import type { ReportAi, ReportKind, ReportSection, ReportSettings, WrittenSection } from '@/features/reports/reportsStaffApi';
import type { ClientHealth } from './types';

/** GET /client/projects/{id}/reports/{rid}: the published report with its written sections. */
export interface ClientReportDetail {
  id: string;
  title: string;
  report_date: string;
  health: ClientHealth;
  progress: number | null;
  summary: string;
  published_at: string;
  achievements: string | null;
  next_steps: string | null;
  risks: string | null;
  published_by: { name: string; role: string } | null;
}

/** Only clients can read /client/*; the Account Manager and Manager screens keep their sample reports. */
export function useClientReport(projectId: string, reportId: string | undefined) {
  const isClient = useAuth().user?.role === 'client';
  return useQuery({
    queryKey: ['client-report', projectId, reportId],
    enabled: isClient && !!reportId,
    retry: retryUnlessClientError,
    queryFn: () => api<ClientReportDetail>(`/client/projects/${projectId}/reports/${reportId}`),
  });
}

/** The PDF needs the auth header, so it is fetched and saved from a blob rather than linked. */
export async function downloadReportPdf(projectId: string, reportId: string, reportDate: string) {
  const headers = new Headers();
  applyAuth(headers);
  const res = await fetch(`${env.apiBaseUrl}/client/projects/${projectId}/reports/${reportId}/pdf`, { headers });
  if (!res.ok) throw new ApiError(res.status, res.statusText);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement('a');
  a.href = url;
  a.download = `status-report-${reportDate}.pdf`;
  a.click();
  URL.revokeObjectURL(url);
}

/** Generated reports a PM shared with the client portal (GET /client/projects/{id}/shared-reports). */
export interface SharedReportBrief {
  id: string;
  kind: ReportKind;
  title: string;
  period_kind: 'custom' | 'weekly' | 'overall';
  period_start: string | null;
  period_end: string | null;
  prepared_by: string;
  /** Null = a draft of the client's own that nobody else sees. */
  shared_at: string | null;
  /** Staff only: the client made it and sent it to the team. */
  from_client?: boolean;
}

export interface SharedReportDetail extends SharedReportBrief {
  project_name: string;
  client_name: string | null;
  summary: string | null;
  content: {
    kpis: { key: string; label: string; value: string }[];
    distribution: { label: string; category: string | null; count: number }[];
    facts: { key: string; label: string; value: string }[];
    sections?: ReportSection[];
    written?: WrittenSection[];
    tables: { key: string; heading: string; columns: string[]; rows: string[][]; total_rows: number }[];
  };
  generated_at: string;
  /** Staff only. */
  version?: number;
  /** Clients only: their own report, written by the AI. */
  written_by_ai?: boolean;
  /** Staff only: how the AI wrote it. */
  ai?: ReportAi | null;
}

/** Staff list/detail (GET /projects/{id}/reports) carry prepared_by as a person; the portal views want a name. */
type StaffBrief = Omit<SharedReportBrief, 'prepared_by'> & { prepared_by: { name: string } };
const fromStaff = <T extends StaffBrief>(r: T) => ({ ...r, prepared_by: r.prepared_by.name });

/**
 * Reports a PM shared with the viewer's audience. Clients read /client/*, which is 403 for staff;
 * the Account Manager and Manager read the staff endpoints filtered to their own audience.
 */
function useReportAudience() {
  const role = useAuth().user?.role;
  return role === 'client' ? 'client' : role === 'account_manager' || role === 'manager' ? role : null;
}

export function useClientSharedReports(projectId: string) {
  const audience = useReportAudience();
  return useQuery({
    queryKey: ['shared-reports', audience, projectId],
    enabled: !!audience && !!projectId,
    queryFn: async () => {
      if (audience === 'client') return api<{ items: SharedReportBrief[]; total: number; ai_available?: boolean }>(`/client/projects/${projectId}/shared-reports`);
      const page = await api<{ items: StaffBrief[]; total: number }>(`/projects/${projectId}/reports?shared_with=${audience}&page_size=100`);
      return { items: page.items.map(fromStaff), total: page.total, ai_available: undefined };
    },
  });
}

/** The generated reports shared with a client, for several projects at once. `isPending` until every project has answered. */
export const useSharedReportsOf = (projectIds: string[]) =>
  useQueries({
    queries: projectIds.map((id) => ({
      queryKey: ['shared-reports', 'client', id],
      queryFn: () => api<{ items: SharedReportBrief[]; total: number }>(`/client/projects/${id}/shared-reports`),
    })),
    combine: (results) => ({
      isPending: results.some((r) => r.isPending),
      isError: results.some((r) => r.isError),
      refetch: () => results.forEach((r) => void r.refetch()),
      byProject: results.map((r) => r.data?.items ?? []),
      total: results.reduce((n, r) => n + (r.data?.total ?? 0), 0),
    }),
  });

export function useClientSharedReport(projectId: string, reportId: string | undefined) {
  const audience = useReportAudience();
  return useQuery({
    queryKey: ['shared-report', audience, projectId, reportId],
    enabled: !!audience && !!reportId,
    retry: retryUnlessClientError,
    queryFn: async () => {
      if (audience === 'client') return api<SharedReportDetail>(`/client/projects/${projectId}/shared-reports/${reportId}`);
      const r = await api<Omit<SharedReportDetail, 'prepared_by'> & { prepared_by: { name: string } }>(`/projects/${projectId}/reports/${reportId}`);
      return fromStaff(r) as SharedReportDetail;
    },
  });
}

/** The client's own report. A paid AI call: never repeated automatically. */
export function useGenerateClientReport(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    retry: false,
    mutationFn: (d: ReportSettings) => api<SharedReportDetail>(`/client/projects/${projectId}/shared-reports`, { method: 'POST', body: JSON.stringify(d) }),
    onSettled: () => qc.invalidateQueries({ queryKey: ['shared-reports', 'client', projectId] }),
  });
}

/** The PDF needs the auth header, so it is fetched and saved from a blob. */
export async function downloadSharedReportPdf(projectId: string, reportId: string, name: string, staff = false) {
  const headers = new Headers();
  applyAuth(headers);
  const path = staff ? `/projects/${projectId}/reports/${reportId}/pdf` : `/client/projects/${projectId}/shared-reports/${reportId}/pdf`;
  const res = await fetch(`${env.apiBaseUrl}${path}`, { headers });
  if (!res.ok) throw new ApiError(res.status, res.statusText);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement('a');
  a.href = url;
  a.download = `${name}.pdf`;
  a.click();
  URL.revokeObjectURL(url);
}

export const KIND_LABEL: Record<SharedReportBrief['kind'], string> = {
  tasks: 'Tasks report',
  milestones: 'Milestones report',
  change_requests: 'Change requests report',
  project_status: 'Project status report',
  other: 'Report',
  steering: 'Steering summary',
  ai: 'AI report',
};
