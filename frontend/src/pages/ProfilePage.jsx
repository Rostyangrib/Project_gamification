import React, { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext.jsx';
import { useApi } from '../api/client.js';
import { AlertTriangleIcon, CheckIcon, ChevronIcon } from '../components/DashboardIcons.jsx';
import styles from '../styles/ProfilePage.module.css';

const roleLabels = {
  user: 'Сотрудник',
  manager: 'Менеджер',
  admin: 'Администратор',
  guest: 'Гость',
};

const ProfilePage = () => {
  const { isAuthenticated, user, updateUser } = useAuth();
  const api = useApi();
  const navigate = useNavigate();
  const [form, setForm] = useState({
    email: user?.email || '',
    password: '',
    confirmPassword: '',
  });
  const [errors, setErrors] = useState({});
  const [loading, setLoading] = useState(false);
  const [success, setSuccess] = useState('');

  const displayName = useMemo(() => (
    [user?.first_name, user?.last_name].filter(Boolean).join(' ')
      || user?.username
      || 'Пользователь'
  ), [user]);
  const initials = useMemo(() => (
    [user?.first_name, user?.last_name]
      .filter(Boolean)
      .map((part) => part[0])
      .join('')
      .slice(0, 2)
      .toUpperCase()
      || displayName.slice(0, 2).toUpperCase()
  ), [displayName, user]);

  useEffect(() => {
    document.title = 'Профиль | Геймификация предприятий';
    const link = document.querySelector("link[rel~='icon']") || document.createElement('link');
    link.rel = 'icon';
    link.href = '/favicon-g.svg';
    document.head.appendChild(link);

    if (!isAuthenticated) {
      navigate('/login');
    } else if (user?.email) {
      setForm((prev) => ({ ...prev, email: user.email }));
    }
  }, [isAuthenticated, user, navigate]);

  const handleChange = (event) => {
    const { name, value } = event.target;
    setForm((prev) => ({ ...prev, [name]: value }));
    setErrors((prev) => ({ ...prev, [name]: '', submit: '' }));
    setSuccess('');
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    setSuccess('');

    const nextErrors = {};
    if (!form.email) nextErrors.email = 'Email обязателен';
    if (form.password && form.password.length < 6) {
      nextErrors.password = 'Пароль должен быть не менее 6 символов';
    }
    if (form.password !== form.confirmPassword) {
      nextErrors.confirmPassword = 'Пароли не совпадают';
    }

    if (Object.keys(nextErrors).length) {
      setErrors(nextErrors);
      return;
    }

    try {
      setLoading(true);
      const payload = {};
      if (form.email && form.email !== user?.email) payload.email = form.email;
      if (form.password) payload.password = form.password;

      if (Object.keys(payload).length === 0) {
        setSuccess('Нет изменений для сохранения');
        return;
      }

      const updated = await api.put('/users/me', payload);
      updateUser(updated);
      setSuccess('Данные профиля обновлены');
      setForm((prev) => ({ ...prev, password: '', confirmPassword: '' }));
    } catch (err) {
      setErrors((prev) => ({ ...prev, submit: err.message || 'Не удалось обновить профиль' }));
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className={styles.page}>
      <div className={styles.shell}>
        <button type="button" onClick={() => navigate(-1)} className={styles.backButton}>
          <ChevronIcon direction="left" size={17} />
          Назад
        </button>

        <header className={styles.pageHeader}>
          <div>
            <h1 className="platform-page-title">Личный профиль</h1>
          </div>
        </header>

        <div className={styles.profileGrid}>
          <aside className={styles.identityPanel} aria-label="Информация о пользователе">
            <div className={styles.identityGlow} />
            <div className={styles.avatar} aria-hidden="true">{initials}</div>
            <div className={styles.identityCopy}>
              <h2>{displayName}</h2>
              <p>{user?.email || 'Email не указан'}</p>
              <span className={styles.roleBadge}>{roleLabels[user?.role] || user?.role || 'Сотрудник'}</span>
            </div>
          </aside>

          <section className={styles.formPanel} aria-labelledby="profile-form-title">
            <div className={styles.formHeading}>
              <div>
                <h2 id="profile-form-title">Данные для входа</h2>
                <p>Оставьте поля пароля пустыми, если не хотите его менять.</p>
              </div>
            </div>

            <form onSubmit={handleSubmit} noValidate>
              <div className={styles.fieldGroup}>
                <label htmlFor="profile-email">Электронная почта</label>
                <input
                  id="profile-email"
                  type="email"
                  name="email"
                  value={form.email}
                  onChange={handleChange}
                  className={errors.email ? styles.inputError : ''}
                  placeholder="you@example.com"
                  autoComplete="email"
                  aria-invalid={Boolean(errors.email)}
                  aria-describedby={errors.email ? 'profile-email-error' : undefined}
                />
                {errors.email && <p id="profile-email-error" className={styles.errorText}>{errors.email}</p>}
              </div>

              <div className={styles.passwordGrid}>
                <div className={styles.fieldGroup}>
                  <label htmlFor="profile-password">Новый пароль</label>
                  <input
                    id="profile-password"
                    type="password"
                    name="password"
                    value={form.password}
                    onChange={handleChange}
                    className={errors.password ? styles.inputError : ''}
                    placeholder="Не менее 6 символов"
                    autoComplete="new-password"
                    aria-invalid={Boolean(errors.password)}
                    aria-describedby={errors.password ? 'profile-password-error' : undefined}
                  />
                  {errors.password && <p id="profile-password-error" className={styles.errorText}>{errors.password}</p>}
                </div>

                <div className={styles.fieldGroup}>
                  <label htmlFor="profile-confirm-password">Повторите пароль</label>
                  <input
                    id="profile-confirm-password"
                    type="password"
                    name="confirmPassword"
                    value={form.confirmPassword}
                    onChange={handleChange}
                    className={errors.confirmPassword ? styles.inputError : ''}
                    placeholder="Введите пароль ещё раз"
                    autoComplete="new-password"
                    aria-invalid={Boolean(errors.confirmPassword)}
                    aria-describedby={errors.confirmPassword ? 'profile-confirm-error' : undefined}
                  />
                  {errors.confirmPassword && <p id="profile-confirm-error" className={styles.errorText}>{errors.confirmPassword}</p>}
                </div>
              </div>

              {errors.submit && (
                <div className={`${styles.statusMessage} ${styles.statusError}`} role="alert">
                  <AlertTriangleIcon size={18} /><span>{errors.submit}</span>
                </div>
              )}
              {success && (
                <div className={`${styles.statusMessage} ${styles.statusSuccess}`} role="status">
                  <CheckIcon size={18} /><span>{success}</span>
                </div>
              )}

              <div className={styles.formActions}>
                <button type="submit" disabled={loading}>
                  {loading ? <><span className={styles.spinner} />Сохранение</> : 'Сохранить изменения'}
                </button>
              </div>
            </form>
          </section>
        </div>
      </div>
    </main>
  );
};

export default ProfilePage;
