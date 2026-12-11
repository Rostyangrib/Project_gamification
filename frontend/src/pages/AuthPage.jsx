import React, { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useGSAP } from '@gsap/react';
import gsap from 'gsap';
import { API_BASE_URL } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';
import { useTheme } from '../context/ThemeContext.jsx';
import { BrandMark, CheckIcon, MoonIcon, SunIcon } from '../components/DashboardIcons.jsx';
import { getDefaultRouteForRole } from '../utils/roles.js';
import styles from '../styles/AuthPage.module.css';

const EyeIcon = ({ hidden = false }) => (
  <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {hidden ? (
      <><path d="M3 3l18 18"/><path d="M10.6 10.6a2 2 0 0 0 2.8 2.8M9.9 4.2A10.6 10.6 0 0 1 12 4c6.5 0 10 8 10 8a17.7 17.7 0 0 1-2.1 3.3M6.6 6.6C3.6 8.6 2 12 2 12s3.5 8 10 8a10.4 10.4 0 0 0 5.4-1.5"/></>
    ) : (
      <><path d="M2 12s3.5-8 10-8 10 8 10 8-3.5 8-10 8S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></>
    )}
  </svg>
);

const AuthPage = () => {
  const { setToken } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const navigate = useNavigate();
  const pageRef = useRef(null);
  const redirectTimerRef = useRef(null);
  const [isLogin, setIsLogin] = useState(true);
  const [formData, setFormData] = useState({
    email: '', password: '', confirmPassword: '', firstName: '', lastName: '', username: '',
  });
  const [errors, setErrors] = useState({});
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useGSAP(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    gsap.from(`.${styles.brandContent}`, { x: -24, opacity: 0, duration: 0.7, ease: 'power3.out' });
    gsap.from(`.${styles.formShell}`, { x: 24, opacity: 0, duration: 0.65, ease: 'power3.out', delay: 0.08 });
    gsap.to(`.${styles.ambientOrb}`, { x: 18, y: -12, duration: 7, repeat: -1, yoyo: true, ease: 'sine.inOut' });
  }, { scope: pageRef });

  useEffect(() => {
    document.title = `${isLogin ? 'Вход' : 'Регистрация'} | Геймификация предприятий`;
  }, [isLogin]);

  useEffect(() => () => {
    if (redirectTimerRef.current) {
      window.clearTimeout(redirectTimerRef.current);
    }
  }, []);

  const handleInputChange = (event) => {
    const { name, value } = event.target;
    setFormData((current) => ({ ...current, [name]: value }));
    setErrors((current) => ({ ...current, [name]: '', submit: '' }));
  };

  const validateForm = () => {
    const nextErrors = {};
    if (!formData.email) nextErrors.email = 'Электронная почта обязательна';
    else if (!/\S+@\S+\.\S+/.test(formData.email)) nextErrors.email = 'Некорректный адрес электронной почты';
    if (!formData.password) nextErrors.password = 'Пароль обязателен';
    else if (formData.password.length < 6) nextErrors.password = 'Пароль должен содержать не менее 6 символов';

    if (!isLogin) {
      const username = formData.username.trim();
      if (!username) nextErrors.username = 'Имя пользователя обязательно';
      else if (/[A-Z]/.test(username)) nextErrors.username = 'Заглавные буквы недопустимы';
      else if (!/^[a-z0-9_.@-]+$/.test(username)) nextErrors.username = 'Используйте строчные латинские буквы, цифры и символы _ - . @';
      if (!formData.firstName.trim()) nextErrors.firstName = 'Имя обязательно';
      if (!formData.lastName.trim()) nextErrors.lastName = 'Фамилия обязательна';
      if (!formData.confirmPassword) nextErrors.confirmPassword = 'Подтвердите пароль';
      else if (formData.password !== formData.confirmPassword) nextErrors.confirmPassword = 'Пароли не совпадают';
    }

    setErrors(nextErrors);
    return Object.keys(nextErrors).length === 0;
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (!validateForm()) return;

    setSubmitting(true);
    try {
      const endpoint = `${API_BASE_URL}${isLogin ? '/login' : '/register'}`;
      const payload = isLogin
        ? { email: formData.email.trim(), password: formData.password }
        : {
            first_name: formData.firstName.trim(), last_name: formData.lastName.trim(),
            username: formData.username.trim(), email: formData.email.trim(), password: formData.password,
          };
      const response = await fetch(endpoint, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
      });

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}));
        if (response.status === 401 && isLogin) throw new Error('Неверный email или пароль. Попробуйте снова.');
        let errorMessage = '';
        if (typeof errorData.reason === 'string' && errorData.reason.trim()) {
          errorMessage = errorData.detail ? `${errorData.detail}: ${errorData.reason}` : errorData.reason;
        } else if (errorData.detail) {
          errorMessage = Array.isArray(errorData.detail)
            ? errorData.detail.map((item) => item.msg || item.message || JSON.stringify(item)).join(', ')
            : errorData.detail;
        } else if (errorData.message) errorMessage = errorData.message;
        else errorMessage = `Ошибка HTTP. Статус: ${response.status}`;
        throw new Error(errorMessage);
      }

      const data = await response.json();
      if (isLogin) {
        const token = data.access_token || data.token;
        const user = data.user || { email: formData.email };
        if (!token) throw new Error('Сервер не вернул токен авторизации');
        setToken(token, user);
        navigate(getDefaultRouteForRole(user?.role), { replace: true });
      } else {
        setErrors({ success: 'Аккаунт создан. Теперь можно войти.' });
        redirectTimerRef.current = window.setTimeout(() => {
          setIsLogin(true);
          setFormData((current) => ({ ...current, password: '', confirmPassword: '', firstName: '', lastName: '', username: '' }));
          setErrors({});
        }, 2100);
      }
    } catch (error) {
      console.error('Ошибка авторизации:', error);
      setErrors((current) => ({ ...current, submit: error.message || 'Не удалось выполнить операцию' }));
    } finally {
      setSubmitting(false);
    }
  };

  const toggleMode = () => {
    if (redirectTimerRef.current) {
      window.clearTimeout(redirectTimerRef.current);
      redirectTimerRef.current = null;
    }
    setIsLogin((current) => !current);
    setFormData({ email: '', password: '', confirmPassword: '', firstName: '', lastName: '', username: '' });
    setErrors({});
    setShowPassword(false);
    setShowConfirmPassword(false);
  };

  const fieldClass = (name) => `${styles.input} ${errors[name] ? styles.inputError : ''}`;

  return (
    <main ref={pageRef} className={styles.page}>
      <div className={styles.ambientOrb} aria-hidden="true" />
      <section className={styles.brandPanel} aria-label="О платформе">
        <div className={styles.brandTop}>
          <BrandMark className={styles.brandMark} />
          <span>Геймификация предприятий</span>
        </div>
        <div className={styles.brandContent}>
          <h1>Рост команды становится заметным.</h1>
          <p>Единое пространство для целей, соревнований, обучения и признания результатов.</p>
        </div>
        <p className={styles.brandFooter}>Корпоративная платформа развития</p>
      </section>

      <section className={styles.formPanel} aria-label={isLogin ? 'Вход в систему' : 'Регистрация'}>
        <button type="button" className={styles.themeButton} onClick={toggleTheme} aria-label={theme === 'dark' ? 'Включить светлую тему' : 'Включить тёмную тему'}>
          {theme === 'dark' ? <SunIcon size={18} /> : <MoonIcon size={18} />}
        </button>

        <div className={`${styles.formShell} ${!isLogin ? styles.formShellWide : ''}`}>
          <header className={styles.formHeader}>
            <h2>{isLogin ? 'С возвращением' : 'Создайте аккаунт'}</h2>
            <p>{isLogin ? 'Войдите, чтобы продолжить работу.' : 'Заполните данные для доступа к платформе.'}</p>
          </header>

          <form onSubmit={handleSubmit} noValidate>
            {!isLogin && (
              <div className={styles.nameGrid}>
                <div className={styles.field}>
                  <label htmlFor="firstName">Имя</label>
                  <input id="firstName" name="firstName" value={formData.firstName} onChange={handleInputChange} className={fieldClass('firstName')} placeholder="Иван" autoComplete="given-name" aria-invalid={Boolean(errors.firstName)} />
                  {errors.firstName && <span className={styles.fieldError}>{errors.firstName}</span>}
                </div>
                <div className={styles.field}>
                  <label htmlFor="lastName">Фамилия</label>
                  <input id="lastName" name="lastName" value={formData.lastName} onChange={handleInputChange} className={fieldClass('lastName')} placeholder="Петров" autoComplete="family-name" aria-invalid={Boolean(errors.lastName)} />
                  {errors.lastName && <span className={styles.fieldError}>{errors.lastName}</span>}
                </div>
              </div>
            )}

            {!isLogin && (
              <div className={styles.field}>
                <label htmlFor="username">Имя пользователя</label>
                <input id="username" name="username" value={formData.username} onChange={handleInputChange} className={fieldClass('username')} placeholder="ivan.petrov" autoComplete="username" aria-invalid={Boolean(errors.username)} />
                {errors.username ? <span className={styles.fieldError}>{errors.username}</span> : <small>Строчные латинские буквы, цифры и символы _ - . @</small>}
              </div>
            )}

            <div className={styles.field}>
              <label htmlFor="email">Электронная почта</label>
              <input id="email" type="email" name="email" value={formData.email} onChange={handleInputChange} className={fieldClass('email')} placeholder="name@company.ru" autoComplete="email" aria-invalid={Boolean(errors.email)} />
              {errors.email && <span className={styles.fieldError}>{errors.email}</span>}
            </div>

            <div className={styles.field}>
              <label htmlFor="password">Пароль</label>
              <div className={styles.passwordField}>
                <input id="password" type={showPassword ? 'text' : 'password'} name="password" value={formData.password} onChange={handleInputChange} className={fieldClass('password')} placeholder="Не менее 6 символов" autoComplete={isLogin ? 'current-password' : 'new-password'} aria-invalid={Boolean(errors.password)} />
                <button type="button" onClick={() => setShowPassword((current) => !current)} aria-label={showPassword ? 'Скрыть пароль' : 'Показать пароль'}><EyeIcon hidden={showPassword} /></button>
              </div>
              {errors.password && <span className={styles.fieldError}>{errors.password}</span>}
            </div>

            {!isLogin && (
              <div className={styles.field}>
                <label htmlFor="confirmPassword">Подтверждение пароля</label>
                <div className={styles.passwordField}>
                  <input id="confirmPassword" type={showConfirmPassword ? 'text' : 'password'} name="confirmPassword" value={formData.confirmPassword} onChange={handleInputChange} className={fieldClass('confirmPassword')} placeholder="Введите пароль ещё раз" autoComplete="new-password" aria-invalid={Boolean(errors.confirmPassword)} />
                  <button type="button" onClick={() => setShowConfirmPassword((current) => !current)} aria-label={showConfirmPassword ? 'Скрыть пароль' : 'Показать пароль'}><EyeIcon hidden={showConfirmPassword} /></button>
                </div>
                {errors.confirmPassword && <span className={styles.fieldError}>{errors.confirmPassword}</span>}
              </div>
            )}

            {errors.success && <div className={`${styles.notice} ${styles.success}`} role="status"><CheckIcon size={17} />{errors.success}</div>}
            {errors.submit && <div className={`${styles.notice} ${styles.error}`} role="alert">{errors.submit}</div>}

            <button type="submit" className={styles.submitButton} disabled={submitting}>
              {submitting ? <><span className={styles.spinner} />Подождите</> : isLogin ? 'Войти в систему' : 'Создать аккаунт'}
            </button>
          </form>

          <p className={styles.modeSwitch}>
            {isLogin ? 'Нет аккаунта?' : 'Уже есть аккаунт?'}
            <button type="button" onClick={toggleMode}>{isLogin ? 'Зарегистрироваться' : 'Войти'}</button>
          </p>
        </div>
      </section>
    </main>
  );
};

export default AuthPage;
