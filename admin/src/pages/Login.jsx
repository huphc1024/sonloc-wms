import { useEffect, useState } from 'react';
import { useNavigate, Navigate } from 'react-router-dom';
import { useAuth } from '../auth.jsx';
import { useLocale } from '../i18n/locale.jsx';
import { BRAND_NAME, BRAND_TAGLINE } from '../brand.js';
import tpFlowMark from '../tp-flow-mark.svg';

export default function Login({ stayOnPage = false }) {
  const { user, login } = useAuth();
  const { t, locale, setLocale } = useLocale();
  const navigate = useNavigate();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [flashMessage] = useState(() => {
    try {
      return sessionStorage.getItem('login_flash_message') || '';
    } catch {
      return '';
    }
  });
  useEffect(() => {
    if (!flashMessage) return;
    try {
      sessionStorage.removeItem('login_flash_message');
    } catch { /* noop */ }
  }, [flashMessage]);

  if (user) return <Navigate to="/" replace />;

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const userData = await login(username, password);
      if (stayOnPage) return;
      if (userData && userData.role !== 'ADMIN') {
        setError(t('auth.notAuthorized'));
        setLoading(false);
        return;
      }
      navigate('/');
    } catch (err) {
      setError(err.message === 'Not authorized' ? t('auth.notAuthorized') : t('auth.wrongCredentials'));
      setPassword('');
    } finally {
      setLoading(false);
    }
  }

  const flashDisplay = flashMessage === 'Password changed. Please sign in with your new password.'
    ? t('auth.passwordChanged')
    : flashMessage;

  return (
    <div className="login-page">
      <div className="login-card">
        <div className="login-logo">
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
            <img src={tpFlowMark} width="24" height="24" alt="" />
            {BRAND_NAME}
          </span>
          <div className="topbar-lang" role="group" aria-label={t('lang.label')}>
            <button
              type="button"
              className={`topbar-lang-btn${locale === 'vi' ? ' active' : ''}`}
              onClick={() => setLocale('vi')}
            >
              {t('lang.vi')}
            </button>
            <button
              type="button"
              className={`topbar-lang-btn${locale === 'en' ? ' active' : ''}`}
              onClick={() => setLocale('en')}
            >
              {t('lang.en')}
            </button>
          </div>
        </div>
        <p>{BRAND_TAGLINE}</p>
        {flashDisplay && (
          <div
            role="status"
            className="login-success"
            style={{
              background: 'var(--success-bg)',
              color: 'var(--success)',
              padding: '10px 14px',
              borderRadius: 6,
              marginBottom: 16,
              fontSize: 14,
            }}
          >
            {flashDisplay}
          </div>
        )}
        {error && <div className="login-error">{error}</div>}
        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label>{t('common.username')}</label>
            <input
              className="form-input"
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoFocus
            />
          </div>
          <div className="form-group">
            <label>{t('common.password')}</label>
            <input
              className="form-input"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>
          <button className="btn btn-primary" type="submit" disabled={loading}>
            {loading ? t('auth.signingIn') : t('auth.signIn')}
          </button>
        </form>
      </div>
    </div>
  );
}
