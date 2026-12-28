import { useCallback, useEffect, useRef, useState } from 'react';

const SPEECH_ERROR_MESSAGES = {
  'not-allowed': 'Доступ к микрофону запрещён. Разрешите микрофон в настройках браузера.',
  'service-not-allowed': 'Сервис распознавания речи недоступен в текущем браузере.',
  'audio-capture': 'Микрофон не найден. Проверьте подключение аудиоустройства.',
  'network': 'Ошибка сети при распознавании речи. Проверьте подключение к интернету.',
  'no-speech': 'Речь не распознана. Попробуйте говорить ближе к микрофону.',
};

export function mergeSpeechText(prefix, finalPart, interimPart) {
  const parts = [prefix, finalPart, interimPart]
    .map((part) => (part || '').trim())
    .filter(Boolean);
  return parts.join(' ');
}

export function isSpeechRecognitionSupported() {
  if (typeof window === 'undefined') return false;
  return Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
}

/**
 * Потоковый голосовой ввод через Web Speech API (ru-RU).
 * Текст печатается в реальном времени прямо в поле ввода; отправка остаётся за пользователем.
 */
export function useSpeechRecognition({ onTranscript, onError, lang = 'ru-RU' }) {
  const [isSupported] = useState(() => isSpeechRecognitionSupported());
  const [isListening, setIsListening] = useState(false);
  const [interimText, setInterimText] = useState('');

  const recognitionRef = useRef(null);
  const prefixRef = useRef('');
  const finalRef = useRef('');
  const manualStopRef = useRef(false);
  const onTranscriptRef = useRef(onTranscript);
  const onErrorRef = useRef(onError);

  useEffect(() => {
    onTranscriptRef.current = onTranscript;
    onErrorRef.current = onError;
  }, [onTranscript, onError]);

  const stop = useCallback(() => {
    manualStopRef.current = true;
    setIsListening(false);
    setInterimText('');
    try {
      recognitionRef.current?.stop();
    } catch {
      // Игнорируем повторную остановку уже завершённой сессии.
    }
  }, []);

  const start = useCallback((existingText = '') => {
    if (!isSpeechRecognitionSupported()) {
      onErrorRef.current?.('Голосовой ввод поддерживается в Chrome, Edge, Яндекс.Браузере и Safari.');
      return false;
    }

    const SpeechCtor = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (recognitionRef.current) {
      try {
        recognitionRef.current.abort();
      } catch {
        // ignore
      }
    }

    const recognition = new SpeechCtor();
    recognition.lang = lang;
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;

    prefixRef.current = (existingText || '').trim();
    finalRef.current = '';
    manualStopRef.current = false;

    recognition.onstart = () => {
      setIsListening(true);
      setInterimText('');
    };

    recognition.onresult = (event) => {
      let committed = finalRef.current;
      let interim = '';

      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const transcript = event.results[i][0]?.transcript || '';
        if (event.results[i].isFinal) {
          committed = committed ? `${committed} ${transcript.trim()}` : transcript.trim();
        } else {
          interim += transcript;
        }
      }

      finalRef.current = committed;
      setInterimText(interim.trim());
      onTranscriptRef.current?.(mergeSpeechText(prefixRef.current, committed, interim));
    };

    recognition.onerror = (event) => {
      if (event.error === 'aborted' && manualStopRef.current) return;
      const friendly = SPEECH_ERROR_MESSAGES[event.error] || `Ошибка голосового ввода (${event.error}).`;
      onErrorRef.current?.(friendly);
      setIsListening(false);
      setInterimText('');
    };

    recognition.onend = () => {
      setIsListening(false);
      setInterimText('');
      recognitionRef.current = null;
    };

    recognitionRef.current = recognition;
    try {
      recognition.start();
      return true;
    } catch {
      setIsListening(false);
      onErrorRef.current?.('Не удалось запустить распознавание речи.');
      return false;
    }
  }, [lang]);

  useEffect(() => () => {
    manualStopRef.current = true;
    try {
      recognitionRef.current?.abort();
    } catch {
      // ignore
    }
  }, []);

  return {
    isSupported,
    isListening,
    interimText,
    start,
    stop,
  };
}
