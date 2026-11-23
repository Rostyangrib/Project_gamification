# run_full_browser_test.py
import os
import sys
import time
import json
import traceback
from datetime import datetime, timedelta
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager

BASE_URL = "http://localhost:8000"
SCREENSHOT_DIR = os.path.join(os.getcwd(), "test_screenshots")
os.makedirs(SCREENSHOT_DIR, exist_ok=True)

REPORT = {
    "started_at": datetime.now().isoformat(),
    "completed_at": None,
    "total_tests": 0,
    "passed_count": 0,
    "failed_count": 0,
    "bugs": [],
    "ux_observations": [],
    "console_errors": [],
    "network_errors": [],
    "test_steps": []
}

def take_screenshot(driver, name):
    filepath = os.path.join(SCREENSHOT_DIR, f"{name}_{int(time.time())}.png")
    try:
        driver.save_screenshot(filepath)
        return filepath
    except Exception as e:
        return None

def log_bug(category, title, expected, actual, severity="medium", screenshot=None):
    bug = {
        "id": f"BUG-{len(REPORT['bugs']) + 1:03d}",
        "category": category,
        "title": title,
        "expected": expected,
        "actual": actual,
        "severity": severity,
        "screenshot": screenshot,
        "timestamp": datetime.now().isoformat()
    }
    REPORT["bugs"].append(bug)
    print(f"\n[BUG FOUND] ({severity.upper()}) [{category}] {title}")
    print(f"  Expected: {expected}")
    print(f"  Actual:   {actual}\n")

def log_ux(category, title, details):
    ux = {
        "id": f"UX-{len(REPORT['ux_observations']) + 1:03d}",
        "category": category,
        "title": title,
        "details": details
    }
    REPORT["ux_observations"].append(ux)
    print(f"[UX NOTE] [{category}] {title}: {details}")

def collect_browser_logs(driver, context_name):
    try:
        entries = driver.get_log("browser")
        for entry in entries:
            level = entry.get("level", "")
            msg = entry.get("message", "")
            if level in ["SEVERE", "ERROR"]:
                REPORT["console_errors"].append({
                    "context": context_name,
                    "level": level,
                    "message": msg,
                    "timestamp": entry.get("timestamp")
                })
                # Check for network error status codes
                if "status of 4" in msg or "status of 5" in msg:
                    REPORT["network_errors"].append({
                        "context": context_name,
                        "message": msg
                    })
                print(f"  [CONSOLE ERROR in {context_name}]: {msg[:160]}")
    except Exception:
        pass

def wait_for_visible(driver, by, selector, timeout=5):
    return WebDriverWait(driver, timeout).until(EC.visibility_of_element_located((by, selector)))

def wait_for_clickable(driver, by, selector, timeout=5):
    return WebDriverWait(driver, timeout).until(EC.element_to_be_clickable((by, selector)))

