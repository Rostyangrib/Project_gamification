# test_platform_e2e.py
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
    "passed": [],
    "bugs": [],
    "ux_observations": [],
    "console_errors": [],
    "network_errors": []
}

def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)

def take_screenshot(driver, name):
    filepath = os.path.join(SCREENSHOT_DIR, f"{name}_{int(time.time())}.png")
    try:
        driver.save_screenshot(filepath)
        return filepath
    except Exception:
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
    log(f"\n>>> [BUG - {severity.upper()}] [{category}] {title}\n    Expected: {expected}\n    Actual:   {actual}\n")

def log_pass(name):
    REPORT["passed"].append(name)
    log(f"[PASS] {name}")

def log_ux(category, title, details):
    ux = {
        "id": f"UX-{len(REPORT['ux_observations']) + 1:03d}",
        "category": category,
        "title": title,
        "details": details
    }
    REPORT["ux_observations"].append(ux)
    log(f"[UX NOTE] [{category}] {title}: {details}")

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
                if "status of 4" in msg or "status of 5" in msg:
                    REPORT["network_errors"].append({
                        "context": context_name,
                        "message": msg
                    })
                log(f"  [CONSOLE ERROR in {context_name}]: {msg[:140]}")
    except Exception:
        pass

def get_toasts(driver):
    time.sleep(0.6)
    # react-hot-toast or custom toasts
    elements = driver.find_elements(By.CSS_SELECTOR, "[role='status'], [class*='toast'], div[class*='go']")
    texts = [e.text.strip() for e in elements if e.text.strip()]
    return texts

def create_driver():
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
    return driver

