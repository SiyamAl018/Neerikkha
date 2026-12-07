import { useCallback, useEffect, useState, type ReactNode } from 'react';
import {
  Activity,
  BarChart3,
  FileText,
  Gauge,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Users,
} from 'lucide-react';
import './admin.css';

export type Identity = {
  id: string;
  email: string;
  display_name: string;
  role: string;
};

type AdminTab = 'dashboard' | 'users' | 'documents' | 'usage' | 'activity';

type StatsResponse = {
  users: { total: number; active: number; inactive: number; by_role: Record<string, number> };
  cases: { total: number; active: number; deleted: number; by_status: Record<string, number> };
  documents: { active_count: number; total_bytes: number };
  usage_today: { day: string; cases: number; documents: number; active_users: number };
  audit_last_24h: number;
};

type UserListItem = {
  id: string;
  email: string;
  display_name: string;
  role: string;
  active: boolean;
  created_at: string;
  case_count: number;
  today_cases_used: number;
  today_documents_used: number;
};

type UserDetail = {
  id: string;
  email: string;
  display_name: string;
  role: string;
  active: boolean;
  created_at: string;
  active_sessions: number;
  last_login_at: string | null;
  cases_by_status: Record<string, number>;
  usage_today: {
    day: string;
    cases_used: number;
    cases_limit: number;
    documents_used: number;
    documents_limit: number;
  };
};

type DocumentRow = {
  document_id: string;
  case_id: string;
  case_reference: string;
  case_status: string;
  ocr_started_at: string | null;
  ocr_progress: { completed_pages?: number; total_pages?: number; engine?: string; error?: string } | null;
  owner_id: string;
  owner_email: string;
  document_type: string;
  content_type: string | null;
  page_count: number | null;
  byte_size: number;
  type_confirmed: boolean;
  warnings: string[];
  has_ocr_result: boolean;
  reviewed_at: string | null;
  field_reviewed_at: string | null;
  created_at: string;
};

type UsageRow = {
  user_id: string;
  email: string;
  display_name: string;
  active: boolean;
  cases_used: number;
  cases_limit: number;
  documents_used: number;
  documents_limit: number;
  case_limit_reached: boolean;
  document_limit_reached: boolean;
};

type AuditRow = {
  id: string;
  actor_id: string | null;
  actor_email: string | null;
  actor_role: string | null;
  action: string;
  target_id: string | null;
  created_at: string;
};

type Paginated<T> = { items: T[]; total: number; limit: number; offset: number };

const PAGE_SIZE = 10;

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatDate(value: string | null): string {
  if (!value) return '—';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString();
}

