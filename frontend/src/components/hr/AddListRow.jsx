import React, { useEffect } from 'react';
import { PlusIcon } from '../DashboardIcons.jsx';
import styles from '../../styles/HrWorkspace.module.css';

export default function AddListRow({ label, onAdd, shortcutEnabled }) {
  useEffect(() => {
    if (!shortcutEnabled) return undefined;

    const handleCreateShortcut = (event) => {
      if (
        event.defaultPrevented || event.repeat || event.isComposing || event.code !== 'Space' ||
        !event.ctrlKey || event.altKey || event.metaKey || event.shiftKey ||
        event.target?.closest?.('input, textarea, select, [contenteditable]')
      ) return;

      event.preventDefault();
      onAdd();
    };

    window.addEventListener('keydown', handleCreateShortcut);
    return () => window.removeEventListener('keydown', handleCreateShortcut);
  }, [onAdd, shortcutEnabled]);

  return (
    <button
      type="button"
      className={styles.staffingAddRow}
      onClick={onAdd}
      aria-keyshortcuts="Control+Space"
    >
      <span className={styles.staffingRowNumber}><PlusIcon size={15} /></span>
      <span>{label}</span>
      <span className={styles.staffingAddShortcut} aria-hidden="true">
        <kbd>Ctrl</kbd> + <kbd>Пробел</kbd>
      </span>
    </button>
  );
}
