import os
if os.environ.get('INIT_DB','false').lower()=='true':
 from database import init_db
 init_db()
os.execvp('uvicorn',['uvicorn','main:app','--host','0.0.0.0','--port','8000','--workers','2','--proxy-headers','--forwarded-allow-ips','127.0.0.1,172.30.71.1'])
