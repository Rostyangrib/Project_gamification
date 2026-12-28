import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { useGSAP } from '@gsap/react';
import gsap from 'gsap';
import toast from 'react-hot-toast';
import { useApi } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';
import {
  AssistantIcon,
  CheckIcon,
  CloseIcon,
  MenuIcon,
  MicIcon,
  PinIcon,
  PlusIcon,
  TrashIcon,
} from '../components/DashboardIcons.jsx';
import { useSpeechRecognition } from '../hooks/useSpeechRecognition.js';
import styles from '../styles/VoiceAgentPage.module.css';

const MAX_MESSAGE_LENGTH = 4000;

const timeFormatter = new Intl.DateTimeFormat('ru-RU', { hour: '2-digit', minute: '2-digit' });
const dateFormatter = new Intl.DateTimeFormat('ru-RU', { day: '2-digit', month: '2-digit' });

function formatTime(value) {
  if (!value) return '';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : timeFormatter.format(date);
}

function formatChatDate(value) {
  if (!value) return '';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : dateFormatter.format(date);
}

function SendIcon() {
  return (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="m3 11 18-8-8 18-2-8-8-2Z" />
      <path d="m11 13 4-4" />
    </svg>
  );
}

function ArrowUpRightIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M7 17 17 7M7 7h10v10" />
    </svg>
  );
}

