import { useEffect, useId, useRef, useState } from 'react';
import './rag.css';

type Props = { token: string; onExpired: () => void; lang?: 'bn' | 'en' };
type Source = { id: string; title: string; section: string; content: string; source_file: string; line_start?: number; line_end?: number };
type Answer = { status: string; paragraphs: { text: string; citations: { source_id: string; quote: string }[] }[]; sources: Source[]; clarification_questions: string[]; error?: string };
const errors: Record<string, [string, string]> = {
  rag_not_configured: ['উত্তর সেবা প্রস্তুত নয়। প্রশাসককে জানান।', 'The answer service is not configured.'],
  rag_credentials: ['উত্তর সেবার সংযোগে সমস্যা হয়েছে। প্রশাসককে জানান।', 'The answer service could not authenticate.'],
  rag_busy: ['আপনার আগের অনুরোধটি চলছে। শেষ হলে আবার চেষ্টা করুন।', 'Your previous request is still running.'],
  rag_rate_limited: ['সেবার ব্যবহারের সীমা পূর্ণ হয়েছে। কিছুক্ষণ পর চেষ্টা করুন।', 'Provider rate limit reached. Please retry later.'],
  rag_timeout: ['উত্তর আসতে বেশি সময় লাগছে। আবার চেষ্টা করুন।', 'The request timed out. Please retry.'],
  rag_case_changed: ['কেসের তথ্য বদলেছে। হালনাগাদ করে আবার সমাধান খুঁজুন।', 'Case data changed. Refresh and request guidance again.'],
  rag_no_mismatch: ['বর্তমান কেসে সমাধানযোগ্য অমিল নেই অথবা নথি পড়া চলছে।', 'No current mismatch, or extraction is still running.'],
  rag_invalid_citation: ['উত্তরের তথ্যসূত্র যাচাই করা যায়নি। আবার চেষ্টা করুন।', 'Answer citations could not be verified. Please retry.'],
  rag_reading_failed: ['দলিলটি পড়া যায়নি। পরিষ্কার ছবি দিয়ে আবার চেষ্টা করুন।', 'Could not read the deed. Please retry with a clear image.'],
  daily_case_limit: ['Limit Ended', 'Limit Ended'],
  daily_document_limit: ['Limit Ended', 'Limit Ended'],
};

function useRag({ token, onExpired, lang = 'bn' }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  async function send<T,>(path: string, body: unknown, file?: File): Promise<T | undefined> {
    controller.current?.abort();
    const active = new AbortController(); controller.current = active;
    setBusy(true); setError('');
    try {
      const response = await fetch(`/api/v1/rag/${path}`, { method: 'POST', signal: active.signal,
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': file ? 'application/octet-stream' : 'application/json' },
        body: file ?? JSON.stringify(body) });
      if (response.status === 401) { onExpired(); return; }
      const result = await response.json().catch(() => ({}));
      if (!response.ok) {
        const known = errors[result.detail];
        throw new Error(known?.[lang === 'bn' ? 0 : 1] ?? (response.status === 413 || response.status === 422
          ? (lang === 'bn' ? 'বৈধ ছবি বা PDF দিন: সর্বোচ্চ ১০ MB ও ১০ পৃষ্ঠা।' : 'Provide a valid image or PDF, up to 10 MB and 10 pages.')
          : (lang === 'bn' ? 'সেবাটি এখন উত্তর দিতে পারছে না। আবার চেষ্টা করুন।' : 'The service could not answer. Please retry.')));
      }
      if (!active.signal.aborted) return result as T;
    } catch (e) {
      if (!active.signal.aborted) setError(e instanceof Error ? e.message : 'Request failed');
    } finally { if (!active.signal.aborted) setBusy(false); }
  }
  return { busy, error, send };
}

function formatPointNumber(index: number, lang: 'bn' | 'en'): string {
  const value = String(index + 1);
  if (lang !== 'bn') return value;
  return value.replace(/\d/g, digit => '০১২৩৪৫৬৭৮৯'[Number(digit)]);
}