def run_tests():
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1920,1080")
    options.binary_location = r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"
    options.set_capability("goog:loggingPrefs", {"browser": "ALL"})

    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=options)
    driver.implicitly_wait(3)

    try:
        # ==========================================================
        # 1. ТЕСТИРОВАНИЕ АВТОРИЗАЦИИ И РЕГИСТРАЦИИ (/login)
        # ==========================================================
        print("\n--- 1. Тестирование /login ---")
        driver.get(f"{BASE_URL}/login")
        time.sleep(1)
        collect_browser_logs(driver, "init_login")

        # 1.1 Тест пустых полей входа
        submit_btn = driver.find_element(By.CSS_SELECTOR, "button[type='submit']")
        submit_btn.click()
        time.sleep(0.5)
        # Проверяем наличие ошибки валидации
        errors = driver.find_elements(By.CSS_SELECTOR, "[class*='fieldError'], [class*='notice']")
        err_texts = [e.text.strip() for e in errors if e.text.strip()]
        if not err_texts:
            log_bug("Auth/Login", "Отсутствие валидации пустых полей входа",
                    "Должно отображаться предупреждение о необходимости заполнить email и пароль",
                    "Никаких ошибок на форме не появилось", "low")

        # 1.2 Некорректный email
        email_inp = driver.find_element(By.ID, "email")
        pass_inp = driver.find_element(By.ID, "password")
        email_inp.clear()
        email_inp.send_keys("invalid-email-format")
        pass_inp.clear()
        pass_inp.send_keys("password123")
        submit_btn.click()
        time.sleep(0.5)
        errors = driver.find_elements(By.CSS_SELECTOR, "[class*='fieldError'], [class*='notice']")
        err_texts = [e.text.strip() for e in errors if e.text.strip()]
        print("Ошибки при некорректном email:", err_texts)

        # 1.3 SQLi / XSS в полях логина
        email_inp.clear()
        email_inp.send_keys("' OR '1'='1' --")
        pass_inp.clear()
        pass_inp.send_keys("<script>alert('xss')</script>")
        submit_btn.click()
        time.sleep(1)
        collect_browser_logs(driver, "sqli_xss_login")
        # Проверяем, что нет unhandled crash
        if "500" in driver.page_source:
            log_bug("Auth/Login", "500 Internal Server Error при SQLi строке в email",
                    "Сервер должен вернуть 400/401/422", "В ответе или странице 500", "high")

        # 1.4 Вход с несуществующим аккаунтом
        email_inp.clear()
        email_inp.send_keys("unregistered_qa_test@test.com")
        pass_inp.clear()
        pass_inp.send_keys("SecretPass123!")
        submit_btn.click()
        time.sleep(1)
        collect_browser_logs(driver, "unregistered_login")
        notices = driver.find_elements(By.CSS_SELECTOR, "[class*='notice']")
        notice_texts = [n.text.strip() for n in notices if n.text.strip()]
        print("Сообщение о неверных данных:", notice_texts)
        if not any("неверн" in t.lower() or "ошиб" in t.lower() for t in notice_texts):
            log_bug("Auth/Login", "Не показана ошибка при вводе неверного email/пароля",
                    "Сообщение 'Неверный email или пароль'", f"Фактически: {notice_texts}", "medium")

        # 1.5 Переключение на регистрацию
        mode_btn = driver.find_element(By.CSS_SELECTOR, "p[class*='modeSwitch'] button")
        mode_btn.click()
        time.sleep(0.5)

        # 1.6 Проверка полей регистрации: граничные случаи
        fname_inp = driver.find_element(By.ID, "firstName")
        lname_inp = driver.find_element(By.ID, "lastName")
        uname_inp = driver.find_element(By.ID, "username")
        cpass_inp = driver.find_element(By.ID, "confirmPassword")
        
        # 1.6.1 Пароль меньше 6 символов
        fname_inp.send_keys("Иван")
        lname_inp.send_keys("Иванов")
        uname_inp.send_keys("ivan123")
        email_inp.clear()
        email_inp.send_keys("ivan@test.com")
        pass_inp.clear()
        pass_inp.send_keys("123")
        cpass_inp.clear()
        cpass_inp.send_keys("123")
        submit_btn.click()
        time.sleep(0.5)
        errors = driver.find_elements(By.CSS_SELECTOR, "[class*='fieldError']")
        err_texts = [e.text.strip() for e in errors if e.text.strip()]
        if not any("6" in t for t in err_texts):
            log_bug("Auth/Register", "Отсутствие валидации минимальной длины пароля (< 6)",
                    "Ошибка о минимальной длине пароля 6 символов", f"Фактически: {err_texts}", "medium")

        # 1.6.2 Недопустимые символы в username (пробелы, спецсимволы, кириллица)
        pass_inp.clear()
        pass_inp.send_keys("ValidPass123!")
        cpass_inp.clear()
        cpass_inp.send_keys("ValidPass123!")
        uname_inp.clear()
        uname_inp.send_keys("кириллица и пробелы!")
        submit_btn.click()
        time.sleep(1)
        collect_browser_logs(driver, "invalid_username_register")
        errors = driver.find_elements(By.CSS_SELECTOR, "[class*='fieldError'], [class*='notice']")
        err_texts = [e.text.strip() for e in errors if e.text.strip()]
        print("Валидация некорректного username:", err_texts)

        # 1.6.3 Успешная регистрация нового пользователя
        test_ts = int(time.time())
        valid_uname = f"qa_user_{test_ts}"
        valid_email = f"qa_user_{test_ts}@example.com"
        uname_inp.clear()
        uname_inp.send_keys(valid_uname)
        email_inp.clear()
        email_inp.send_keys(valid_email)
        pass_inp.clear()
        pass_inp.send_keys("CorrectPass123!")
        cpass_inp.clear()
        cpass_inp.send_keys("CorrectPass123!")
        submit_btn.click()
        time.sleep(2)
        collect_browser_logs(driver, "valid_registration")
        notices = driver.find_elements(By.CSS_SELECTOR, "[class*='notice']")
        print("Результат регистрации:", [n.text.strip() for n in notices if n.text.strip()])

        # 1.6.4 Повторная регистрация с тем же email/username (проверка конфликта 400)
        submit_btn.click()
        time.sleep(1.5)
        collect_browser_logs(driver, "duplicate_registration")
        notices = driver.find_elements(By.CSS_SELECTOR, "[class*='notice']")
        duplicate_errs = [n.text.strip() for n in notices if n.text.strip()]
        print("Результат дублирующей регистрации:", duplicate_errs)
        if not any("уже существует" in t.lower() or "exist" in t.lower() for t in duplicate_errs):
            log_bug("Auth/Register", "Некорректное сообщение при дублирующей регистрации",
                    "Сообщение о том, что пользователь уже существует", f"Фактически: {duplicate_errs}", "medium")

        # 1.7 Вход под администратором
        mode_btn = driver.find_element(By.CSS_SELECTOR, "p[class*='modeSwitch'] button")
        mode_btn.click()
        time.sleep(0.5)
        email_inp = driver.find_element(By.ID, "email")
        pass_inp = driver.find_element(By.ID, "password")
        email_inp.clear()
        email_inp.send_keys("admin@admin.com")
        pass_inp.clear()
        pass_inp.send_keys("Moodle123!")
        submit_btn = driver.find_element(By.CSS_SELECTOR, "button[type='submit']")
        submit_btn.click()
        time.sleep(2)
        collect_browser_logs(driver, "admin_login")
        print("Текущий URL после входа администратора:", driver.current_url)

        # ==========================================================
        # 2. ТЕСТИРОВАНИЕ СТРАНИЦЫ СОРЕВНОВАНИЙ И ЗАДАЧ (/manager)
        # ==========================================================
        print("\n--- 2. Тестирование /manager (Соревнования и Задачи) ---")
        driver.get(f"{BASE_URL}/manager")
        time.sleep(2)
        collect_browser_logs(driver, "open_manager")

        # 2.1 Проверка структуры страницы
        page_title = driver.find_elements(By.CSS_SELECTOR, "h1")
        print("Заголовок страницы:", [t.text for t in page_title])
        
        # 2.2 Проверка фильтров
        filter_pills = driver.find_elements(By.CSS_SELECTOR, "button[class*='filterTab'], button[class*='tabBtn'], nav button")
        print("Найденные кнопки фильтров/вкладок:", [b.text for b in filter_pills if b.text][:8])

        # 2.3 Проверка модального окна "Создать соревнование"
        create_comp_btns = driver.find_elements(By.XPATH, "//button[contains(., 'Создать соревнование') or contains(., 'Новое соревнование') or contains(., 'Добавить')]")
        if not create_comp_btns:
            log_bug("ManagerPage", "Кнопка создания соревнования не найдена", "Кнопка 'Создать соревнование'", "Кнопка отсутствует", "high")
        else:
            create_comp_btns[0].click()
            time.sleep(1)
            collect_browser_logs(driver, "open_create_competition_modal")
            print("Модалка создания соревнования открыта")

            # 2.3.1 Проверка формы: пустая отправка
            dialog = driver.find_element(By.CSS_SELECTOR, "[role='dialog']")
            save_btn = dialog.find_element(By.CSS_SELECTOR, "button[type='submit']")
            save_btn.click()
            time.sleep(0.5)
            # Проверяем toast
            toasts = driver.find_elements(By.CSS_SELECTOR, "[role='status'], [class*='toast'], div[class*='go']")
            toast_texts = [t.text.strip() for t in toasts if t.text.strip()]
            print("Toast при пустом создании соревнования:", toast_texts)
            if not toast_texts:
                log_bug("ManagerPage/Competitions", "Отсутствие ошибки при попытке создать пустое соревнование",
                        "Сообщение 'Заполните название и даты соревнования'", "Нет сообщения", "medium")

            # 2.3.2 Граничный случай: дата окончания РАНЬШЕ даты начала
            title_input = dialog.find_element(By.CSS_SELECTOR, "input[name='title'], input[placeholder*='назван' i], input[type='text']")
            date_inputs = dialog.find_elements(By.CSS_SELECTOR, "input[type='datetime-local']")
            if len(date_inputs) >= 2:
                title_input.clear()
                title_input.send_keys("Некорректные даты")
                # Дата начала: завтра, Дата окончания: вчера
                now = datetime.now()
                start_val = (now + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
                end_val = (now - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
                driver.execute_script("arguments[0].value = arguments[1]; arguments[0].dispatchEvent(new Event('input', {bubbles:true})); arguments[0].dispatchEvent(new Event('change', {bubbles:true}));", date_inputs[0], start_val)
                driver.execute_script("arguments[0].value = arguments[1]; arguments[0].dispatchEvent(new Event('input', {bubbles:true})); arguments[0].dispatchEvent(new Event('change', {bubbles:true}));", date_inputs[1], end_val)
                save_btn.click()
                time.sleep(0.5)
                toasts = driver.find_elements(By.CSS_SELECTOR, "[role='status'], [class*='toast'], div[class*='go']")
                date_errs = [t.text.strip() for t in toasts if t.text.strip()]
                print("Toast при дате окончания раньше начала:", date_errs)
                if not any("позже" in t.lower() for t in date_errs):
                    log_bug("ManagerPage/Competitions", "Дата окончания раньше даты начала не блокируется должным образом",
                            "Ошибка: Дата окончания должна быть позже даты начала", f"Фактически: {date_errs}", "medium")

            # 2.3.3 Граничный случай: экстремальная длина названия и спецсимволы (XSS payload)
            title_input.clear()
            xss_title = "🏆 Турнир <script>alert('xss')</script> & ' \" -- " + ("A" * 200)
            title_input.send_keys(xss_title)
            
            # 2.3.4 Выбор участников
            participant_checkboxes = dialog.find_elements(By.CSS_SELECTOR, "input[type='checkbox']")
            print(f"Найдено чекбоксов участников в модалке: {len(participant_checkboxes)}")
            for cb in participant_checkboxes[:2]:
                if not cb.is_selected():
                    driver.execute_script("arguments[0].click();", cb)

            # 2.3.5 Настройка дат соревнования
            now = datetime.now()
            start_str = now.strftime("%Y-%m-%dT%H:%M")
            end_str = (now + timedelta(days=10)).strftime("%Y-%m-%dT%H:%M")
            if len(date_inputs) >= 2:
                driver.execute_script("arguments[0].value = arguments[1]; arguments[0].dispatchEvent(new Event('input', {bubbles:true})); arguments[0].dispatchEvent(new Event('change', {bubbles:true}));", date_inputs[0], start_str)
                driver.execute_script("arguments[0].value = arguments[1]; arguments[0].dispatchEvent(new Event('input', {bubbles:true})); arguments[0].dispatchEvent(new Event('change', {bubbles:true}));", date_inputs[1], end_str)

            # 2.3.6 Проверка полей блока задач внутри создания соревнования
            task_title_inputs = dialog.find_elements(By.CSS_SELECTOR, "input[placeholder*='задач' i], input[placeholder*='назван' i]")
            # Находим второй input для задачи
            task_inputs = [i for i in dialog.find_elements(By.CSS_SELECTOR, "input") if i != title_input and i not in date_inputs and i not in participant_checkboxes]
            print(f"Найдено дополнительных полей в модалке: {len(task_inputs)}")

            # Заполняем название задачи
            if task_inputs:
                task_inputs[0].clear()
                task_inputs[0].send_keys("Автоматическая тестовая задача 1")

            # Срок задачи
            task_date_inputs = [i for i in dialog.find_elements(By.CSS_SELECTOR, "input[type='datetime-local']") if i not in date_inputs]
            if task_date_inputs:
                task_due = (now + timedelta(days=5)).strftime("%Y-%m-%dT%H:%M")
                driver.execute_script("arguments[0].value = arguments[1]; arguments[0].dispatchEvent(new Event('input', {bubbles:true})); arguments[0].dispatchEvent(new Event('change', {bubbles:true}));", task_date_inputs[0], task_due)

            # Закрываем модалку через кнопку отмены/закрытия
            close_btn = dialog.find_element(By.CSS_SELECTOR, "button[aria-label*='Закрыть'], button[class*='close']")
            close_btn.click()
            time.sleep(0.5)
            print("Модалка создания соревнования закрыта")

        # 2.4 Проверка раскрытия существующих соревнований и вкладок
        comp_rows = driver.find_elements(By.CSS_SELECTOR, "[class*='competitionCard'], [class*='tableRow'], tr")
        print(f"Найдено соревнований в списке: {len(comp_rows)}")
        if comp_rows:
            # Кликаем на первое соревнование для раскрытия деталей
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", comp_rows[0])
            comp_rows[0].click()
            time.sleep(1.5)
            collect_browser_logs(driver, "expand_competition")

            # Проверяем вкладки деталей: Участники, Задачи, Лидерборд, На подтверждении
            detail_tabs = driver.find_elements(By.CSS_SELECTOR, "button[class*='tab'], [role='tab']")
            print("Вкладки деталей соревнования:", [t.text.strip() for t in detail_tabs if t.text.strip()])
            
            for tab in detail_tabs:
                txt = tab.text.strip()
                if txt in ["Участники", "Задачи", "Лидерборд", "На подтверждении"]:
                    try:
                        tab.click()
                        time.sleep(1)
                        collect_browser_logs(driver, f"tab_{txt}")
                    except Exception as e:
                        print(f"Ошибка клика по вкладке {txt}: {e}")

            # 2.5 Проверка кнопки "Добавить задачу" внутри выбранного соревнования
            add_task_btns = driver.find_elements(By.XPATH, "//button[contains(., 'Добавить задачу')]")
            if add_task_btns:
                add_task_btns[0].click()
                time.sleep(1)
                collect_browser_logs(driver, "open_add_task_composer")
                print("Модалка 'Добавить задачу' открыта")

                # Проверяем поля taskComposer
                task_dialog = driver.find_element(By.CSS_SELECTOR, "[role='dialog']")
                task_submit = task_dialog.find_element(By.CSS_SELECTOR, "button[type='submit']")
                
                # Пустая отправка
                task_submit.click()
                time.sleep(0.5)
                toasts = driver.find_elements(By.CSS_SELECTOR, "[role='status'], [class*='toast'], div[class*='go']")
                task_errs = [t.text.strip() for t in toasts if t.text.strip()]
                print("Toast при пустом создании задачи:", task_errs)
                if not any("заполните" in t.lower() for t in task_errs):
                    log_bug("ManagerPage/Tasks", "Отсутствие валидации при пустом создании задачи",
                            "Ошибка: Заполните название, срок и исполнителей", f"Фактически: {task_errs}", "medium")

                # Закрываем модалку создания задачи
                close_btn = task_dialog.find_element(By.CSS_SELECTOR, "button[aria-label*='Закрыть'], button[class*='close']")
                close_btn.click()
                time.sleep(0.5)

        # ==========================================================
        # 3. ТЕСТИРОВАНИЕ ПАНЕЛИ АДМИНИСТРАТОРА (/admin)
        # ==========================================================
        print("\n--- 3. Тестирование /admin ---")
        driver.get(f"{BASE_URL}/admin")
        time.sleep(2)
        collect_browser_logs(driver, "open_admin")

        admin_tabs = driver.find_elements(By.CSS_SELECTOR, "button[class*='tab'], [role='tab']")
        print("Вкладки админки:", [t.text.strip() for t in admin_tabs if t.text.strip()])

        # 3.1 Вкладка Пользователи
        # Поиск пользователя
        search_inputs = driver.find_elements(By.CSS_SELECTOR, "input[placeholder*='поиск' i]")
        if search_inputs:
            search_inputs[0].clear()
            search_inputs[0].send_keys("admin")
            time.sleep(1)
            collect_browser_logs(driver, "admin_user_search")
            search_inputs[0].clear()

        # 3.2 Вкладка Теги
        tag_tab_btns = [t for t in admin_tabs if "тег" in t.text.lower()]
        if tag_tab_btns:
            tag_tab_btns[0].click()
            time.sleep(1)
            collect_browser_logs(driver, "admin_tags_tab")
            print("Открыта вкладка Теги в админке")

            # Кнопка добавить тег
            add_tag_btn = driver.find_elements(By.XPATH, "//button[contains(., 'Добавить тег') or contains(., 'Создать тег')]")
            if add_tag_btn:
                add_tag_btn[0].click()
                time.sleep(0.5)
                # Модалка тега
                modal = driver.find_element(By.CSS_SELECTOR, "[role='dialog']")
                tag_name_inp = modal.find_element(By.CSS_SELECTOR, "input[type='text']")
                save_tag_btn = modal.find_element(By.CSS_SELECTOR, "button[type='submit']")
                
                # Тест пустого имени тега
                save_tag_btn.click()
                time.sleep(0.5)
                print("Попытка сохранить пустой тег")

                # Тест создания уникального тега
                test_tag_name = f"tag_{int(time.time())}"
                tag_name_inp.clear()
                tag_name_inp.send_keys(test_tag_name)
                save_tag_btn.click()
                time.sleep(1.5)
                collect_browser_logs(driver, "admin_create_tag")
                print(f"Тег {test_tag_name} создан")

        # 3.3 Вкладка Статусы задач
        status_tab_btns = [t for t in admin_tabs if "статус" in t.text.lower()]
        if status_tab_btns:
            status_tab_btns[0].click()
            time.sleep(1)
            collect_browser_logs(driver, "admin_statuses_tab")
            print("Открыта вкладка Статусы задач в админке")

        # ==========================================================
        # 4. ТЕСТИРОВАНИЕ ЛИДЕРБОРДОВ (/leaderboards) И СТАТИСТИКИ (/statistics)
        # ==========================================================
        print("\n--- 4. Тестирование /leaderboards и /statistics ---")
        driver.get(f"{BASE_URL}/leaderboards")
        time.sleep(1.5)
        collect_browser_logs(driver, "open_leaderboards")
        # Проверяем фильтры периода
        period_btns = driver.find_elements(By.CSS_SELECTOR, "button[class*='period'], button[class*='tab']")
        print("Фильтры на странице лидерборда:", [b.text.strip() for b in period_btns if b.text.strip()])
        for b in period_btns[:3]:
            try:
                b.click()
                time.sleep(0.5)
                collect_browser_logs(driver, f"leaderboard_period_{b.text.strip()}")
            except Exception:
                pass

        driver.get(f"{BASE_URL}/statistics")
        time.sleep(1.5)
        collect_browser_logs(driver, "open_statistics")
        stat_cards = driver.find_elements(By.CSS_SELECTOR, "[class*='card'], [class*='metric'], [class*='stat']")
        print(f"Найдено карточек/элементов статистики: {len(stat_cards)}")

        # ==========================================================
        # 5. ТЕСТИРОВАНИЕ ПРОФИЛЯ (/profile)
        # ==========================================================
        print("\n--- 5. Тестирование /profile ---")
        driver.get(f"{BASE_URL}/profile")
        time.sleep(1.5)
        collect_browser_logs(driver, "open_profile")
        profile_inputs = driver.find_elements(By.CSS_SELECTOR, "input")
        print(f"Найдено полей ввода в профиле: {len(profile_inputs)}")

        # ==========================================================
        # 6. ТЕСТИРОВАНИЕ MCP АССИСТЕНТА (/assistant)
        # ==========================================================
        print("\n--- 6. Тестирование /assistant ---")
        driver.get(f"{BASE_URL}/assistant")
        time.sleep(2)
        collect_browser_logs(driver, "open_assistant")
        chat_inputs = driver.find_elements(By.CSS_SELECTOR, "textarea, input[type='text']")
        print(f"Найдено полей ввода в ассистенте: {len(chat_inputs)}")
        if chat_inputs:
            chat_inputs[0].send_keys("Привет! Какие задачи у меня запланированы?")
            send_btns = driver.find_elements(By.CSS_SELECTOR, "button[type='submit'], button[class*='send']")
            if send_btns:
                send_btns[0].click()
                time.sleep(3)
                collect_browser_logs(driver, "send_assistant_message")
                print("Сообщение ассистенту отправлено")

        # Финальный скриншот
        take_screenshot(driver, "final_state")

    except Exception as e:
        print("\n[CRITICAL ERROR IN TEST EXECUTION]:", e)
        traceback.print_exc()
        take_screenshot(driver, "test_failure")
    finally:
        driver.quit()

    REPORT["completed_at"] = datetime.now().isoformat()
    # Сохраняем подробный отчет в JSON
    with open("detailed_browser_test_report.json", "w", encoding="utf-8") as f:
        json.dump(REPORT, f, ensure_ascii=False, indent=2)
    print("\n=== ТЕСТИРОВАНИЕ ЗАВЕРШЕНО ===")
    print(f"Найдено багов: {len(REPORT['bugs'])}")
    print(f"Консольных ошибок браузера: {len(REPORT['console_errors'])}")
    print(f"Сетевых ошибок: {len(REPORT['network_errors'])}")

if __name__ == "__main__":
    run_tests()
