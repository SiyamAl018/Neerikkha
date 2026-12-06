import { useCallback, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { AuthForm } from './AuthForm';
import { CaseDocuments } from './CaseDocuments';
import { AskPage, DeedPage } from './Rag';
import './workspace.css';

type Case = { id: string; reference: string; status: string };
function App() {
  const [lang, setLang] = useState<'bn' | 'en'>('bn');
  const [token, setToken] = useState(''); const [busy, setBusy] = useState(false);
  const [error, setError] = useState(''); const [cases, setCases] = useState<Case[]>([]);
  const [selected, setSelected] = useState(''); const [revision, setRevision] = useState(0);
  const [page, setPage] = useState<'cases' | 'ask' | 'deed'>('cases');
  const expired = useCallback(() => { setToken(''); setSelected(''); setCases([]); }, []);
  const t = (bn: string, en: string) => lang === 'bn' ? bn : en;
  async function deleteSelectedCase() {
    if (!selected || busy) return;
    const caseId = selected;
    const reference = cases.find(c => c.id === caseId)?.reference ?? '';
    if (!window.confirm(t(
      `“${reference}” কেসটি এবং এর সব নথি ও ফলাফল স্থায়ীভাবে মুছে ফেলবেন? এটি ফিরিয়ে আনা যাবে না।`,
      `Permanently delete “${reference}” and all its documents and results? This cannot be undone.`
    ))) return;
    setBusy(true); setError('');
    try {
      const r = await fetch(`/api/v1/cases/${caseId}`, {
        method: 'DELETE', headers: { Authorization: `Bearer ${token}` },
      });
      if (r.status === 401) { expired(); return; }
      if (!r.ok) throw Error(t('কেস মুছে ফেলা সম্পূর্ণ হয়নি। আবার চেষ্টা করুন।', 'Case deletion did not complete. Please try again.'));
      setCases(items => items.filter(c => c.id !== caseId));
      setSelected(current => current === caseId ? '' : current);
      setRevision(v => v + 1);
    } catch (e) { setError(e instanceof Error ? e.message : 'Request failed'); }
    finally { setBusy(false); }
  }
  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    fetch('/api/v1/cases', { headers: { Authorization: `Bearer ${token}` }, signal: controller.signal })
      .then(async r => { if (r.status === 401) { expired(); return; } if (!r.ok) throw Error('Could not load cases'); setCases(await r.json()); })
      .catch(e => { if (!controller.signal.aborted) setError(e.message); });
    return () => controller.abort();
  }, [token, expired, revision]);
  async function authenticate(register: boolean, values: Record<string, string>) {
    setBusy(true); setError('');
    try {
      if (register) {
        const r = await fetch('/api/v1/auth/register', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(values) });
        if (!r.ok) throw Error(t('নিবন্ধন সম্পন্ন হয়নি। ইমেইল ও পাসওয়ার্ড যাচাই করুন।', 'Registration failed. Check email and password.'));
      }
      const r = await fetch('/api/v1/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(values) });
      if (!r.ok) throw Error(t('লগইন করা যায়নি।', 'Sign-in failed.'));
      setToken((await r.json()).access_token);
    } catch (e) { setError(e instanceof Error ? e.message : 'Request failed'); }
    finally { setBusy(false); }
  }
  return <main className="workspace">
    <header style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 24 }}><h1>নিরীক্ষা · Neerikkha</h1><div>
      <button className="btn btn-secondary" onClick={() => setLang(v => v === 'bn' ? 'en' : 'bn')}>{lang === 'bn' ? 'English' : 'বাংলা'}</button>{' '}
      {token && <button className="btn btn-secondary" onClick={async () => { await fetch('/api/v1/auth/logout', { method: 'POST', headers: { Authorization: `Bearer ${token}` } }).catch(() => {}); expired(); }}>{t('লগআউট', 'Sign out')}</button>}
    </div></header>
    {error && <p className="banner-notice danger" role="alert">{error}</p>}
    {!token ? <AuthForm busy={busy} onSubmit={authenticate} lang={lang} /> : <>
      <nav className="rag-nav" aria-label={t('প্রধান মেনু', 'Main navigation')}>
        {(['cases', 'ask', 'deed'] as const).map(item => <button type="button" key={item} className={`btn ${page === item ? 'btn-primary' : 'btn-secondary'}`} aria-current={page === item ? 'page' : undefined} onClick={() => setPage(item)}>
          {item === 'cases' ? t('আমার কেস', 'My cases') : item === 'ask' ? t('জিজ্ঞাসা', 'Ask') : t('দলিল পড়ুন', 'Read a deed')}
        </button>)}
      </nav>
      {page === 'ask' && <AskPage key={token} token={token} onExpired={expired} lang={lang} />}
      {page === 'deed' && <DeedPage key={token} token={token} onExpired={expired} lang={lang} />}
      {page === 'cases' && <>
      <section className="workspace-card"><h2>{t('নতুন কেস', 'New case')}</h2>
        <form className="case-create-form" onSubmit={async e => {
          e.preventDefault(); const form = e.currentTarget; setBusy(true); setError('');
          try {
            const r = await fetch('/api/v1/cases', { method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, body: JSON.stringify(Object.fromEntries(new FormData(form))) });
            if (r.status === 401) { expired(); return; }
            if (r.status === 429) throw Error('Limit Ended');
            if (!r.ok) throw Error(t('কেস তৈরি হয়নি।', 'Could not create case.'));
            setSelected((await r.json()).id); setRevision(v => v + 1); form.reset();
          } catch (e) { setError(e instanceof Error ? e.message : 'Request failed'); } finally { setBusy(false); }
        }}>
          <label>{t('কেসের নাম', 'Case reference')}<input name="reference" required maxLength={100} className="form-input" /></label>
          <label>{t('মৌজা', 'Mouza')}<input name="mouza" required maxLength={100} className="form-input" /></label>
          <label>{t('জরিপ', 'Survey')}<select name="survey_type" className="form-input">{['CS', 'SA', 'RS', 'BS'].map(s => <option key={s}>{s}</option>)}</select></label>
          <button className="btn btn-primary" disabled={busy}>{t('তৈরি করুন', 'Create')}</button>
        </form>
      </section>
      <div className="case-picker-bar">
        <div className="case-picker"><label htmlFor="case-picker">{t('কেস খুলুন', 'Open case')}</label>
          <select id="case-picker" value={selected} onChange={e => setSelected(e.target.value)}>
            <option value="">{cases.length ? t('একটি কেস বেছে নিন', 'Select a case') : t('এখনও কোনো কেস নেই', 'No cases yet')}</option>
            {cases.map(c => <option key={c.id} value={c.id}>{c.reference}</option>)}
          </select>
        </div>
        {selected && <button type="button" className="btn btn-secondary case-delete" disabled={busy} onClick={() => void deleteSelectedCase()}>{t('কেস মুছে ফেলুন', 'Delete case')}</button>}
      </div>
      {selected && <CaseDocuments key={selected} caseId={selected} token={token} onExpired={expired} lang={lang} />}
      </>}
    </>}
  </main>;
}
createRoot(document.getElementById('root')!).render(<App />);