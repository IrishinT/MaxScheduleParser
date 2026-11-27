FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=Europe/Moscow

WORKDIR /app

FROM base AS radicale
RUN pip install --no-cache-dir 'Radicale[bcrypt]==3.5.10' 'bcrypt==4.3.0'
COPY radicale_server.py radicale.ini radicale.rights ./
EXPOSE 5232
CMD ["python", "radicale_server.py"]

FROM base AS app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY *.py *.js favicon.png ./

EXPOSE 8000

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