function splitParagraphPoints(text: string): string[] {
  const lines = text
    .split(/\r?\n+/)
    .map(line => line.trim())
    .filter(Boolean);
  if (lines.length <= 1) {
    return [text.trim().replace(/^(?:[-*•]\s+|[০-৯0-9]+[.)।]\s+)/, '')];
  }
  const hasMarkers = lines.some(line => /^(?:[-*•]\s+|[০-৯0-9]+[.)।]\s+)/.test(line));
  if (!hasMarkers) return lines;
  return lines.map(line => line.replace(/^(?:[-*•]\s+|[০-৯0-9]+[.)।]\s+)/, '').trim()).filter(Boolean);
}

function renderFormattedText(text: string) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) =>
    part.startsWith('**') && part.endsWith('**') && part.length > 4
      ? <strong key={idx}>{part.slice(2, -2)}</strong>
      : <span key={idx}>{part}</span>,
  );
}

export function RagAnswer({ answer, lang = 'bn' }: { answer: Answer; lang?: 'bn' | 'en' }) {
  const base = useId();
  const t = (bn: string, en: string) => lang === 'bn' ? bn : en;
  return <div className="rag-answer">
    {answer.status !== 'answered' && <div className="rag-status-banner" role="status">
      <span className="rag-status-dot" aria-hidden="true" />
      <span>{answer.status === 'unavailable'
        ? t('তথ্য পড়া হয়েছে, তবে ব্যাখ্যা সেবা এখন পাওয়া যাচ্ছে না।', 'Fields were read, but the explanation service is unavailable.')
        : t('প্রদত্ত সূত্রে পর্যাপ্ত তথ্য পাওয়া যায়নি। প্রশ্নটি আরও নির্দিষ্ট করুন।', 'The supplied references do not provide enough evidence. Please make the question more specific.')}</span>
    </div>}
    {!!answer.paragraphs.length && <div className="rag-solution-box">
      <div className="rag-solution-header">
        <span className="rag-solution-badge">{t('সমাধান ও করণীয় (পয়েন্ট আকারে)', 'Key Points & Guidance')}</span>
        <span className="rag-solution-count">{formatPointNumber(answer.paragraphs.length - 1, lang)} {t('টি ধাপ', answer.paragraphs.length === 1 ? 'point' : 'points')}</span>
      </div>
      <ol className="rag-points">
        {answer.paragraphs.map((p, index) => {
          const points = splitParagraphPoints(p.text);
          return <li key={index} className="rag-point-item">
            <span className="rag-point-index" aria-hidden="true">{formatPointNumber(index, lang)}</span>
            <div className="rag-point-body">
              {points.length === 1
                ? <p className="rag-prose">{renderFormattedText(points[0])}</p>
                : <ul className="rag-subpoints">{points.map((pt, ptIdx) => <li key={ptIdx}>{renderFormattedText(pt)}</li>)}</ul>}
              {!!p.citations.length && <div className="rag-citations">{p.citations.map((c, n) => {
                const number = answer.sources.findIndex(s => s.id === c.source_id) + 1;
                return <a key={n} href={`#${base}-${c.source_id}`} title={c.quote}>
                  {t('সূত্র', 'Source')} [{formatPointNumber(Math.max(number - 1, 0), lang)}]
                </a>;
              })}</div>}
            </div>
          </li>;
        })}
      </ol>
    </div>}
    {!!answer.clarification_questions.length && <div className="rag-clarifications">
      <h4>{t('আরও যে তথ্য দরকার', 'Information still needed')}</h4>
      <ul>{answer.clarification_questions.map((q, i) => <li key={i}>{q}</li>)}</ul>
    </div>}
    {!!answer.sources.length && <div className="rag-sources"><h4>{t('তথ্যসূত্র', 'Sources')}</h4>
      <p className="rag-muted">{t('এগুলো সরবরাহ করা নির্দেশিকা; সরকারি মূল উৎস হিসেবে যাচাই করা হয়নি।', 'These supplied guides have not been verified as official primary sources.')}</p>
      {answer.sources.map((s, i) => <details id={`${base}-${s.id}`} key={s.id}>
        <summary><span className="rag-source-num">[{formatPointNumber(i, lang)}]</span> {s.section}</summary>
        <p className="rag-source-title">{s.title}</p>
        <small>{s.source_file} · {t('লাইন', 'Lines')} {s.line_start}–{s.line_end}</small>
        <pre>{s.content}</pre>
      </details>)}
    </div>}
  </div>;
}

