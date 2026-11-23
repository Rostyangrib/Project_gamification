import React, { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext.jsx';
import { useTheme } from '../context/ThemeContext.jsx';
import {
  AssistantIcon, BrandMark, ChartIcon, CloseIcon, HomeIcon, LeaderboardIcon,
  LogOutIcon, MenuIcon, MoonIcon, SettingsIcon, SunIcon, TrophyIcon,
} from './DashboardIcons.jsx';
import styles from '../styles/Sidebar.module.css';

const roleLabels = { user: 'Сотрудник', manager: 'Менеджер', admin: 'Администратор', guest: 'Гость' };

const isRouteActive = (pathname, target) => (
  target === '/' ? pathname === target : pathname === target || pathname.startsWith(`${target}/`)
);

function AppSidebar({ mobile = false, onClose, closeButtonRef }) {
  const { logout, user } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const location = useLocation();
  const navigate = useNavigate();
  const isManagement = user?.role === 'manager' || user?.role === 'admin';
  const navItems = isManagement
    ? [
        { to: '/manager', label: 'Соревнования', icon: TrophyIcon },
        { to: '/leaderboards', label: 'Список лидеров', icon: LeaderboardIcon },
        { to: '/statistics', label: 'Статистика', icon: ChartIcon },
        { to: '/assistant', label: 'MCP-ассистент', icon: AssistantIcon },
        ...(user?.role === 'admin' ? [{ to: '/admin', label: 'Администрирование', icon: SettingsIcon }] : []),
      ]
    : [
        { to: '/', label: 'Главная', icon: HomeIcon },
        { to: '/leaderboards', label: 'Список лидеров', icon: TrophyIcon },
        { to: '/statistics', label: 'Статистика', icon: ChartIcon },
      ];

  const displayName = [user?.first_name, user?.last_name].filter(Boolean).join(' ')
    || user?.username || 'Пользователь';
  const initials = [user?.first_name, user?.last_name]
    .filter(Boolean).map((part) => part[0]).join('').slice(0, 2).toUpperCase() || 'П';

  const signOut = () => {
    logout();
    onClose?.();
    navigate('/login');
  };

  return (
    <aside className={`${styles.sidebar} ${mobile ? styles.mobileSidebar : ''}`} aria-label="Основная навигация">
      <div className={styles.logoRow}>
        <Link className={styles.brandLink} to={isManagement ? '/manager' : '/'} onClick={onClose} aria-label="На главную">
          <BrandMark className={styles.logo} />
        </Link>
        {mobile && (
          <button ref={closeButtonRef} className={styles.iconButton} type="button" onClick={onClose} aria-label="Закрыть меню">
            <CloseIcon size={21} />
          </button>
        )}
      </div>

      <nav className={styles.navigation} aria-label="Разделы сервиса">
        {navItems.map(({ to, label, icon: NavIcon }) => {
          const active = isRouteActive(location.pathname, to);
          return (
            <Link key={to} to={to} onClick={onClose} className={active ? styles.active : ''} aria-current={active ? 'page' : undefined}>
              <span className={styles.navIcon}><NavIcon size={20} /></span>
              <span>{label}</span>
            </Link>
          );
        })}
      </nav>

      <div className={styles.sidebarFooter}>
        <div className={styles.themeControl}>
          <SunIcon size={18} />
          <button
            type="button"
            className={theme === 'dark' ? styles.toggleOn : ''}
            onClick={toggleTheme}
            aria-label={theme === 'dark' ? 'Включить светлую тему' : 'Включить тёмную тему'}
            aria-pressed={theme === 'dark'}
          ><span /></button>
          <MoonIcon size={18} />
        </div>

        <button
          type="button"
          className={`${styles.profile} ${isRouteActive(location.pathname, '/profile') ? styles.profileActive : ''}`}
          onClick={() => { onClose?.(); navigate('/profile'); }}
          aria-current={isRouteActive(location.pathname, '/profile') ? 'page' : undefined}
        >
          <span className={styles.avatar} aria-hidden="true">{initials}</span>
          <span className={styles.profileCopy}>
            <strong>{displayName}</strong>
            <small>{roleLabels[user?.role] || user?.role || 'Сотрудник'}</small>
          </span>
        </button>

        <button type="button" className={styles.logout} onClick={signOut}>
          <LogOutIcon size={20} /><span>Выйти</span>
        </button>
      </div>
    </aside>
  );
}

function LegacyNavbar() {
  const { isAuthenticated, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const navigate = useNavigate();
  return (
    <nav className={styles.legacyNav} aria-label="Основная навигация">
      <Link to="/">Главная</Link><span />
      <button type="button" onClick={toggleTheme}>{theme === 'dark' ? 'Светлая тема' : 'Тёмная тема'}</button>
      {isAuthenticated
        ? <button type="button" onClick={() => { logout(); navigate('/login'); }}>Выйти</button>
        : <button type="button" onClick={() => navigate('/login')}>Войти</button>}
    </nav>
  );
}

export default function Navbar() {
  const { isAuthenticated, user } = useAuth();
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const menuButtonRef = useRef(null);
  const closeButtonRef = useRef(null);
  const dialogRef = useRef(null);

  useEffect(() => setOpen(false), [location.pathname]);

  useEffect(() => {
    if (!open) return undefined;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    closeButtonRef.current?.focus();

    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        setOpen(false);
        return;
      }
      if (event.key !== 'Tab') return;
      const focusable = dialogRef.current?.querySelectorAll('a[href], button:not([disabled])');
      if (!focusable?.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };

    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener('keydown', handleKeyDown);
      menuButtonRef.current?.focus();
    };
  }, [open]);

  if (location.pathname === '/login') return null;
  if (!isAuthenticated) return <LegacyNavbar />;

  return (
    <>
      <div className={styles.desktop}><AppSidebar /></div>
      <header className={styles.mobileHeader}>
        <Link to={user?.role === 'manager' || user?.role === 'admin' ? '/manager' : '/'} aria-label="На главную">
          <BrandMark className={styles.mobileLogo} />
        </Link>
        <button ref={menuButtonRef} className={styles.iconButton} type="button" onClick={() => setOpen(true)} aria-label="Открыть меню" aria-expanded={open} aria-controls="mobile-navigation">
          <MenuIcon size={22} />
        </button>
      </header>
      {open && (
        <div className={styles.backdrop} onMouseDown={(event) => { if (event.target === event.currentTarget) setOpen(false); }}>
          <div id="mobile-navigation" ref={dialogRef} className={styles.drawer} role="dialog" aria-modal="true" aria-label="Меню">
            <AppSidebar mobile onClose={() => setOpen(false)} closeButtonRef={closeButtonRef} />
          </div>
        </div>
      )}
    </>
  );
}