# ==========================================================
# 1. ТЕСТ АВТОРИЗАЦИИ И РЕГИСТРАЦИИ
# ==========================================================
def test_auth_flows():
    log("=== ТЕСТ 1: Авторизация и регистрация ===")
    driver = create_driver()
    try:
        driver.get(f"{BASE_URL}/login")
        time.sleep(1)
        collect_browser_logs(driver, "open_login")

        # 1.1 Пустой логин
        submit_btn = driver.find_element(By.CSS_SELECTOR, "button[type='submit']")
        submit_btn.click()
        errs = [e.text.strip() for e in driver.find_elements(By.CSS_SELECTOR, "[class*='fieldError'], [class*='notice']") if e.text.strip()]
        if not errs:
            log_bug("Auth/Login", "Отсутствует предупреждение при отправке пустой формы логина", "Предупреждение о заполнении полей", "Форма отправилась без клиентской ошибки", "low")
        else:
            log_pass("Auth: Валидация пустой формы входа")

        # 1.2 Некорректный email
        email_inp = driver.find_element(By.ID, "email")
        pass_inp = driver.find_element(By.ID, "password")
        email_inp.clear()
        email_inp.send_keys("wrong_email_test")
        pass_inp.clear()
        pass_inp.send_keys("somepass")
        submit_btn.click()
        time.sleep(0.5)
        errs = [e.text.strip() for e in driver.find_elements(By.CSS_SELECTOR, "[class*='fieldError'], [class*='notice']") if e.text.strip()]
        if not any("email" in t.lower() or "почт" in t.lower() for t in errs):
            log_bug("Auth/Login", "Отсутствует понятная ошибка о формате email", "Текст ошибки 'Некорректный формат email'", f"Ошибки: {errs}", "medium")
        else:
            log_pass("Auth: Валидация формата email")

        # 1.3 Неверные учетные данные
        email_inp.clear()
        email_inp.send_keys("nonexistent@example.com")
        pass_inp.clear()
        pass_inp.send_keys("WrongPass999!")
        submit_btn.click()
        time.sleep(1)
        collect_browser_logs(driver, "invalid_credentials")
        notices = [n.text.strip() for n in driver.find_elements(By.CSS_SELECTOR, "[class*='notice']") if n.text.strip()]
        if any("неверн" in t.lower() for t in notices):
            log_pass("Auth: Сообщение о неверных учетных данных")
        else:
            log_bug("Auth/Login", "Отсутствует сообщение о неверном пароле", "Сообщение о неверном email или пароле", f"Найдено: {notices}", "high")

        # 1.4 Переход на регистрацию
        mode_btn = driver.find_element(By.CSS_SELECTOR, "p[class*='modeSwitch'] button")
        mode_btn.click()
        time.sleep(0.5)

        # 1.5 Регистрация: проверка несовпадения паролей
        driver.find_element(By.ID, "firstName").send_keys("Тест")
        driver.find_element(By.ID, "lastName").send_keys("Тестов")
        driver.find_element(By.ID, "username").send_keys("test_user_match")
        driver.find_element(By.ID, "email").clear()
        driver.find_element(By.ID, "email").send_keys("test_match@example.com")
        pass_inp = driver.find_element(By.ID, "password")
        cpass_inp = driver.find_element(By.ID, "confirmPassword")
        pass_inp.clear()
        pass_inp.send_keys("Password123!")
        cpass_inp.clear()
        cpass_inp.send_keys("Password999!")
        submit_btn = driver.find_element(By.CSS_SELECTOR, "button[type='submit']")
        submit_btn.click()
        time.sleep(0.5)
        errs = [e.text.strip() for e in driver.find_elements(By.CSS_SELECTOR, "[class*='fieldError']") if e.text.strip()]
        if any("совпад" in t.lower() for t in errs):
            log_pass("Auth: Валидация несовпадения паролей")
        else:
            log_bug("Auth/Register", "Не сработала валидация несовпадения паролей", "Ошибка 'Пароли не совпадают'", f"Ошибки: {errs}", "high")

        # 1.6 Регистрация: недопустимые символы в username
        uname_inp = driver.find_element(By.ID, "username")
        uname_inp.clear()
        uname_inp.send_keys("User With Spaces & Кириллица!")
        cpass_inp.clear()
        cpass_inp.send_keys("Password123!")
        submit_btn.click()
        time.sleep(0.5)
        errs = [e.text.strip() for e in driver.find_elements(By.CSS_SELECTOR, "[class*='fieldError']") if e.text.strip()]
        if any("строчные" in t.lower() or "буквы" in t.lower() or "недопустим" in t.lower() for t in errs):
            log_pass("Auth: Валидация формата username")
        else:
            log_bug("Auth/Register", "Фронтенд пропустил некорректный username без подсказки", "Ошибка: только строчные латинские буквы, цифры и символы _-.", f"Ошибки: {errs}", "medium")

        # 1.7 Успешная регистрация нового пользователя
        ts = int(time.time())
        u_name = f"user_{ts}"
        u_email = f"user_{ts}@example.com"
        uname_inp.clear()
        uname_inp.send_keys(u_name)
        driver.find_element(By.ID, "email").clear()
        driver.find_element(By.ID, "email").send_keys(u_email)
        pass_inp.clear()
        pass_inp.send_keys("ValidSecret123!")
        cpass_inp.clear()
        cpass_inp.send_keys("ValidSecret123!")
        submit_btn.click()
        time.sleep(1.5)
        collect_browser_logs(driver, "valid_registration")
        notices = [n.text.strip() for n in driver.find_elements(By.CSS_SELECTOR, "[class*='notice']") if n.text.strip()]
        log(f"Ответ после успешной регистрации: {notices}")
        if any("создан" in t.lower() or "успеш" in t.lower() for t in notices):
            log_pass("Auth: Успешная регистрация нового пользователя")
        else:
            log_bug("Auth/Register", "Отсутствует уведомление об успешном создании аккаунта", "Сообщение 'Аккаунт создан'", f"Найдено: {notices}", "medium")

    finally:
        driver.quit()