export function AskPage(props: Props) {
  const { busy, error, send } = useRag(props);
  const [question, setQuestion] = useState('');
  const [turns, setTurns] = useState<{ question: string; answer: Answer }[]>([]);
  const t = (bn: string, en: string) => props.lang === 'en' ? en : bn;
  return <section className="workspace-card rag-panel"><h2>{t('জিজ্ঞাসা', 'Ask')}</h2>
    <p className="rag-muted">{t('জমির দলিল, নামজারি ও খতিয়ান সম্পর্কে প্রশ্ন করুন। উত্তরের সঙ্গে প্রাসঙ্গিক তথ্যসূত্র দেখুন।', 'Ask about deeds, mutation and khatian records, with references supporting the answer.')}</p>
    <div aria-live="polite">{turns.map((turn, i) => <article className="rag-turn" key={i}>
      <h3>{turn.question}</h3><RagAnswer answer={turn.answer} lang={props.lang} />
    </article>)}</div>
    <form onSubmit={async event => {
      event.preventDefault(); if (busy || question.trim().length < 2) return;
      const current = question.trim();
      const history = turns.slice(-3).flatMap(turn => [
        { role: 'user', content: turn.question },
        { role: 'assistant', content: turn.answer.paragraphs.map(p => p.text).join('\n').slice(0, 4000) || 'পর্যাপ্ত তথ্য নেই।' }]);
      const result = await send<Answer>('ask', { question: current, history });
      if (result) { setTurns(list => [...list, { question: current, answer: result }]); setQuestion(''); }
    }}>
      <label htmlFor="rag-question">{t('আপনার প্রশ্ন', 'Your question')}</label>
      <textarea id="rag-question" className="form-input" value={question} onChange={e => setQuestion(e.target.value)} required minLength={2} maxLength={2000} rows={4} disabled={busy} />
      <div className="rag-actions"><button className="btn btn-primary" disabled={busy || question.trim().length < 2}>{t('প্রশ্ন করুন', 'Ask question')}</button>
        {!!turns.length && <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => setTurns([])}>{t('নতুন আলোচনা', 'New conversation')}</button>}</div>
    </form>
    {busy && <p role="status">{t('তথ্যসূত্র দেখে উত্তর তৈরি হচ্ছে…', 'Preparing an answer from references…')}</p>}
    {error && <p role="alert" className="banner-notice danger">{error}</p>}
  </section>;
}

export function CaseSolution(props: Props & { caseId: string; fingerprint: string }) {
  const { busy, error, send } = useRag(props);
  const [answer, setAnswer] = useState<Answer | null>(null);
  const t = (bn: string, en: string) => props.lang === 'en' ? en : bn;
  return <section className="workspace-card rag-panel"><h3>{t('অমিলের পরবর্তী করণীয়', 'Guidance for mismatches')}</h3>
    <button className="btn btn-primary" disabled={busy} onClick={async () => {
      setAnswer(null);
      const result = await send<Answer>(`cases/${props.caseId}/solution`, { fingerprint: props.fingerprint });
      if (result) setAnswer(result);
    }}>{t('সমাধান খুঁজুন', 'Find guidance')}</button>
    {busy && <p role="status">{t('অমিলের সারাংশ ও তথ্যসূত্র দেখে উত্তর তৈরি হচ্ছে…', 'Reviewing the mismatch summary and references…')}</p>}
    {error && <p role="alert" className="banner-notice danger">{error}</p>}
    {answer && <RagAnswer answer={answer} lang={props.lang} />}
  </section>;
}

