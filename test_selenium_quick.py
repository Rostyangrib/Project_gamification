import sys
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager

options = Options()
options.add_argument("--headless=new")
options.add_argument("--no-sandbox")
options.add_argument("--disable-dev-shm-usage")
options.add_argument("--disable-gpu")
options.add_argument("--window-size=1920,1080")
options.binary_location = r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"

try:
    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=options)
    driver.get("http://localhost:8000")
    print("PAGE TITLE:", driver.title)
    print("CURRENT URL:", driver.current_url)
    driver.quit()
    print("SUCCESS")
except Exception as e:
    print("ERROR:", e)
    sys.exit(1)
