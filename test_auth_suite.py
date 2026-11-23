import os
import sys
import time
import json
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
RESULTS = {
    "summary": {},
    "passed": [],
    "failed": [],
    "bugs_and_issues": [],
    "console_logs": []
}

def log_issue(category, title, details, severity="medium"):
    issue = {
        "category": category,
        "title": title,
        "details": details,
        "severity": severity
    }
    RESULTS["bugs_and_issues"].append(issue)
    print(f"\n[ISSUE - {severity.upper()}] [{category}] {title}")
    print(f"Details: {details}\n")

def get_driver():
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
    driver.implicitly_wait(4)
    return driver

def collect_console_errors(driver, step_name):
    try:
        logs = driver.get_log("browser")
        for entry in logs:
            if entry["level"] in ["SEVERE", "WARNING"]:
                RESULTS["console_logs"].append({
                    "step": step_name,
                    "level": entry["level"],
                    "message": entry["message"],
                    "timestamp": entry["timestamp"]
                })
                if entry["level"] == "SEVERE":
                    print(f"[CONSOLE ERROR in {step_name}]: {entry['message']}")
    except Exception as e:
        pass

def test_auth_page(driver):
    print("=== ТЕСТ 1: Страница авторизации и регистрации (/login) ===")
    driver.get(f"{BASE_URL}/login")
    time.sleep(1)
    collect_console_errors(driver, "Open /login")

    # 1.1 Проверка заголовка и элементов формы логина
    assert "login" in driver.current_url.lower(), f"Expected /login URL, got {driver.current_url}"
    
    email_input = driver.find_element(By.ID, "email")
    password_input = driver.find_element(By.ID, "password")
    submit_btn = driver.find_element(By.CSS_SELECTOR, "button[type='submit']")

    # 1.2 Пустая отправка формы входа
    submit_btn.click()
    time.sleep(0.5)
    page_text = driver.page_source
    if "Заполните все поля" not in page_text and "email" not in page_text:
        log_issue("Auth/Login", "Отсутствие понятного сообщения об ошибке при пустом входе", "Форма не показала явную валидацию", "low")

    # 1.3 Вход с невалидным форматом email
    email_input.clear()
    email_input.send_keys("not-an-email")
    password_input.clear()
    password_input.send_keys("somepassword")
    submit_btn.click()
    time.sleep(0.5)
    # Проверка браузерной или react валидации
    err_elements = driver.find_elements(By.CSS_SELECTOR, "[class*='fieldError'], [class*='notice']")
    err_texts = [e.text for e in err_elements if e.text]
    print("Ошибки при невалидном email:", err_texts)

    # 1.4 Вход с несуществующим пользователем
    email_input.clear()
    email_input.send_keys("nonexistent_user_999@test.com")
    password_input.clear()
    password_input.send_keys("WrongPass123!")
    submit_btn.click()
    time.sleep(1)
    notice = driver.find_elements(By.CSS_SELECTOR, "[class*='notice']")
    notice_texts = [n.text for n in notice if n.text]
    print("Сообщение при неверном логине:", notice_texts)
    if not any("неверн" in t.lower() or "ошиб" in t.lower() or "wrong" in t.lower() for t in notice_texts):
        log_issue("Auth/Login", "Непонятное или отсутствующее уведомление о неверном логине", f"Тексты notice: {notice_texts}", "medium")

    # 1.5 Переключение на регистрацию
    mode_btn = driver.find_element(By.CSS_SELECTOR, "p[class*='modeSwitch'] button")
    mode_btn.click()
    time.sleep(0.5)

    # Проверяем появление полей регистрации
    first_name_input = driver.find_element(By.ID, "firstName")
    last_name_input = driver.find_element(By.ID, "lastName")
    username_input = driver.find_element(By.ID, "username")
    confirm_password_input = driver.find_element(By.ID, "confirmPassword")

    # 1.6 Проверка валидации регистрации: пустые поля
    submit_btn = driver.find_element(By.CSS_SELECTOR, "button[type='submit']")
    submit_btn.click()
    time.sleep(0.5)
    err_elements = driver.find_elements(By.CSS_SELECTOR, "[class*='fieldError'], [class*='notice']")
    print("Ошибки при пустой регистрации:", [e.text for e in err_elements if e.text])

    # 1.7 Несовпадение паролей
    password_input.clear()
    password_input.send_keys("Password123!")
    confirm_password_input.clear()
    confirm_password_input.send_keys("DifferentPassword123!")
    submit_btn.click()
    time.sleep(0.5)
    err_elements = driver.find_elements(By.CSS_SELECTOR, "[class*='fieldError'], [class*='notice']")
    err_texts = [e.text for e in err_elements if e.text]
    print("Ошибки при несовпадении паролей:", err_texts)
    if not any("совпад" in t.lower() for t in err_texts):
        log_issue("Auth/Register", "Нет валидации несовпадения паролей", f"Ошибки: {err_texts}", "high")

    # 1.8 Недопустимое имя пользователя (спецсимволы, кириллица, пробелы)
    first_name_input.clear()
    first_name_input.send_keys("Тест")
    last_name_input.clear()
    last_name_input.send_keys("Тестов")
    username_input.clear()
    username_input.send_keys("тестовый пользователь с пробелом!")
    email_input = driver.find_element(By.ID, "email")
    email_input.clear()
    email_input.send_keys(f"test_{int(time.time())}@example.com")
    password_input.clear()
    password_input.send_keys("Secret123!")
    confirm_password_input.clear()
    confirm_password_input.send_keys("Secret123!")
    submit_btn.click()
    time.sleep(1)
    err_elements = driver.find_elements(By.CSS_SELECTOR, "[class*='fieldError'], [class*='notice']")
    err_texts = [e.text for e in err_elements if e.text]
    print("Валидация некорректного username:", err_texts)
    # Backend требует _SITE_USERNAME_RE: ^[a-z0-9_.@-]+$
    if not err_texts:
        log_issue("Auth/Register", "Фронтенд пропустил некорректный username без подсказки", "Не показано сообщение об ошибке формата username", "medium")

    # 1.9 Успешная регистрация нового пользователя
    unique_user = f"user_{int(time.time())}"
    username_input.clear()
    username_input.send_keys(unique_user)
    email_input.clear()
    user_email = f"{unique_user}@example.com"
    email_input.send_keys(user_email)
    password_input.clear()
    password_input.send_keys("ValidPass123!")
    confirm_password_input.clear()
    confirm_password_input.send_keys("ValidPass123!")
    submit_btn.click()
    time.sleep(2)
    collect_console_errors(driver, "Register new user")

    notice = driver.find_elements(By.CSS_SELECTOR, "[class*='notice']")
    print("Ответ после отправки валидной регистрации:", [n.text for n in notice if n.text])

    # 1.10 Вход под администратором (admin@admin.com)
    driver.get(f"{BASE_URL}/login")
    time.sleep(1)
    email_input = driver.find_element(By.ID, "email")
    password_input = driver.find_element(By.ID, "password")
    email_input.clear()
    email_input.send_keys("admin@admin.com")
    password_input.clear()
    password_input.send_keys("Moodle123!")
    submit_btn = driver.find_element(By.CSS_SELECTOR, "button[type='submit']")
    submit_btn.click()
    time.sleep(2)
    collect_console_errors(driver, "Admin Login")

    print("URL после логина админа:", driver.current_url)
    assert "/login" not in driver.current_url, f"Login failed, still on {driver.current_url}"
    RESULTS["passed"].append("Auth: Успешный вход админа и валидация форм")

if __name__ == "__main__":
    driver = get_driver()
    try:
        test_auth_page(driver)
    finally:
        driver.quit()
    print("Готово. Ошибок:", len(RESULTS["bugs_and_issues"]))