const labels: Record<string, string> = { owner_name: 'মালিক / ক্রেতার নাম', father_or_husband_name: 'পিতা বা স্বামীর নাম', mouza: 'মৌজা', jl_number: 'জে.এল. নাম্বার', dag_number: 'দাগ নাম্বার', land_area: 'জমির পরিমাণ', land_type: 'জমির ধরণ' };
type DeedResult = { fields: Record<string, { value: string | null; needs_review: boolean }>; classification: { document_type: string | null; needs_review: boolean }; answer: Answer };
export function DeedPage(props: Props) {
  const { busy, error, send } = useRag(props);
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<DeedResult | null>(null);
  const [preview, setPreview] = useState('');
  const t = (bn: string, en: string) => props.lang === 'en' ? en : bn;
  useEffect(() => { if (!file) { setPreview(''); return; } const url = URL.createObjectURL(file); setPreview(url); return () => URL.revokeObjectURL(url); }, [file]);
  return <section className="workspace-card rag-panel"><h2>{t('দলিল পড়ুন', 'Read a deed')}</h2>
    <p>{t('দলিলের পরিষ্কার ছবি বা PDF দিন। পাওয়া তথ্য ও তার ব্যাখ্যা দেখুন।', 'Upload a clear deed image or PDF to read its information and explanation.')}</p>
    <p className="rag-muted">{t('এই আলাদা পাঠের ফাইল সংরক্ষণ করা হয় না; পাতা ছাড়লে ফল মুছে যাবে।', 'This standalone upload is not stored; leaving the page clears its result.')}</p>
    <form onSubmit={async e => { e.preventDefault(); if (!file || busy) return; setResult(null); const data = await send<DeedResult>('deed', null, file); if (data) setResult(data); }}>
      <label htmlFor="rag-deed">{t('দলিলের ফাইল (সর্বোচ্চ ১০ MB)', 'Deed file (up to 10 MB)')}</label>
      <div className={`deed-file-picker${busy ? ' is-disabled' : ''}`}>
        <input id="rag-deed" type="file" aria-describedby="deed-file-description" accept=".pdf,.jpg,.jpeg,.png,.tiff,.tif,.webp,.bmp" disabled={busy} required onChange={e => { setFile(e.target.files?.[0] ?? null); setResult(null); }} />
        <span className="deed-file-icon" aria-hidden="true">↑</span>
        <div className="deed-file-copy"><strong>{file ? file.name : t('দলিলের ফাইল বেছে নিন', 'Choose a deed file')}</strong>
          <span id="deed-file-description">{file ? `${(file.size / (1024 * 1024)).toFixed(2)} MB` : t('PDF বা ছবি · সর্বোচ্চ ১০ MB', 'PDF or image · up to 10 MB')}</span>
        </div>
        <span className="deed-file-action" aria-hidden="true">{file ? t('পরিবর্তন', 'Change') : t('ফাইল বাছুন', 'Browse files')}</span>
      </div>
      {file && file.size > 10 * 1024 * 1024 && <p role="alert">{t('ফাইলটি ১০ MB এর বেশি।', 'The file exceeds 10 MB.')}</p>}
      <div className="rag-actions"><button className="btn btn-primary" disabled={busy || !file || file.size > 10 * 1024 * 1024}>{t('দলিল পড়ুন', 'Read deed')}</button></div>
    </form>
    {preview && file && ['image/jpeg', 'image/png', 'image/webp', 'image/bmp'].includes(file.type) && <img className="rag-preview" src={preview} alt={t('আপলোড করা দলিল', 'Uploaded deed')} />}
    {busy && <p role="status">{t('দলিল পড়ে তথ্য ও ব্যাখ্যা তৈরি হচ্ছে…', 'Reading the deed and preparing its explanation…')}</p>}
    {error && <p role="alert" className="banner-notice danger">{error}</p>}
    {result && <div>
      {result.classification.needs_review && <p role="status">{t('নথিটি দলিল কি না নিশ্চিত হওয়া যায়নি। নিচের তথ্য যাচাই করুন।', 'The document type is uncertain. Verify the information below.')}</p>}
      <h3>{t('দলিল থেকে পাওয়া তথ্য', 'Information read from the deed')}</h3>
      <table className="rag-fields"><tbody>{Object.entries(result.fields).map(([name, field]) => <tr key={name}><th>{props.lang === 'en' ? name.replaceAll('_', ' ') : labels[name] ?? name}</th>
        <td>{field.value ?? 'Unfetched'} {field.value && field.needs_review && <small>{t('(অনিশ্চিত)', '(uncertain)')}</small>}</td></tr>)}</tbody></table>
      <h3>{t('ব্যাখ্যা ও যাচাইয়ের নির্দেশনা', 'Explanation and verification guidance')}</h3>
      <RagAnswer answer={result.answer} lang={props.lang} />
    </div>}
  </section>;
}
