import { useEffect, useState } from 'react';
import { CaseComparison, type Comparison } from './CaseComparison';
import { FieldReview, type Extraction } from './FieldReview';

type Field = { value: string | null; raw_text?: string; source_engine?: string; confidence?: number | null;
  page?: number; bbox?: number[]; needs_review?: boolean; alternatives?: { value: string; source_engine: string }[] };
type Doc = { id: string; document_type: string; engine: string; pages: { page: number; text: string; attempts?: { engine: string; status: string; cache_hit?: boolean }[] }[];
  classification?: { document_type: string | null; needs_review: boolean }; extraction: { version: string; fields: Record<string, Field> };
  field_review: { values: Record<string, string> } | null; field_reviewed_at: string | null };
type Result = { status: string; documents: Doc[]; comparison: Comparison; queue?: {state: string; position?: number};
  reader?: { engine?: string; configured: boolean; cloud_fallback: boolean; engines?: Record<string, string> }; progress?: { error?: string; engine?: string; completed_pages?: number; total_pages?: number } };
const labels: Record<string, [string, string]> = {
  owner_name: ['মালিকের নাম', 'Owner name'], father_or_husband_name: ['পিতা বা স্বামীর নাম', 'Father / husband'],
  mouza: ['মৌজা', 'Mouza'], jl_number: ['জে.এল. নাম্বার', 'JL number'], dag_number: ['দাগ নাম্বার', 'Dag numbers'],
  land_area: ['জমির পরিমাণ', 'Land area'], land_type: ['জমির ধরণ', 'Land class'],
};
const kinds: Record<string, string> = { deed: 'দলিল', khatian: 'খতিয়ান', mutation: 'নামজারি' };