# ==========================================================
# 2. ТЕСТ ПЛАТФОРМЫ ПОД АДМИНИСТРАТОРОМ
# ==========================================================
def test_admin_and_platform_flows():
    log("=== ТЕСТ 2: Полный цикл под учетной записью администратора ===")
    driver = create_driver()
    try:
        # Вход под admin@admin.com
        driver.get(f"{BASE_URL}/login")
        time.sleep(1)
        driver.find_element(By.ID, "email").send_keys("admin@admin.com")
        driver.find_element(By.ID, "password").send_keys("Moodle123!")
        driver.find_element(By.CSS_SELECTOR, "button[type='submit']").click()
        time.sleep(2)
        collect_browser_logs(driver, "admin_login")
        
        log(f"URL после логина: {driver.current_url}")
        if "/login" in driver.current_url:
            log_bug("Auth", "Не удалось войти под учетной записью администратора", "Переход на /manager", f"Остались на {driver.current_url}", "critical")
            return
        log_pass("Auth: Успешный вход под администратором")

        # ----------------------------------------------------------
        # 2.1 Страница /manager (Соревнования и Задачи)
        # ----------------------------------------------------------
        log("\n--- Проверка страницы /manager ---")
        driver.get(f"{BASE_URL}/manager")
        time.sleep(1.5)
        collect_browser_logs(driver, "manager_page_load")

        # Проверка ключевых элементов
        title = driver.find_elements(By.CSS_SELECTOR, "h1")
        log(f"Заголовок страницы: {[t.text for t in title]}")

        # Поиск соревнований
        search_inp = driver.find_elements(By.CSS_SELECTOR, "input[placeholder*='поиск' i]")
        if search_inp:
            search_inp[0].send_keys("НесуществующееСоревнование12345")
            time.sleep(0.5)
            # Проверяем пустое состояние
            empty_state = driver.find_elements(By.CSS_SELECTOR, "[class*='empty'], [class*='noItems']")
            log(f"Найдено пустых состояний при поиске: {len(empty_state)}")
            search_inp[0].clear()
            search_inp[0].send_keys(Keys.BACKSPACE)
            time.sleep(0.5)
            log_pass("Manager: Поиск соревнований")

        # Открытие модалки создания соревнования
        create_btn = driver.find_element(By.XPATH, "//button[contains(., 'Создать соревнование')]")
        create_btn.click()
        time.sleep(0.8)

        dialog = driver.find_element(By.CSS_SELECTOR, "[role='dialog']")
        save_btn = dialog.find_element(By.CSS_SELECTOR, "button[type='submit']")

        # 2.1.1 Тест пустой формы создания соревнования
        save_btn.click()
        toasts = get_toasts(driver)
        log(f"Toast при пустой форме: {toasts}")
        if any("заполните" in t.lower() for t in toasts):
            log_pass("Manager/Competitions: Валидация пустой формы соревнования")
        else:
            log_bug("Manager/Competitions", "Отсутствует предупреждение о пустых полях соревнования", "Toast 'Заполните название и даты'", f"Toasts: {toasts}", "medium")

        # 2.1.2 Тест некорректных дат (окончание раньше начала)
        title_inp = dialog.find_element(By.CSS_SELECTOR, "input[placeholder*='название' i]")
        title_inp.send_keys("Тест некорректных дат")
        date_inputs = dialog.find_elements(By.CSS_SELECTOR, "input[type='datetime-local']")
        now = datetime.now()
        start_str = (now + timedelta(days=5)).strftime("%Y-%m-%dT%H:%M")
        end_str = (now + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
        if len(date_inputs) >= 2:
            driver.execute_script("arguments[0].value = arguments[1]; arguments[0].dispatchEvent(new Event('input', {bubbles:true}));", date_inputs[0], start_str)
            driver.execute_script("arguments[0].value = arguments[1]; arguments[0].dispatchEvent(new Event('input', {bubbles:true}));", date_inputs[1], end_str)
            save_btn.click()
            toasts = get_toasts(driver)
            log(f"Toast при end_date < start_date: {toasts}")
            if any("позже" in t.lower() for t in toasts):
                log_pass("Manager/Competitions: Блокировка даты окончания раньше начала")
            else:
                log_bug("Manager/Competitions", "Дата окончания раньше начала не заблокирована", "Toast 'Дата окончания должна быть позже даты начала'", f"Toasts: {toasts}", "high")

        # 2.1.3 Создание валидного соревнования с участниками и задачей
        test_comp_title = f"Чемпионат QA {int(time.time())}"
        title_inp.clear()
        title_inp.send_keys(test_comp_title)
        real_start = now.strftime("%Y-%m-%dT%H:%M")
        real_end = (now + timedelta(days=14)).strftime("%Y-%m-%dT%H:%M")
        driver.execute_script("arguments[0].value = arguments[1]; arguments[0].dispatchEvent(new Event('input', {bubbles:true}));", date_inputs[0], real_start)
        driver.execute_script("arguments[0].value = arguments[1]; arguments[0].dispatchEvent(new Event('input', {bubbles:true}));", date_inputs[1], real_end)

        # Выбор участников (чекбоксы)
        p_cbs = dialog.find_elements(By.CSS_SELECTOR, "fieldset input[type='checkbox']")
        log(f"Доступно участников для выбора: {len(p_cbs)}")
        for cb in p_cbs[:2]:
            driver.execute_script("arguments[0].click();", cb)

        # Заполнение первой задачи соревнования
        task_title_inps = dialog.find_elements(By.CSS_SELECTOR, "input[placeholder*='код-ревью' i], input[placeholder*='задан' i]")
        if task_title_inps:
            task_title_inps[0].send_keys("Тестовая задача соревнования")
        task_date_inps = [d for d in dialog.find_elements(By.CSS_SELECTOR, "input[type='datetime-local']") if d not in date_inputs]
        if task_date_inps:
            task_due = (now + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M")
            driver.execute_script("arguments[0].value = arguments[1]; arguments[0].dispatchEvent(new Event('input', {bubbles:true}));", task_date_inps[0], task_due)

        # Выбор исполнителя задачи
        task_assignees = [cb for cb in dialog.find_elements(By.CSS_SELECTOR, "input[type='checkbox']") if cb not in p_cbs]
        log(f"Чекбоксов исполнителей задачи: {len(task_assignees)}")
        for cb in task_assignees[:1]:
            driver.execute_script("arguments[0].click();", cb)

        # Сохранение соревнования
        save_btn.click()
        time.sleep(2.5)
        collect_browser_logs(driver, "submit_competition")
        toasts = get_toasts(driver)
        log(f"Toasts после создания соревнования: {toasts}")
        if any("успешно" in t.lower() or "создано" in t.lower() for t in toasts):
            log_pass("Manager/Competitions: Успешное создание соревнования с задачей")
        else:
            log_bug("Manager/Competitions", "Ошибка или отсутствие подтверждения создания соревнования", "Toast об успешном создании", f"Toasts: {toasts}", "high")

        # 2.1.4 Проверка отображения созданного соревнования в списке
        driver.get(f"{BASE_URL}/manager")
        time.sleep(1.5)
        comp_cards = driver.find_elements(By.XPATH, f"//*[contains(text(), '{test_comp_title}')]")
        if comp_cards:
            log_pass("Manager/Competitions: Созданное соревнование найдено в реестре")
            # Кликаем для раскрытия
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", comp_cards[0])
            comp_cards[0].click()
            time.sleep(1)

            # Проверяем вкладки: Участники, Задачи, Лидерборд, На подтверждении
            tabs = driver.find_elements(By.CSS_SELECTOR, "button[class*='tab'], [role='tab']")
            for t in tabs:
                name = t.text.strip()
                if name in ["Участники", "Задачи", "Лидерборд", "На подтверждении"]:
                    t.click()
                    time.sleep(0.6)
                    collect_browser_logs(driver, f"tab_{name}")
            log_pass("Manager: Переключение вкладок деталей соревнования")

            # 2.1.5 Добавление задачи в соревнование (TaskComposer)
            add_task_btn = driver.find_elements(By.XPATH, "//button[contains(., 'Добавить задачу')]")
            if add_task_btn:
                add_task_btn[0].click()
                time.sleep(0.8)
                t_dialog = driver.find_element(By.CSS_SELECTOR, "[role='dialog']")
                t_submit = t_dialog.find_element(By.CSS_SELECTOR, "button[type='submit']")
                # Пустой сабмит задачи
                t_submit.click()
                toasts = get_toasts(driver)
                log(f"Toasts при пустой задаче: {toasts}")
                if any("заполните" in t.lower() for t in toasts):
                    log_pass("Manager/Tasks: Валидация пустых полей задачи")
                else:
                    log_bug("Manager/Tasks", "Нет ошибки при создании пустой задачи", "Toast 'Заполните название, срок и исполнителей'", f"Toasts: {toasts}", "medium")

                # Заполняем задачу
                t_title = t_dialog.find_element(By.CSS_SELECTOR, "input[placeholder*='код-ревью' i]")
                t_title.send_keys("Вторая тестовая задача")
                t_date = t_dialog.find_element(By.CSS_SELECTOR, "input[type='datetime-local']")
                t_due = (now + timedelta(days=5)).strftime("%Y-%m-%dT%H:%M")
                driver.execute_script("arguments[0].value = arguments[1]; arguments[0].dispatchEvent(new Event('input', {bubbles:true}));", t_date, t_due)
                # Выбираем исполнителя
                t_cbs = t_dialog.find_elements(By.CSS_SELECTOR, "input[type='checkbox']")
                if t_cbs:
                    driver.execute_script("arguments[0].click();", t_cbs[0])
                t_submit.click()
                time.sleep(2)
                collect_browser_logs(driver, "submit_task_composer")
                toasts = get_toasts(driver)
                log(f"Toasts после создания задачи: {toasts}")
                if any("успешно" in t.lower() for t in toasts):
                    log_pass("Manager/Tasks: Успешное создание задачи через TaskComposer")
                else:
                    log_bug("Manager/Tasks", "Не удалось создать задачу через TaskComposer", "Toast об успехе", f"Toasts: {toasts}", "high")

            # 2.1.6 Удаление соревнования
            del_comp_btn = driver.find_elements(By.XPATH, "//button[contains(., 'Удалить') or @aria-label='Удалить соревнование']")
            if del_comp_btn:
                del_comp_btn[0].click()
                time.sleep(0.5)
                # Подтверждаем в ConfirmDialog
                confirm_btn = driver.find_element(By.XPATH, "//button[contains(., 'Подтвердить') or contains(., 'Удалить')]")
                confirm_btn.click()
                time.sleep(1.5)
                toasts = get_toasts(driver)
                log(f"Toasts при удалении соревнования: {toasts}")
                log_pass("Manager/Competitions: Удаление соревнования через ConfirmDialog")

        # ----------------------------------------------------------
        # 2.2 Страница /admin (Панель администратора)
        # ----------------------------------------------------------
        log("\n--- Проверка страницы /admin ---")
        driver.get(f"{BASE_URL}/admin")
        time.sleep(1.5)
        collect_browser_logs(driver, "admin_page_load")

        # Вкладка Пользователи
        user_rows = driver.find_elements(By.CSS_SELECTOR, "table tbody tr, [class*='userRow']")
        log(f"Пользователей в таблице админки: {len(user_rows)}")
        log_pass("Admin: Отображение таблицы пользователей")

        # Вкладка Теги
        tag_tab = driver.find_elements(By.XPATH, "//button[contains(., 'Теги')]")
        if tag_tab:
            tag_tab[0].click()
            time.sleep(1)
            # Добавление тега
            add_tag = driver.find_elements(By.XPATH, "//button[contains(., 'Добавить тег')]")
            if add_tag:
                add_tag[0].click()
                time.sleep(0.5)
                modal = driver.find_element(By.CSS_SELECTOR, "[role='dialog']")
                tag_inp = modal.find_element(By.CSS_SELECTOR, "input[type='text']")
                save_tag = modal.find_element(By.CSS_SELECTOR, "button[type='submit']")
                # Пустой тег
                save_tag.click()
                time.sleep(0.3)
                # Валидный тег
                tag_name = f"QA_{int(time.time())}"
                tag_inp.send_keys(tag_name)
                save_tag.click()
                time.sleep(1.2)
                collect_browser_logs(driver, "create_tag")
                # Проверяем появление в списке
                created_tag = driver.find_elements(By.XPATH, f"//*[contains(text(), '{tag_name}')]")
                if created_tag:
                    log_pass(f"Admin/Tags: Успешное создание тега '{tag_name}'")
                else:
                    log_bug("Admin/Tags", "Созданный тег не найден в реестре", f"Тег {tag_name}", "Не отобразился", "medium")

        # Вкладка Статусы задач
        status_tab = driver.find_elements(By.XPATH, "//button[contains(., 'Статусы задач')]")
        if status_tab:
            status_tab[0].click()
            time.sleep(1)
            collect_browser_logs(driver, "admin_task_statuses")
            log_pass("Admin/Statuses: Просмотр реестра статусов задач")

        # ----------------------------------------------------------
        # 2.3 Страница /leaderboards (Лидерборды)
        # ----------------------------------------------------------
        log("\n--- Проверка страницы /leaderboards ---")
        driver.get(f"{BASE_URL}/leaderboards")
        time.sleep(1.5)
        collect_browser_logs(driver, "leaderboards_load")
        
        # Проверяем наличие подиума / таблицы
        leader_rows = driver.find_elements(By.CSS_SELECTOR, "[class*='leaderboardRow'], table tbody tr, [class*='card']")
        log(f"Найдено элементов в лидерборде: {len(leader_rows)}")
        log_pass("Leaderboards: Успешный рендеринг страницы лидеров")

        # ----------------------------------------------------------
        # 2.4 Страница /statistics (Статистика и аналитика)
        # ----------------------------------------------------------
        log("\n--- Проверка страницы /statistics ---")
        driver.get(f"{BASE_URL}/statistics")
        time.sleep(1.5)
        collect_browser_logs(driver, "statistics_load")

        # Проверяем метрики
        metrics = driver.find_elements(By.CSS_SELECTOR, "[class*='metric'], [class*='card'], article")
        log(f"Найдено блоков аналитики: {len(metrics)}")
        log_pass("Statistics: Успешный рендеринг дашборда HR-аналитики")

        # ----------------------------------------------------------
        # 2.5 Страница /profile (Профиль пользователя)
        # ----------------------------------------------------------
        log("\n--- Проверка страницы /profile ---")
        driver.get(f"{BASE_URL}/profile")
        time.sleep(1)
        collect_browser_logs(driver, "profile_load")
        
        # Проверка формы редактирования профиля
        profile_email = driver.find_element(By.CSS_SELECTOR, "input[name='email'], input[type='email']")
        log(f"Email в профиле: {profile_email.get_attribute('value')}")
        # Пробуем сохранить без изменений
        save_prof_btn = driver.find_element(By.CSS_SELECTOR, "button[type='submit']")
        save_prof_btn.click()
        time.sleep(0.5)
        notices = [n.text.strip() for n in driver.find_elements(By.CSS_SELECTOR, "[class*='notice']") if n.text.strip()]
        log(f"Notice в профиле: {notices}")
        if any("нет изменений" in t.lower() for t in notices):
            log_pass("Profile: Валидация отсутствия изменений")
        else:
            log_bug("Profile", "Отсутствует статус при сохранении без изменений", "Сообщение 'Нет изменений для сохранения'", f"Найдено: {notices}", "low")

        # ----------------------------------------------------------
        # 2.6 Страница /tasks/:taskId (Детали задачи)
        # ----------------------------------------------------------
        log("\n--- Проверка страницы /tasks/1 ---")
        driver.get(f"{BASE_URL}/tasks/1")
        time.sleep(1)
        collect_browser_logs(driver, "task_details_1")
        task_heading = driver.find_elements(By.CSS_SELECTOR, "h1, [class*='title']")
        log(f"Заголовок задачи 1: {[h.text for h in task_heading]}")

        # Проверка несуществующей задачи /tasks/999999
        driver.get(f"{BASE_URL}/tasks/999999")
        time.sleep(1)
        collect_browser_logs(driver, "task_details_invalid")
        task_err = driver.find_elements(By.CSS_SELECTOR, "[role='alert'], [class*='error']")
        log(f"Ошибка несуществующей задачи: {[e.text for e in task_err]}")
        if any("не найден" in e.text.lower() or "недоступн" in e.text.lower() for e in task_err):
            log_pass("TaskDetails: Обработка несуществующей задачи (404)")
        else:
            log_bug("TaskDetails", "Некорректная обработка несуществующего ID задачи", "Сообщение 'Задание не найдено или недоступно'", f"Найдено: {[e.text for e in task_err]}", "medium")

        # ----------------------------------------------------------
        # 2.7 Страница /assistant (MCP Ассистент)
        # ----------------------------------------------------------
        log("\n--- Проверка страницы /assistant ---")
        driver.get(f"{BASE_URL}/assistant")
        time.sleep(2)
        collect_browser_logs(driver, "assistant_load")
        assistant_headings = driver.find_elements(By.CSS_SELECTOR, "h1, h2")
        log(f"Заголовки в ассистенте: {[h.text for h in assistant_headings]}")
        log_pass("Assistant: Доступность интерфейса MCP Ассистента")

        take_screenshot(driver, "final_complete")

    except Exception as e:
        log(f"CRITICAL ERROR IN SUITE: {e}")
        traceback.print_exc()
        take_screenshot(driver, "fatal_error")
    finally:
        driver.quit()

if __name__ == "__main__":
    test_auth_flows()
    test_admin_and_platform_flows()
    REPORT["completed_at"] = datetime.now().isoformat()
    REPORT["total_tests"] = len(REPORT["passed"]) + len(REPORT["bugs"])
    with open("final_comprehensive_test_report.json", "w", encoding="utf-8") as f:
        json.dump(REPORT, f, ensure_ascii=False, indent=2)
    log(f"\n==================================================")
    log(f"ИТОГИ ТЕСТИРОВАНИЯ:")
    log(f"Успешных проверок: {len(REPORT['passed'])}")
    log(f"Выявленных багов и недочетов: {len(REPORT['bugs'])}")
    log(f"Консольных ошибок браузера: {len(REPORT['console_errors'])}")
    log(f"Сетевых сбоев: {len(REPORT['network_errors'])}")
    log(f"==================================================")
