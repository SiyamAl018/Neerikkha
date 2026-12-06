import React, { useState } from 'react';
import { ChevronRight, FolderOpen, Plus } from 'lucide-react';

export type CaseRecord = {
  id: string;
  reference: string;
  mouza: string;
  survey_type: 'CS' | 'SA' | 'RS' | 'BS';
  status: string;
};

async function errorMessage(response: Response, fallback: string): Promise<string> {
  try {
    const body: { detail?: unknown } = await response.json();
    if (typeof body.detail === 'string') return body.detail;
    if (body.detail && typeof body.detail === 'object') return JSON.stringify(body.detail);
  } catch {
    return fallback;
  }
  return fallback;
}

export function Account({
  cases,
  selectedCase,
  token,
  onSelect,
  onCreated,
  onExpired,
  lang = 'bn',
}: {
  cases: CaseRecord[];
  selectedCase: CaseRecord | null;
  token: string;
  onSelect: (record: CaseRecord) => void;
  onCreated: (record: CaseRecord) => void;
  onExpired: () => void;
  lang?: 'bn' | 'en';
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const t = (bn: string, en: string) => (lang === 'bn' ? bn : en);

  async function createCase(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setBusy(true);
    setError('');

    try {
      const response = await fetch('/api/v1/cases', {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          reference: String(form.get('reference') ?? '').trim(),
          mouza: String(form.get('mouza') ?? '').trim(),
          survey_type: String(form.get('survey_type') ?? 'CS'),
        }),
      });
      if (response.status === 401) {
        onExpired();
        return;
      }
      if (!response.ok) {
        throw new Error(await errorMessage(response, t('কেস তৈরি করা যায়নি। সার্ভারের সংযোগ পরীক্ষা করুন।', 'Could not create the case. Check the server connection.')));
      }

      onCreated(await response.json());
      formElement.reset();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t('কেস তৈরি করা যায়নি।', 'Could not create the case.'));
    } finally {
      setBusy(false);
    }
  }

  return (
    <aside className="workspace-card case-catalog">
      <div className="workspace-section-heading">
        <div className="page-eyebrow">{t('আপনার সংরক্ষিত কেস', 'YOUR CASES')}</div>
        <span className="workspace-count">{cases.length}</span>
      </div>

      <form id="new-case-form" className="workspace-create-form" onSubmit={(event) => void createCase(event)}>
        <h2>{t('নতুন কেস', 'New case')}</h2>
        <label>
          {t('কেসের নাম', 'Case name')}
          <input name="reference" required maxLength={100} placeholder={t('যেমন: উত্তরাধিকার যাচাই', 'e.g. Family property review')} />
        </label>
        <label>
          {t('মৌজা', 'Mouza')}
          <input name="mouza" required maxLength={100} placeholder={t('মৌজার নাম লিখুন', 'Enter mouza name')} />
        </label>
        <label>
          {t('জরিপের ধরন', 'Survey type')}
          <select name="survey_type" defaultValue="CS">
            <option value="CS">CS</option>
            <option value="SA">SA</option>
            <option value="RS">RS</option>
            <option value="BS">BS</option>
          </select>
        </label>
        {error && <div className="banner-notice danger" role="alert">{error}</div>}
        <button type="submit" className="btn btn-primary" disabled={busy}>
          <Plus size={16} /> {busy ? t('সংরক্ষণ হচ্ছে…', 'Saving…') : t('কেস সংরক্ষণ করুন', 'Save case')}
        </button>
      </form>

      <div className="workspace-case-list" aria-label={t('কেসসমূহ', 'Cases')}>
        {cases.length === 0 ? (
          <p className="workspace-empty">{t('এখনও কোনো কেস নেই। শুরু করতে একটি কেস তৈরি করুন।', 'No cases yet. Create one to get started.')}</p>
        ) : cases.map((record) => (
          <button
            type="button"
            key={record.id}
            className={`workspace-case-link ${selectedCase?.id === record.id ? 'active' : ''}`}
            onClick={() => onSelect(record)}
          >
            <span className="workspace-case-link-icon"><FolderOpen size={17} /></span>
            <span className="workspace-case-link-copy">
              <strong>{record.reference}</strong>
              <small>{record.mouza} · {record.survey_type}</small>
            </span>
            <ChevronRight size={15} />
          </button>
        ))}
      </div>
    </aside>
  );
}