export function OcrReview({ caseId, token, onExpired, lang = 'bn' }: { caseId: string; token: string; onExpired: () => void; lang?: 'bn' | 'en' }) {
  const [result, setResult] = useState<Result | null>(null); const [version, setVersion] = useState(0);
  const [busy, setBusy] = useState(false); const [error, setError] = useState('');
  const t = (bn: string, en: string) => lang === 'bn' ? bn : en;
  useEffect(() => {
    const controller = new AbortController(); let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const r = await fetch(`/api/v1/cases/${caseId}/ocr`, { headers: { Authorization: `Bearer ${token}` }, signal: controller.signal });
        if (r.status === 401) { onExpired(); return; }
        if (!r.ok) throw Error('Could not load OCR status');
        const data = await r.json(); if (controller.signal.aborted) return;
        setResult(data);
        timer = setTimeout(() => void load(), ['queued', 'processing'].includes(data.status) ? 3000 : 10000);
      } catch (e) { if (!controller.signal.aborted) {
        setError(e instanceof Error ? e.message : 'Connection failed');
        timer = setTimeout(() => void load(), 10000);
      } }
    }
    void load(); return () => { controller.abort(); clearTimeout(timer); };
  }, [caseId, token, onExpired, version]);
  async function submit(path: string, body?: unknown) {
    setBusy(true); setError('');
    try {
      const r = await fetch(`/api/v1/cases/${caseId}/ocr${path}`, { method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
      if (r.status === 401) { onExpired(); return; }
      if (!r.ok) throw Error(r.status === 409 ? t('তথ্য বদলেছে; হালনাগাদ করে আবার সংরক্ষণ করুন।', 'Data changed. Refresh before saving.') : t('পাঠ সেবা প্রস্তুত নয় বা অনুরোধ ব্যর্থ হয়েছে।', 'OCR is not configured or the request failed.'));
      setVersion(v => v + 1);
    } catch (e) { setError(e instanceof Error ? e.message : 'Request failed'); }
    finally { setBusy(false); }
  }
  const processing = ['queued', 'processing'].includes(result?.status ?? '');
  const readerErrors: Record<string, string> = {
    gemini_overloaded: t('Google-এর মডেল এখন ব্যস্ত। কিছুক্ষণ পর আবার নথি পড়ুন।', 'Google’s model is overloaded. Retry extraction shortly.'),
    gemini_rate_limited: t('Gemini ব্যবহারের সীমা শেষ হয়েছে। কোটা বা বিলিং যাচাই করুন।', 'Gemini quota or rate limit reached. Check quota/billing before retrying.'),
    gemini_auth_failed: t('Gemini API key বা প্রকল্পের অনুমতি যাচাই করুন।', 'Check the Gemini API key and project permissions.'),
    gemini_timeout: t('Gemini নির্ধারিত সময়ে উত্তর দেয়নি। আবার চেষ্টা করুন।', 'Gemini did not respond within the timeout. Please retry.'),
    gemini_model_unavailable: t('কনফিগার করা Gemini মডেলটি পাওয়া যাচ্ছে না।', 'The configured Gemini model is not available.'),
    gemini_invalid_request: t('Gemini অনুরোধের বিন্যাস গ্রহণ করেনি। প্রশাসককে জানান।', 'Gemini rejected the request format. Contact the administrator.'),
  };
  return <section style={{ marginTop: 28 }}>
    {result?.queue?.state === 'queued' && <p role="status">{t('অপেক্ষমাণ নথি প্রক্রিয়ার ক্রম:', 'Queue position:')} {result.queue.position}. {t('আগের কাজ শেষ হলে এই কাজ শুরু হবে।', 'This job starts after earlier jobs finish.')}</p>}
    {result?.queue?.state === 'interrupted' && <p role="alert">{t('আগের OCR কাজটি বন্ধ হয়ে গেছে। আবার নথি পড়ুন বোতামে চাপুন।', 'The previous OCR job was interrupted. Select Run extraction to retry.')}</p>}
    <h2>{t('নথি পাঠ ও তথ্য যাচাই', 'Document extraction & review')}</h2>
    {result?.reader?.configured === false && <p role="alert" className="banner-notice warning">{t('নথি পাঠের API key কনফিগার করা হয়নি। প্রশাসককে key যোগ করতে বলুন। আপলোড করা নথি সংরক্ষিত আছে।', 'The document reader API key is not configured. Ask the administrator to add it. Uploaded documents remain saved.')}</p>}
    <button className="btn btn-secondary btn-sm" disabled={busy} onClick={() => setVersion(v => v + 1)}>{t('হালনাগাদ', 'Refresh')}</button>{' '}
    {result && ['documents_ready', 'needs_verification', 'failed'].includes(result.status) && <button className="btn btn-primary btn-sm" disabled={busy || processing || !result.reader?.configured} onClick={() => {
      if (result.status !== 'needs_verification' || window.confirm(t('নতুন করে পড়লে সংরক্ষিত সংশোধন মুছে যাবে। চালিয়ে যাবেন?', 'Reprocessing clears saved corrections. Continue?'))) void submit('');
    }}>{t('নথি পড়ুন', 'Run extraction')}</button>}
    {(error || result?.progress?.error) && <p className="banner-notice danger" role="alert">{error || readerErrors[result?.progress?.error ?? ''] || t('নথি পাঠ সম্পূর্ণ হয়নি। আবার চেষ্টা করুন।', 'Document extraction did not complete. Please retry.')} {result?.progress?.error}</p>}
    {result?.status === 'processing' && <p role="status" aria-live="polite">{t('ডকুমেন্ট থেকে ডেটা সংগ্রহ চলমান', 'Collecting data from documents')}</p>}
    {result?.documents.map((doc, index) => <article className="panel-card" key={doc.id} style={{ marginTop: 24, padding: 24 }}>
      <h3>{lang === 'bn' ? kinds[doc.document_type] : doc.document_type} · {t('ফাইল', 'File')} {index + 1}</h3>
      {doc.classification && <form style={{ margin: '16px 0' }} onSubmit={e => { e.preventDefault(); void submit(`/${doc.id}/classification`, { document_type: new FormData(e.currentTarget).get('kind') }); }}>
        <p>{t('পাঠ থেকে শনাক্ত:', 'Detected from OCR:')} {doc.classification.document_type ? (lang === 'bn' ? kinds[doc.classification.document_type] : doc.classification.document_type) : t('অনিশ্চিত', 'Uncertain')}</p>
        <p>{doc.classification.needs_review ? t('নথির ধরন অনিশ্চিত বা আপনার নির্বাচনের সঙ্গে ভিন্ন। নিশ্চিত করুন।', 'Detected type is uncertain or differs from your selection. Confirm it.') : t('প্রয়োজনে নথির ধরন পরিবর্তন করুন।', 'Override the document type if needed.')}</p>
        <label>{t('নথির ধরন', 'Document type')} <select name="kind" defaultValue={doc.document_type}>{Object.entries(kinds).map(([k, v]) => <option key={k} value={k}>{lang === 'bn' ? v : k}</option>)}</select></label>{' '}
        <button className="btn btn-secondary btn-sm" disabled={busy || processing}>{t('নিশ্চিত করুন', 'Confirm type')}</button>
      </form>}
      {'dag_number' in doc.extraction.fields ? <form key={`${doc.extraction.version}-${doc.field_reviewed_at}`} onSubmit={e => { e.preventDefault(); const values = Object.fromEntries(new FormData(e.currentTarget)); void submit(`/${doc.id}/fields`, { values, source_version: doc.extraction.version, previous_reviewed_at: doc.field_reviewed_at }); }}>
        <div style={{ overflowX: 'auto' }}><table style={{ width: '100%', borderCollapse: 'collapse' }}><thead><tr>{[t('তথ্য', 'Field'), t('মান', 'Value')].map(h => <th key={h} style={{ textAlign: 'left', padding: 10 }}>{h}</th>)}</tr></thead><tbody>
          {Object.entries(doc.extraction.fields).map(([key, field]) => <tr key={key} style={{ borderTop: '1px solid #ddd' }}>
            <th style={{ textAlign: 'left', padding: 10 }}><label htmlFor={`${doc.id}-${key}`}>{labels[key]?.[lang === 'bn' ? 0 : 1] ?? key}</label></th>
            <td style={{ padding: 10 }}><input id={`${doc.id}-${key}`} name={key} maxLength={500} placeholder="Unfetched" defaultValue={doc.field_review?.values[key] ?? field.value ?? ''} disabled={busy || processing} style={{ width: '100%', minWidth: 160 }} /></td>
          </tr>)}
        </tbody></table></div>
        <button className="btn btn-primary" style={{ marginTop: 16 }} disabled={busy || processing}>{t('সংশোধিত তথ্য সংরক্ষণ করুন', 'Save reviewed fields')}</button>
        {doc.field_reviewed_at && <p>{t('যাচাই সংরক্ষিত হয়েছে।', 'Review saved.')}</p>}
      </form> : <FieldReview extraction={doc.extraction as Extraction} values={doc.field_review?.values} savedAt={doc.field_reviewed_at} documentId={doc.id} busy={busy || processing} lang={lang} onSave={values => void submit(`/${doc.id}/fields`, { values, source_version: doc.extraction.version, previous_reviewed_at: doc.field_reviewed_at })} />}
    </article>)}
    {result?.comparison && <section style={{ marginTop: 28 }}><CaseComparison data={result.comparison} lang={lang} /></section>}
  </section>;
}
