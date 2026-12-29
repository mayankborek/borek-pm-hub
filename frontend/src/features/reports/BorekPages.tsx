import cover from '@/assets/borek-report-cover.jpg';
import logoDark from '@/assets/borek-wordmark-dark.svg';
import logoWhite from '@/assets/borek-wordmark-white.svg';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { useReportPages, type BorekDocument, type PageImage, type ReportPages } from './reportsStaffApi';
import './borekReport.css';

/**
 * The report as Borek A4 pages. The server places every line; the PDF is painted from the same positions, so what is
 * drawn here is the PDF. Screen readers get the same text as headings, lists and tables (`ReportText`).
 */
export function BorekPages({ projectId, reportId, version }: { projectId: string; reportId: string; version: number }) {
  const { t } = usePrefs();
  const query = useReportPages(projectId, reportId, version);
  if (query.isError) return <ErrorState title="We couldn’t load this report" onRetry={() => void query.refetch()} />;
  if (!query.data) return <LoadingState title="Loading report" />;
  const data = query.data;
  return (
    <div className="bp" role="region" aria-label={t('Report preview')} tabIndex={0}>
      <ReportText doc={data.document} />
      {data.pages.map((page, i) => <Page key={i} page={page} width={data.width} height={data.height} />)}
    </div>
  );
}

const IMAGES: Record<PageImage['name'], string> = { cover, logo_white: logoWhite, logo_dark: logoDark };
const images = (placed: PageImage[]) =>
  placed.map((x, i) => <image key={i} href={IMAGES[x.name]} x={x.x} y={x.y} width={x.w} height={x.h} preserveAspectRatio={x.name === 'cover' ? 'none' : undefined} />);

function Page({ page, width, height }: { page: ReportPages['pages'][number]; width: number; height: number }) {
  return (
    <svg className="bp-page" viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
      <rect width={width} height={height} fill="#fff" />
      {images(page.images)}
      {page.rects.map((r, i) => <rect key={i} x={r.x} y={r.y} width={r.w} height={r.h} fill={r.fill} fillOpacity={r.opacity} />)}
      {images(page.over)}
      {page.texts.map((x, i) => (
        <text key={i} x={x.x} y={x.y} fontSize={x.size} fontWeight={x.weight} fill={x.fill} fillOpacity={x.opacity} letterSpacing={x.spacing || undefined} textLength={x.width}>{x.text}</text>
      ))}
    </svg>
  );
}

function ReportText({ doc }: { doc: BorekDocument }) {
  const end = doc.conclusion;
  return (
    <article className="bp-text" lang={doc.language}>
      <p>{doc.report_type}</p>
      <h3>{doc.title}</h3>
      <p>{doc.subtitle}</p>
      <dl>{doc.cover_columns.map((c) => <div key={c.heading}><dt>{c.heading}</dt><dd>{c.text}</dd></div>)}</dl>
      {doc.in_short.map((s, i) => <p key={i}>{s}</p>)}
      <p>{doc.basis}</p>
      {doc.chapters.map((c, i) => (
        <section key={i}>
          <h4>{c.title}</h4>
          {c.intro && <p>{c.intro}</p>}
          {c.cards.map((card, n) => <div key={n}><h5>{card.heading}</h5><p>{card.text}</p></div>)}
          {c.figures.length > 0 && <dl>{c.figures.map((f, n) => <div key={n}><dt>{f.label}</dt><dd>{f.value}</dd></div>)}</dl>}
          {c.tables.map((x, n) => (
            <div key={n}>
              {x.caption && <h5>{x.caption}</h5>}
              {x.text && <p>{x.text}</p>}
              {x.rows.length > 0 && (
                <table>
                  {x.columns.some(Boolean) && <thead><tr>{x.columns.map((h, k) => <th key={k} scope="col">{h}</th>)}</tr></thead>}
                  <tbody>{x.rows.map((row, k) => <tr key={k}>{row.map((cell, m) => (m === 0 ? <th key={m} scope="row">{cell}</th> : <td key={m}>{cell}</td>))}</tr>)}</tbody>
                </table>
              )}
            </div>
          ))}
          {c.takeaway && <p>{c.takeaway}</p>}
        </section>
      ))}
      {doc.note && <p>{doc.note}</p>}
      <section>
        <h4>{end.headline}</h4>
        {[end.summary, end.ask, end.closing_line].filter(Boolean).map((s, i) => <p key={i}>{s}</p>)}
      </section>
    </article>
  );
}