function MessageTable({ rows }) {
  if (!Array.isArray(rows) || rows.length === 0) return null;
  const columns = Object.keys(rows[0] || {});
  if (columns.length === 0) return null;

  return (
    <div className={styles.tableWrap}>
      <table className={styles.table}>
        <thead>
          <tr>
            {columns.map((col) => <th key={col}>{col}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, idx) => (
            <tr key={idx}>
              {columns.map((col) => <td key={col}>{String(row[col] ?? '—')}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function VoiceAgentPage() {
  const api = useApi();
  const { user } = useAuth();
  const pageRef = useRef(null);
  const messagesEndRef = useRef(null);
  const inputRef = useRef(null);

  const [chats, setChats] = useState([]);
  const [maxChats, setMaxChats] = useState(20);
  const [activeChatId, setActiveChatId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [pendingAction, setPendingAction] = useState(null);
  const [suggestions, setSuggestions] = useState([]);
  const [input, setInput] = useState('');
  const [loadingChats, setLoadingChats] = useState(true);
  const [loadingChat, setLoadingChat] = useState(false);
  const [isSending, setIsSending] = useState(false);
  const [mobileHistoryOpen, setMobileHistoryOpen] = useState(false);

  const { isSupported: speechSupported, isListening, start: startSpeech, stop: stopSpeech } = useSpeechRecognition({
    onTranscript: (liveText) => {
      setInput(liveText.slice(0, MAX_MESSAGE_LENGTH));
    },
    onError: (msg) => {
      toast.error(msg);
    },
  });

  useGSAP(() => {
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduceMotion) return;
    gsap.from(`.${styles.header}`, { y: -10, opacity: 0, duration: 0.4, ease: 'power3.out' });
    gsap.from([`.${styles.historyPanel}`, `.${styles.chatPanel}`], {
      y: 12,
      opacity: 0,
      duration: 0.48,
      stagger: 0.07,
      ease: 'power3.out',
      delay: 0.06,
    });
  }, { scope: pageRef });

  const loadSuggestions = useCallback(async () => {
    try {
      const data = await api.get('/api/voice-agent/suggestions?limit=3');
      setSuggestions(Array.isArray(data) ? data.slice(0, 3) : []);
    } catch {
      setSuggestions([]);
    }
  }, [api]);

  const loadChatDetail = useCallback(async (chatId) => {
    if (!chatId) {
      setMessages([]);
      setPendingAction(null);
      return;
    }
    setLoadingChat(true);
    try {
      const detail = await api.get(`/api/voice-agent/chats/${chatId}`);
      setMessages(detail.messages || []);
      setPendingAction(detail.pending_action || null);
      setActiveChatId(detail.id);
    } catch (err) {
      toast.error(err.message || 'Не удалось загрузить историю чата');
    } finally {
      setLoadingChat(false);
    }
  }, [api]);

  const loadChats = useCallback(async (preferredChatId = null) => {
    setLoadingChats(true);
    try {
      const data = await api.get('/api/voice-agent/chats');
      const list = Array.isArray(data?.chats) ? data.chats : [];
      setChats(list);
      if (data?.max_chats) setMaxChats(data.max_chats);

      const targetId = preferredChatId && list.some((c) => c.id === preferredChatId)
        ? preferredChatId
        : list[0]?.id ?? null;

      if (targetId) {
        setActiveChatId(targetId);
        await loadChatDetail(targetId);
      } else {
        setActiveChatId(null);
        setMessages([]);
        setPendingAction(null);
      }
    } catch (err) {
      toast.error(err.message || 'Не удалось загрузить список чатов');
    } finally {
      setLoadingChats(false);
    }
  }, [api, loadChatDetail]);

  useEffect(() => {
    void loadChats();
    void loadSuggestions();
  }, [loadChats, loadSuggestions]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isSending, pendingAction]);

  const handleCreateChat = async () => {
    if (isListening) stopSpeech();
    try {
      const created = await api.post('/api/voice-agent/chats', {});
      const summary = {
        id: created.id,
        title: created.title,
        is_pinned: created.is_pinned,
        has_pending_action: false,
        created_at: created.created_at,
        updated_at: created.updated_at,
      };
      setChats((prev) => {
        const pinned = prev.filter((c) => c.is_pinned);
        const unpinned = prev.filter((c) => !c.is_pinned);
        const nextUnpinned = [summary, ...unpinned];
        const allowedUnpinned = Math.max(0, maxChats - pinned.length);
        return [...pinned, ...nextUnpinned.slice(0, allowedUnpinned)];
      });
      setActiveChatId(created.id);
      setMessages([]);
      setPendingAction(null);
      setMobileHistoryOpen(false);
      void loadSuggestions();
      requestAnimationFrame(() => inputRef.current?.focus());
    } catch (err) {
      toast.error(err.message || 'Не удалось создать чат');
    }
  };

  const handleSelectChat = (chatId) => {
    if (isListening) stopSpeech();
    setMobileHistoryOpen(false);
    if (chatId === activeChatId) return;
    void loadChatDetail(chatId);
  };

  const handleTogglePin = async (event, chat) => {
    event.stopPropagation();
    try {
      const updated = await api.patch(`/api/voice-agent/chats/${chat.id}`, {
        is_pinned: !chat.is_pinned,
      });
      setChats((prev) => {
        const next = prev.map((item) => (item.id === updated.id ? updated : item));
        return next.sort((a, b) => {
          if (a.is_pinned !== b.is_pinned) return a.is_pinned ? -1 : 1;
          return new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime();
        });
      });
      toast.success(updated.is_pinned ? 'Чат закреплён' : 'Чат откреплён');
    } catch (err) {
      toast.error(err.message || 'Не удалось обновить закрепление');
    }
  };

  const handleDeleteChat = async (event, chat) => {
    event.stopPropagation();
    try {
      await api.delete(`/api/voice-agent/chats/${chat.id}`);
      const remaining = chats.filter((item) => item.id !== chat.id);
      setChats(remaining);
      if (activeChatId === chat.id) {
        const nextId = remaining[0]?.id ?? null;
        setActiveChatId(nextId);
        if (nextId) {
          await loadChatDetail(nextId);
        } else {
          setMessages([]);
          setPendingAction(null);
        }
      }
      toast.success('Чат удалён');
    } catch (err) {
      toast.error(err.message || 'Не удалось удалить чат');
    }
  };

  const sendText = async (rawText) => {
    const clean = (rawText || '').trim();
    if (!clean || isSending) return;
    if (isListening) stopSpeech();

    setIsSending(true);
    try {
      let chatId = activeChatId;
      if (!chatId) {
        const created = await api.post('/api/voice-agent/chats', {});
        chatId = created.id;
        setActiveChatId(chatId);
        setChats((prev) => {
          const pinned = prev.filter((c) => c.is_pinned);
          const unpinned = prev.filter((c) => !c.is_pinned);
          const summary = {
            id: created.id,
            title: created.title,
            is_pinned: false,
            has_pending_action: false,
            created_at: created.created_at,
            updated_at: created.updated_at,
          };
          return [...pinned, summary, ...unpinned].slice(0, maxChats);
        });
      }

      setInput('');
      const response = await api.post(`/api/voice-agent/chats/${chatId}/messages`, {
        content: clean,
      });

      setMessages((prev) => [...prev, response.user_message, response.assistant_message]);
      setPendingAction(response.pending_action || null);
      setChats((prev) => {
        const exists = prev.some((c) => c.id === response.chat.id);
        const updated = exists
          ? prev.map((c) => (c.id === response.chat.id ? response.chat : c))
          : [response.chat, ...prev];
        return [...updated].sort((a, b) => {
          if (a.is_pinned !== b.is_pinned) return a.is_pinned ? -1 : 1;
          return new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime();
        });
      });
      void loadSuggestions();
    } catch (err) {
      setInput(clean);
      toast.error(err.message || 'Не удалось отправить запрос агенту');
    } finally {
      setIsSending(false);
    }
  };

  const handleSubmit = (event) => {
    event.preventDefault();
    void sendText(input);
  };

  const handleKeyDown = (event) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      void sendText(input);
    }
  };

  const handleMicToggle = () => {
    if (isListening) {
      stopSpeech();
      requestAnimationFrame(() => inputRef.current?.focus());
    } else {
      startSpeech(input);
    }
  };

  const handleConfirmPending = async (action) => {
    if (!activeChatId || isSending) return;
    setIsSending(true);
    try {
      const response = await api.post(`/api/voice-agent/chats/${activeChatId}/confirm`, {
        action,
        idempotency_key: pendingAction?.idempotency_key || undefined,
      });
      setMessages((prev) => [...prev, response.assistant_message]);
      setPendingAction(response.pending_action || null);
      setChats((prev) => prev.map((c) => (c.id === response.chat.id ? response.chat : c)));
    } catch (err) {
      toast.error(err.message || 'Не удалось выполнить подтверждение');
    } finally {
      setIsSending(false);
    }
  };

  const activeChat = useMemo(
    () => chats.find((item) => item.id === activeChatId) || null,
    [chats, activeChatId],
  );

  if (!user) return null;

  return (
    <main ref={pageRef} className={styles.page}>
      <header className={styles.header}>
        <div className={styles.headerTitle}>
          <button
            type="button"
            className={styles.mobileHistoryBtn}
            onClick={() => setMobileHistoryOpen((open) => !open)}
            aria-label="Показать историю чатов"
          >
            <MenuIcon size={20} />
          </button>
          <div>
            <h1 className="platform-page-title">Голосовой агент</h1>
            <p className={styles.subtitle}>
              Диктуйте или пишите команды — агент определит намерение, уточнит параметры и вернёт ссылки на изменённые разделы.
            </p>
          </div>
        </div>
        <div className={styles.headerActions}>
          <button type="button" className={styles.newChatButton} onClick={handleCreateChat} disabled={isSending}>
            <PlusIcon size={17} />
            <span>Новый чат</span>
          </button>
        </div>
      </header>

      <div className={styles.workspace}>
        <aside
          className={`${styles.historyPanel} ${mobileHistoryOpen ? styles.historyPanelOpen : ''}`}
          aria-label="История чатов"
        >
          <div className={styles.panelHeading}>
            <div className={styles.historyHeaderRow}>
              <h2>История чатов</h2>
              <span className={styles.chatCounter}>{chats.length} / {maxChats}</span>
            </div>
            <p>Закреплённые чаты сохраняются при достижении лимита.</p>
          </div>

          <div className={styles.chatList}>
            {loadingChats ? (
              <div className={styles.historyEmpty}><span className={styles.spinner} /></div>
            ) : chats.length === 0 ? (
              <div className={styles.historyEmpty}>
                <p>История пока пуста. Отправьте первый запрос или создайте чат.</p>
              </div>
            ) : (
              chats.map((chat) => {
                const isActive = chat.id === activeChatId;
                return (
                  <div
                    key={chat.id}
                    className={`${styles.chatItem} ${isActive ? styles.chatItemActive : ''}`}
                    role="button"
                    tabIndex={0}
                    onClick={() => handleSelectChat(chat.id)}
                    onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); handleSelectChat(chat.id); } }}
                  >
                    <div className={styles.chatItemBody}>
                      <div className={styles.chatItemTitleRow}>
                        {chat.is_pinned && <span className={styles.pinBadge} title="Закреплён"><PinIcon size={13} /></span>}
                        <span className={styles.chatItemTitle}>{chat.title}</span>
                      </div>
                      <span className={styles.chatItemMeta}>{formatChatDate(chat.updated_at)}</span>
                    </div>
                    <div className={styles.chatItemActions}>
                      <button
                        type="button"
                        className={`${styles.chatActionBtn} ${chat.is_pinned ? styles.chatActionBtnPinned : ''}`}
                        onClick={(e) => handleTogglePin(e, chat)}
                        aria-label={chat.is_pinned ? 'Открепить чат' : 'Закрепить чат'}
                        title={chat.is_pinned ? 'Открепить' : 'Закрепить'}
                      >
                        <PinIcon size={14} />
                      </button>
                      <button
                        type="button"
                        className={`${styles.chatActionBtn} ${styles.chatActionBtnDanger}`}
                        onClick={(e) => handleDeleteChat(e, chat)}
                        aria-label="Удалить чат"
                        title="Удалить"
                      >
                        <TrashIcon size={14} />
                      </button>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </aside>

        <section className={styles.chatPanel} aria-label="Диалог с агентом">
          <div className={styles.panelHeading}>
            <h2>{activeChat?.title || 'Новый чат'}</h2>
            <p>
              {isListening
                ? 'Идёт запись речи — текст печатается в поле ввода. Проверьте и отправьте.'
                : 'Нажмите на микрофон для диктовки или введите команду вручную.'}
            </p>
          </div>

          <div className={styles.messages} aria-live="polite">
            {loadingChat ? (
              <div className={styles.emptyState}>
                <span className={styles.spinner} />
                <strong>Загружаем переписку…</strong>
              </div>
            ) : messages.length === 0 ? (
              <div className={styles.emptyState}>
                <div className={styles.emptyIcon}><AssistantIcon size={28} /></div>
                <strong>Чем помочь сегодня?</strong>
                <p>Выберите один из предложенных запросов или продиктуйте команду через микрофон.</p>
                {suggestions.length > 0 && (
                  <div className={styles.suggestionsGrid}>
                    {suggestions.map((item, idx) => (
                      <button
                        key={`${item.text}-${idx}`}
                        type="button"
                        className={styles.suggestionCard}
                        onClick={() => void sendText(item.text)}
                        disabled={isSending}
                      >
                        <span className={styles.suggestionBadge}>
                          {item.source === 'history' ? 'Недавний запрос' : 'Быстрое действие'}
                        </span>
                        <span className={styles.suggestionText}>{item.text}</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              messages.map((message) => (
                <article
                  key={message.id}
                  className={`${styles.messageRow} ${message.role === 'user' ? styles.userRow : ''}`}
                >
                  {message.role !== 'user' && (
                    <span className={styles.botAvatar}><AssistantIcon size={19} /></span>
                  )}
                  <div className={styles.messageBody}>
                    <div className={styles.messageBubble}>
                      <span className={styles.messageText}>{message.content}</span>

                      {message.payload?.table && (
                        <MessageTable rows={message.payload.table} />
                      )}

                      {Array.isArray(message.links) && message.links.length > 0 && (
                        <div className={styles.linksRow}>
                          {message.links.map((link, idx) => (
                            <Link key={`${link.to}-${idx}`} to={link.to} className={styles.resultLink}>
                              <span>{link.label}</span>
                              <ArrowUpRightIcon />
                            </Link>
                          ))}
                        </div>
                      )}

                      <div className={styles.messageFooter}>
                        {message.role !== 'user' && message.intent && (
                          <span className={styles.intentTag}>{message.intent}</span>
                        )}
                        <time>{formatTime(message.created_at)}</time>
                      </div>
                    </div>
                    {message.role !== 'user' && Array.isArray(message.payload?.follow_up_suggestions) && message.payload.follow_up_suggestions.length > 0 && (
                      <div className={styles.followUpRow} aria-label="Предлагаемые следующие запросы">
                        {message.payload.follow_up_suggestions.slice(0, 3).map((promptText, idx) => (
                          <button
                            key={`${message.id}-next-${idx}`}
                            type="button"
                            className={styles.followUpChip}
                            onClick={() => void sendText(promptText)}
                            disabled={isSending}
                          >
                            {promptText}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                </article>
              ))
            )}

            {pendingAction && !isSending && (
              <div className={styles.confirmCard} role="region" aria-label="Подтверждение действия">
                <div className={styles.confirmHeader}>
                  <strong>{pendingAction.title || 'Требуется подтверждение'}</strong>
                  <span>{pendingAction.summary}</span>
                </div>
                <div className={styles.confirmActions}>
                  <button
                    type="button"
                    className={styles.confirmApproveBtn}
                    onClick={() => void handleConfirmPending('confirm')}
                  >
                    <CheckIcon size={16} />
                    <span>Подтвердить</span>
                  </button>
                  <button
                    type="button"
                    className={styles.confirmCancelBtn}
                    onClick={() => void handleConfirmPending('cancel')}
                  >
                    <CloseIcon size={16} />
                    <span>Отменить</span>
                  </button>
                </div>
              </div>
            )}

            {isSending && (
              <article className={styles.messageRow}>
                <span className={styles.botAvatar}><AssistantIcon size={19} /></span>
                <div className={styles.messageBody}>
                  <div className={`${styles.messageBubble} ${styles.processing}`}>
                    <span className={styles.typingDots}><i /><i /><i /></span>
                    <span>Агент обрабатывает запрос…</span>
                  </div>
                </div>
              </article>
            )}
            <div ref={messagesEndRef} />
          </div>

          <form className={`${styles.composer} ${isListening ? styles.composerRecording : ''}`} onSubmit={handleSubmit}>
            <textarea
              ref={inputRef}
              value={input}
              onChange={(event) => setInput(event.target.value.slice(0, MAX_MESSAGE_LENGTH))}
              onKeyDown={handleKeyDown}
              placeholder={isListening ? 'Слушаю… говорите, текст печатается сюда' : 'Введите запрос или нажмите на микрофон для голосового ввода…'}
              disabled={isSending}
              rows={3}
              aria-label="Запрос агенту"
            />
            <div className={styles.composerBar}>
              <div className={styles.composerStatus}>
                {isListening ? (
                  <span className={styles.recordingIndicator}>
                    <i />
                    Слушаю (ru-RU) — отредактируйте и нажмите «Отправить»
                  </span>
                ) : (
                  <span>{input.length} / {MAX_MESSAGE_LENGTH}</span>
                )}
              </div>
              <div className={styles.composerButtons}>
                <button
                  type="button"
                  className={`${styles.micButton} ${isListening ? styles.micButtonActive : ''}`}
                  onClick={handleMicToggle}
                  disabled={isSending}
                  aria-label={isListening ? 'Остановить голосовой ввод' : 'Включить голосовой ввод'}
                  aria-pressed={isListening}
                  title={speechSupported ? (isListening ? 'Остановить диктовку' : 'Диктовать голосом') : 'Голосовой ввод недоступен в этом браузере'}
                >
                  <MicIcon size={18} />
                  <span>{isListening ? 'Стоп' : 'Голос'}</span>
                </button>
                <button
                  type="submit"
                  className={styles.sendButton}
                  disabled={!input.trim() || isSending}
                >
                  <SendIcon />
                  <span>Отправить</span>
                </button>
              </div>
            </div>
          </form>
        </section>
      </div>
    </main>
  );
}
