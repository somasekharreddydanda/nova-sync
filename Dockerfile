FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY pyproject.toml ./
COPY configs ./configs
COPY data ./data
COPY sandbox_apps ./sandbox_apps
COPY backend ./backend
COPY frontend ./frontend
RUN pip install --upgrade pip && pip install --no-cache-dir .
EXPOSE 8005
CMD ["uvicorn", "backend.api.app:app", "--host", "0.0.0.0", "--port", "8005"]