export function AdminPanel({
  token,
  me,
  onExpired,
  lang = 'bn',
}: {
  token: string;
  me: Identity;
  onExpired: () => void;
  lang?: 'bn' | 'en';
}) {
  const t = useCallback((bn: string, en: string) => (lang === 'bn' ? bn : en), [lang]);
  const [tab, setTab] = useState<AdminTab>('dashboard');
  const [loading, setLoading] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [denied, setDenied] = useState(false);

  const [stats, setStats] = useState<StatsResponse | null>(null);

  const [users, setUsers] = useState<Paginated<UserListItem> | null>(null);
  const [userSearch, setUserSearch] = useState('');
  const [userRole, setUserRole] = useState('');
  const [userActive, setUserActive] = useState('');
  const [userOffset, setUserOffset] = useState(0);
  const [selectedUser, setSelectedUser] = useState<UserDetail | null>(null);

  const [docs, setDocs] = useState<Paginated<DocumentRow> | null>(null);
  const [docCaseStatus, setDocCaseStatus] = useState('');
  const [docType, setDocType] = useState('');
  const [docOffset, setDocOffset] = useState(0);

  const [usage, setUsage] = useState<(Paginated<UsageRow> & {
    day: string;
    defaults: { daily_case_limit: number; daily_document_limit: number };
  }) | null>(null);
  const [usageDay, setUsageDay] = useState('');
  const [usageAtLimit, setUsageAtLimit] = useState('');
  const [usageOffset, setUsageOffset] = useState(0);

  const [audits, setAudits] = useState<Paginated<AuditRow> | null>(null);
  const [auditAction, setAuditAction] = useState('');
  const [auditOffset, setAuditOffset] = useState(0);

  const requestJson = useCallback(
    async <T,>(path: string, init?: RequestInit): Promise<T | undefined> => {
      const response = await fetch(`/api/v1/admin${path}`, {
        ...init,
        headers: {
          Authorization: `Bearer ${token}`,
          ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
          ...(init?.headers ?? {}),
        },
      });
      if (response.status === 401) {
        onExpired();
        return undefined;
      }
      const data = await response.json().catch(() => ({}));
      if (response.status === 403) {
        setDenied(true);
        throw new Error(typeof data.detail === 'string' ? data.detail : t('অ্যাডমিন অনুমতি নেই।', 'Admin access required.'));
      }
      if (!response.ok) {
        throw new Error(typeof data.detail === 'string' ? data.detail : t('তথ্য লোড করা যায়নি।', 'Request failed.'));
      }
      return data as T;
    },
    [token, onExpired, t],
  );

  const loadTab = useCallback(async () => {
    setLoading(true);
    setError('');
    setDenied(false);
    try {
      if (tab === 'dashboard') {
        const res = await requestJson<StatsResponse>('/stats');
        if (res) setStats(res);
      } else if (tab === 'users') {
        const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(userOffset) });
        if (userSearch.trim()) params.set('search', userSearch.trim());
        if (userRole) params.set('role', userRole);
        if (userActive) params.set('active', userActive);
        const res = await requestJson<Paginated<UserListItem>>(`/users?${params.toString()}`);
        if (res) setUsers(res);
      } else if (tab === 'documents') {
        const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(docOffset) });
        if (docCaseStatus) params.set('case_status', docCaseStatus);
        if (docType) params.set('document_type', docType);
        const res = await requestJson<Paginated<DocumentRow>>(`/documents?${params.toString()}`);
        if (res) setDocs(res);
      } else if (tab === 'usage') {
        const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(usageOffset) });
        if (usageDay) params.set('day', usageDay);
        if (usageAtLimit) params.set('at_limit', usageAtLimit);
        const res = await requestJson<
          Paginated<UsageRow> & {
            day: string;
            defaults: { daily_case_limit: number; daily_document_limit: number };
          }
        >(`/usage?${params.toString()}`);
        if (res) setUsage(res);
      } else if (tab === 'activity') {
        const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(auditOffset) });
        if (auditAction.trim()) params.set('action', auditAction.trim());
        const res = await requestJson<Paginated<AuditRow>>(`/audit-logs?${params.toString()}`);
        if (res) setAudits(res);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : t('অনুরোধ ব্যর্থ হয়েছে।', 'Request failed.'));
    } finally {
      setLoading(false);
    }
  }, [
    tab,
    requestJson,
    userOffset,
    userSearch,
    userRole,
    userActive,
    docOffset,
    docCaseStatus,
    docType,
    usageOffset,
    usageDay,
    usageAtLimit,
    auditOffset,
    auditAction,
    t,
  ]);

  useEffect(() => {
    void loadTab();
  }, [loadTab]);

  async function openUserDetail(userId: string) {
    setError('');
    try {
      const detail = await requestJson<UserDetail>(`/users/${userId}`);
      if (detail) setSelectedUser(detail);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load user');
    }
  }

  async function runUserAction(
    user: { id: string; email: string },
    action: 'deactivate' | 'activate' | 'revoke-sessions',
  ) {
    const confirmCopy =
      action === 'deactivate'
        ? t(`“${user.email}” অ্যাকাউন্ট নিষ্ক্রিয় করে সব সেশন বাতিল করবেন?`, `Deactivate “${user.email}” and revoke all active sessions?`)
        : action === 'activate'
          ? t(`“${user.email}” অ্যাকাউন্ট পুনরায় সক্রিয় করবেন?`, `Reactivate “${user.email}”?`)
          : t(`“${user.email}”-এর সব সক্রিয় সেশন বাতিল করবেন?`, `Revoke all active sessions for “${user.email}”?`);
    if (!window.confirm(confirmCopy)) return;

    setActionBusy(true);
    setError('');
    setNotice('');
    try {
      const result = await requestJson<{ sessions_revoked?: number }>(
        `/users/${user.id}/${action}`,
        { method: 'POST', body: '{}' },
      );
      if (!result) return;
      if (action === 'deactivate') {
        setNotice(
          t(
            `অ্যাকাউন্ট নিষ্ক্রিয় করা হয়েছে (${result.sessions_revoked ?? 0}টি সেশন বাতিল)।`,
            `Account deactivated (${result.sessions_revoked ?? 0} session(s) revoked).`,
          ),
        );
      } else if (action === 'activate') {
        setNotice(t('অ্যাকাউন্ট সক্রিয় করা হয়েছে।', 'Account activated.'));
      } else {
        setNotice(
          t(
            `${result.sessions_revoked ?? 0}টি সক্রিয় সেশন বাতিল করা হয়েছে।`,
            `Revoked ${result.sessions_revoked ?? 0} active session(s).`,
          ),
        );
      }
      await loadTab();
      if (selectedUser?.id === user.id) {
        await openUserDetail(user.id);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Action failed');
    } finally {
      setActionBusy(false);
    }
  }

  if (denied) {
    return (
      <section className="workspace-card">
        <div className="banner-notice danger" role="alert">
          <ShieldAlert size={18} />
          <div>
            <strong>{t('প্রবেশাধিকার নেই:', 'Access Denied:')}</strong>{' '}
            {error || t('এই অংশটি শুধুমাত্র অ্যাডমিনের জন্য।', 'Administrator permissions are required.')}
          </div>
        </div>
      </section>
    );
  }

  const tabs: { id: AdminTab; label: string; icon: ReactNode }[] = [
    { id: 'dashboard', label: t('ড্যাশবোর্ড', 'Dashboard'), icon: <BarChart3 size={15} /> },
    { id: 'users', label: t('ব্যবহারকারী ব্যবস্থাপনা', 'Users'), icon: <Users size={15} /> },
    { id: 'documents', label: t('নথি ও প্রক্রিয়া', 'Documents & Status'), icon: <FileText size={15} /> },
    { id: 'usage', label: t('দৈনিক সীমা', 'Usage Limits'), icon: <Gauge size={15} /> },
    { id: 'activity', label: t('কার্যকলাপ ও অডিট', 'Activity / Audit'), icon: <Activity size={15} /> },
  ];

  return (
    <div className="workspace-signed-in">
      <div className="admin-header-meta">
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <span className="admin-badge">
            <ShieldCheck size={14} />
            {t('অ্যাডমিন প্যানেল', 'Admin Panel')}
          </span>
          <span style={{ fontSize: 13, color: 'var(--neutral-600)' }}>
            {me.display_name} ({me.email})
          </span>
        </div>
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          disabled={loading || actionBusy}
          onClick={() => void loadTab()}
        >
          <RefreshCw size={14} />
          {t('রিফ্রেশ', 'Refresh')}
        </button>
      </div>

      <nav className="admin-tabs" aria-label={t('অ্যাডমিন মেনু', 'Admin navigation')}>
        {tabs.map((item) => (
          <button
            key={item.id}
            type="button"
            className={`btn btn-sm ${tab === item.id ? 'btn-primary' : 'btn-secondary'}`}
            aria-current={tab === item.id ? 'page' : undefined}
            onClick={() => {
              setTab(item.id);
              setError('');
              setNotice('');
            }}
          >
            {item.icon}
            {item.label}
          </button>
        ))}
      </nav>

      {error && (
        <p className="banner-notice danger" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <p className="banner-notice success" role="status">
          {notice}
        </p>
      )}
      {loading && (
        <p className="rag-muted" role="status" style={{ marginBottom: 16 }}>
          {t('তথ্য লোড হচ্ছে…', 'Loading admin data…')}
        </p>
      )}

      {tab === 'dashboard' && stats && (
        <>
          <div className="admin-kpi-grid">
            <div className="admin-kpi-card">
              <div className="admin-kpi-label">{t('মোট ব্যবহারকারী', 'Total Users')}</div>
              <div className="admin-kpi-value">{stats.users.total}</div>
              <div className="admin-kpi-sub">
                {t('সক্রিয়', 'Active')}: {stats.users.active} · {t('নিষ্ক্রিয়', 'Inactive')}:{' '}
                {stats.users.inactive}
              </div>
            </div>
            <div className="admin-kpi-card">
              <div className="admin-kpi-label">{t('সক্রিয় কেস', 'Active Cases')}</div>
              <div className="admin-kpi-value">{stats.cases.active}</div>
              <div className="admin-kpi-sub">
                {t('মোট', 'Total')}: {stats.cases.total} · {t('মুছে ফেলা', 'Deleted')}:{' '}
                {stats.cases.deleted}
              </div>
            </div>
            <div className="admin-kpi-card">
              <div className="admin-kpi-label">{t('সক্রিয় নথি', 'Active Documents')}</div>
              <div className="admin-kpi-value">{stats.documents.active_count}</div>
              <div className="admin-kpi-sub">
                {t('মোট আকার', 'Total size')}: {formatBytes(stats.documents.total_bytes)}
              </div>
            </div>
            <div className="admin-kpi-card">
              <div className="admin-kpi-label">
                {t('আজকের ব্যবহার', 'Usage Today')} ({stats.usage_today.day})
              </div>
              <div className="admin-kpi-value">
                {stats.usage_today.cases} / {stats.usage_today.documents}
              </div>
              <div className="admin-kpi-sub">
                {t('কেস / নথি · ব্যবহারকারী:', 'Cases / Docs · Active users:')}{' '}
                {stats.usage_today.active_users}
              </div>
            </div>
            <div className="admin-kpi-card">
              <div className="admin-kpi-label">{t('গত ২৪ ঘণ্টার অডিট', 'Audit Events (24h)')}</div>
              <div className="admin-kpi-value">{stats.audit_last_24h}</div>
              <div className="admin-kpi-sub">{t('লগইন, আপলোড ও অ্যাডমিন কাজ', 'Logins, uploads & admin actions')}</div>
            </div>
          </div>

          <div className="admin-split-grid">
            <section className="workspace-card">
              <h2>{t('ভূমিকা অনুযায়ী ব্যবহারকারী', 'Users by Role')}</h2>
              <table className="admin-table">
                <thead>
                  <tr>
                    <th>{t('ভূমিকা', 'Role')}</th>
                    <th>{t('সংখ্যা', 'Count')}</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(stats.users.by_role).map(([role, count]) => (
                    <tr key={role}>
                      <td>{role}</td>
                      <td>{count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>

            <section className="workspace-card">
              <h2>{t('কেসের অবস্থা', 'Cases by Status')}</h2>
              <table className="admin-table">
                <thead>
                  <tr>
                    <th>{t('অবস্থা', 'Status')}</th>
                    <th>{t('সংখ্যা', 'Count')}</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(stats.cases.by_status).map(([status, count]) => (
                    <tr key={status}>
                      <td>{status}</td>
                      <td>{count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          </div>
        </>
      )}

      {tab === 'users' && (
        <section className="workspace-card">
          <h2>{t('ব্যবহারকারী ব্যবস্থাপনা', 'User Management')}</h2>
          <div className="admin-toolbar">
            <label>
              {t('খুঁজুন (ইমেইল/নাম)', 'Search (email/name)')}
              <input
                className="form-input"
                value={userSearch}
                onChange={(e) => {
                  setUserSearch(e.target.value);
                  setUserOffset(0);
                }}
                placeholder="buyer@example.com"
              />
            </label>
            <label>
              {t('ভূমিকা', 'Role')}
              <select
                className="form-input"
                value={userRole}
                onChange={(e) => {
                  setUserRole(e.target.value);
                  setUserOffset(0);
                }}
              >
                <option value="">{t('সব', 'All')}</option>
                <option value="buyer">buyer</option>
                <option value="professional">professional</option>
                <option value="evaluator">evaluator</option>
                <option value="admin">admin</option>
              </select>
            </label>
            <label>
              {t('অবস্থা', 'Active')}
              <select
                className="form-input"
                value={userActive}
                onChange={(e) => {
                  setUserActive(e.target.value);
                  setUserOffset(0);
                }}
              >
                <option value="">{t('সব', 'All')}</option>
                <option value="true">{t('সক্রিয়', 'Active')}</option>
                <option value="false">{t('নিষ্ক্রিয়', 'Inactive')}</option>
              </select>
            </label>
          </div>

          {users && (
            <>
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>{t('ব্যবহারকারী', 'User')}</th>
                      <th>{t('ভূমিকা', 'Role')}</th>
                      <th>{t('অবস্থা', 'Status')}</th>
                      <th>{t('কেস', 'Cases')}</th>
                      <th>{t('আজকের ব্যবহার', 'Today (Case/Doc)')}</th>
                      <th>{t('পদক্ষেপ', 'Actions')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {users.items.length === 0 ? (
                      <tr>
                        <td colSpan={6} className="workspace-empty">
                          {t('কোনো ব্যবহারকারী পাওয়া যায়নি।', 'No matching users found.')}
                        </td>
                      </tr>
                    ) : (
                      users.items.map((u) => {
                        const isSelf = u.id === me.id;
                        const isProtectedAdmin = u.role === 'admin' || u.role === 'super_admin';
                        return (
                          <tr key={u.id}>
                            <td>
                              <strong>{u.display_name}</strong>
                              <div className="rag-muted">{u.email}</div>
                            </td>
                            <td>
                              <span className={`admin-badge ${isProtectedAdmin ? '' : 'muted'}`}>
                                {u.role}
                              </span>
                            </td>
                            <td>
                              <span className={`admin-badge ${u.active ? 'ok' : 'danger'}`}>
                                {u.active ? t('সক্রিয়', 'Active') : t('নিষ্ক্রিয়', 'Inactive')}
                              </span>
                            </td>
                            <td>{u.case_count}</td>
                            <td>
                              {u.today_cases_used} / {u.today_documents_used}
                            </td>
                            <td>
                              <div className="admin-actions-cell">
                                <button
                                  type="button"
                                  className="btn btn-secondary btn-sm"
                                  onClick={() => void openUserDetail(u.id)}
                                >
                                  {t('বিস্তারিত', 'Details')}
                                </button>
                                {!isProtectedAdmin && u.active && (
                                  <button
                                    type="button"
                                    className="btn btn-secondary btn-sm"
                                    disabled={actionBusy}
                                    onClick={() => void runUserAction(u, 'deactivate')}
                                  >
                                    {t('নিষ্ক্রিয় করুন', 'Deactivate')}
                                  </button>
                                )}
                                {!isProtectedAdmin && !u.active && (
                                  <button
                                    type="button"
                                    className="btn btn-primary btn-sm"
                                    disabled={actionBusy}
                                    onClick={() => void runUserAction(u, 'activate')}
                                  >
                                    {t('সক্রিয় করুন', 'Activate')}
                                  </button>
                                )}
                                {!isSelf && (
                                  <button
                                    type="button"
                                    className="btn btn-secondary btn-sm"
                                    disabled={actionBusy}
                                    onClick={() => void runUserAction(u, 'revoke-sessions')}
                                  >
                                    {t('সেশন বাতিল', 'Revoke Sessions')}
                                  </button>
                                )}
                              </div>
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>

              <div className="admin-pagination">
                <span>
                  {t('মোট:', 'Total:')} {users.total}
                </span>
                <div style={{ display: 'flex', gap: 8 }}>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={userOffset === 0}
                    onClick={() => setUserOffset(Math.max(0, userOffset - PAGE_SIZE))}
                  >
                    {t('আগের পাতা', 'Previous')}
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={userOffset + PAGE_SIZE >= users.total}
                    onClick={() => setUserOffset(userOffset + PAGE_SIZE)}
                  >
                    {t('পরের পাতা', 'Next')}
                  </button>
                </div>
              </div>
            </>
          )}

          {selectedUser && (
            <div className="admin-detail-panel">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
                <h3>
                  {selectedUser.display_name} ({selectedUser.email})
                </h3>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => setSelectedUser(null)}
                >
                  {t('বন্ধ করুন', 'Close')}
                </button>
              </div>
              <div className="admin-detail-grid">
                <div className="admin-kv">
                  <span>{t('ভূমিকা ও অবস্থা', 'Role & Status')}</span>
                  <strong>
                    {selectedUser.role} ·{' '}
                    {selectedUser.active ? t('সক্রিয়', 'Active') : t('নিষ্ক্রিয়', 'Inactive')}
                  </strong>
                </div>
                <div className="admin-kv">
                  <span>{t('সক্রিয় সেশন', 'Active Sessions')}</span>
                  <strong>{selectedUser.active_sessions}</strong>
                </div>
                <div className="admin-kv">
                  <span>{t('সর্বশেষ লগইন', 'Last Login')}</span>
                  <strong>{formatDate(selectedUser.last_login_at)}</strong>
                </div>
                <div className="admin-kv">
                  <span>
                    {t('আজকের সীমা', 'Usage Today')} ({selectedUser.usage_today.day})
                  </span>
                  <strong>
                    {selectedUser.usage_today.cases_used}/{selectedUser.usage_today.cases_limit}{' '}
                    {t('কেস', 'cases')} · {selectedUser.usage_today.documents_used}/
                    {selectedUser.usage_today.documents_limit} {t('নথি', 'docs')}
                  </strong>
                </div>
              </div>
            </div>
          )}
        </section>
      )}

      {tab === 'documents' && (
        <section className="workspace-card">
          <h2>{t('নথি ও প্রক্রিয়াকরণ অবস্থা', 'Documents & Processing Status')}</h2>
          <div className="admin-toolbar">
            <label>
              {t('কেসের অবস্থা', 'Case Status')}
              <select
                className="form-input"
                value={docCaseStatus}
                onChange={(e) => {
                  setDocCaseStatus(e.target.value);
                  setDocOffset(0);
                }}
              >
                <option value="">{t('সব', 'All')}</option>
                {['draft', 'documents_ready', 'queued', 'processing', 'needs_verification', 'ready', 'failed'].map(
                  (s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ),
                )}
              </select>
            </label>
            <label>
              {t('নথির ধরন', 'Document Type')}
              <select
                className="form-input"
                value={docType}
                onChange={(e) => {
                  setDocType(e.target.value);
                  setDocOffset(0);
                }}
              >
                <option value="">{t('সব', 'All')}</option>
                <option value="deed">deed</option>
                <option value="mutation">mutation</option>
                <option value="khatian">khatian</option>
              </select>
            </label>
          </div>

          {docs && (
            <>
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>{t('কেস', 'Case')}</th>
                      <th>{t('মালিক', 'Owner')}</th>
                      <th>{t('নথির ধরন', 'Type')}</th>
                      <th>{t('আকার / পাতা', 'Size / Pages')}</th>
                      <th>{t('প্রক্রিয়া / ওসিআর', 'Status / OCR')}</th>
                      <th>{t('আপলোড সময়', 'Created')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {docs.items.length === 0 ? (
                      <tr>
                        <td colSpan={6} className="workspace-empty">
                          {t('কোনো নথি পাওয়া যায়নি।', 'No documents found.')}
                        </td>
                      </tr>
                    ) : (
                      docs.items.map((d) => (
                        <tr key={d.document_id}>
                          <td>
                            <strong>{d.case_reference}</strong>
                            <div className="admin-mono rag-muted">{d.case_status}</div>
                          </td>
                          <td>{d.owner_email}</td>
                          <td>{d.document_type}</td>
                          <td>
                            {formatBytes(d.byte_size)} · {d.page_count ?? '—'} {t('পাতা', 'p')}
                          </td>
                          <td>
                            {d.has_ocr_result ? (
                              <span className="admin-badge ok">
                                {d.field_reviewed_at
                                  ? t('ক্ষেত্র যাচাইকৃত', 'Fields reviewed')
                                  : t('ওসিআর সম্পন্ন', 'OCR complete')}
                              </span>
                            ) : d.ocr_progress?.error ? (
                              <span className="admin-badge danger">{d.ocr_progress.error}</span>
                            ) : (
                              <span className="admin-badge muted">
                                {d.ocr_progress?.completed_pages !== undefined
                                  ? `${d.ocr_progress.completed_pages}/${d.ocr_progress.total_pages ?? '?'}`
                                  : d.case_status}
                              </span>
                            )}
                          </td>
                          <td>{formatDate(d.created_at)}</td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>

              <div className="admin-pagination">
                <span>
                  {t('মোট:', 'Total:')} {docs.total}
                </span>
                <div style={{ display: 'flex', gap: 8 }}>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={docOffset === 0}
                    onClick={() => setDocOffset(Math.max(0, docOffset - PAGE_SIZE))}
                  >
                    {t('আগের পাতা', 'Previous')}
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={docOffset + PAGE_SIZE >= docs.total}
                    onClick={() => setDocOffset(docOffset + PAGE_SIZE)}
                  >
                    {t('পরের পাতা', 'Next')}
                  </button>
                </div>
              </div>
            </>
          )}
        </section>
      )}

      {tab === 'usage' && (
        <section className="workspace-card">
          <h2>{t('দৈনিক ব্যবহারের সীমা', 'Daily Usage Limits')}</h2>
          <div className="admin-toolbar">
            <label>
              {t('তারিখ (Asia/Dhaka)', 'Day (Asia/Dhaka)')}
              <input
                type="date"
                className="form-input"
                value={usageDay}
                onChange={(e) => {
                  setUsageDay(e.target.value);
                  setUsageOffset(0);
                }}
              />
            </label>
            <label>
              {t('সীমা পূর্ণ অবস্থা', 'Limit Status')}
              <select
                className="form-input"
                value={usageAtLimit}
                onChange={(e) => {
                  setUsageAtLimit(e.target.value);
                  setUsageOffset(0);
                }}
              >
                <option value="">{t('সব', 'All')}</option>
                <option value="true">{t('সীমা পূর্ণ', 'At limit')}</option>
                <option value="false">{t('সীমার নিচে', 'Below limit')}</option>
              </select>
            </label>
          </div>

          {usage && (
            <>
              <p className="rag-muted" style={{ marginBottom: 14 }}>
                {t('তারিখ:', 'Date:')} <strong>{usage.day}</strong> ·{' '}
                {t('দৈনিক সীমা:', 'Defaults:')} {usage.defaults.daily_case_limit}{' '}
                {t('কেস', 'cases')} / {usage.defaults.daily_document_limit}{' '}
                {t('নথি', 'documents')}
              </p>
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>{t('ব্যবহারকারী', 'User')}</th>
                      <th>{t('কেস', 'Cases')}</th>
                      <th>{t('নথি', 'Documents')}</th>
                      <th>{t('অবস্থা', 'Quota Status')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {usage.items.length === 0 ? (
                      <tr>
                        <td colSpan={4} className="workspace-empty">
                          {t('এই দিনে কোনো ব্যবহার নেই।', 'No usage recorded for this day.')}
                        </td>
                      </tr>
                    ) : (
                      usage.items.map((row) => (
                        <tr key={row.user_id}>
                          <td>
                            <strong>{row.display_name}</strong>
                            <div className="rag-muted">{row.email}</div>
                          </td>
                          <td>
                            {row.cases_used} / {row.cases_limit}
                          </td>
                          <td>
                            {row.documents_used} / {row.documents_limit}
                          </td>
                          <td>
                            {row.case_limit_reached || row.document_limit_reached ? (
                              <span className="admin-badge warn">{t('সীমা পূর্ণ', 'Limit Reached')}</span>
                            ) : (
                              <span className="admin-badge ok">{t('স্বাভাবিক', 'Within Limit')}</span>
                            )}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>

              <div className="admin-pagination">
                <span>
                  {t('মোট:', 'Total:')} {usage.total}
                </span>
                <div style={{ display: 'flex', gap: 8 }}>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={usageOffset === 0}
                    onClick={() => setUsageOffset(Math.max(0, usageOffset - PAGE_SIZE))}
                  >
                    {t('আগের পাতা', 'Previous')}
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={usageOffset + PAGE_SIZE >= usage.total}
                    onClick={() => setUsageOffset(usageOffset + PAGE_SIZE)}
                  >
                    {t('পরের পাতা', 'Next')}
                  </button>
                </div>
              </div>
            </>
          )}
        </section>
      )}

      {tab === 'activity' && (
        <section className="workspace-card">
          <h2>{t('কার্যকলাপ ও অডিট লগ', 'Activity & Audit Logs')}</h2>
          <div className="admin-toolbar">
            <label>
              {t('অ্যাকশন ফিল্টার', 'Filter by Action')}
              <input
                className="form-input"
                value={auditAction}
                onChange={(e) => {
                  setAuditAction(e.target.value);
                  setAuditOffset(0);
                }}
                placeholder="login / admin_user_deactivated"
              />
            </label>
          </div>

          {audits && (
            <>
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>{t('সময়', 'Timestamp')}</th>
                      <th>{t('সম্পাদনকারী', 'Actor')}</th>
                      <th>{t('কার্যকলাপ', 'Action')}</th>
                      <th>{t('টার্গেট আইডি', 'Target ID')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {audits.items.length === 0 ? (
                      <tr>
                        <td colSpan={4} className="workspace-empty">
                          {t('কোনো অডিট লগ পাওয়া যায়নি।', 'No audit events found.')}
                        </td>
                      </tr>
                    ) : (
                      audits.items.map((a) => (
                        <tr key={a.id}>
                          <td>{formatDate(a.created_at)}</td>
                          <td>
                            {a.actor_email ?? 'system'}
                            {a.actor_role && <span className="rag-muted"> ({a.actor_role})</span>}
                          </td>
                          <td>
                            <span className="admin-badge muted">{a.action}</span>
                          </td>
                          <td className="admin-mono">{a.target_id ?? '—'}</td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>

              <div className="admin-pagination">
                <span>
                  {t('মোট:', 'Total:')} {audits.total}
                </span>
                <div style={{ display: 'flex', gap: 8 }}>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={auditOffset === 0}
                    onClick={() => setAuditOffset(Math.max(0, auditOffset - PAGE_SIZE))}
                  >
                    {t('আগের পাতা', 'Previous')}
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={auditOffset + PAGE_SIZE >= audits.total}
                    onClick={() => setAuditOffset(auditOffset + PAGE_SIZE)}
                  >
                    {t('পরের পাতা', 'Next')}
                  </button>
                </div>
              </div>
            </>
          )}
        </section>
      )}
    </div>
  );
}
