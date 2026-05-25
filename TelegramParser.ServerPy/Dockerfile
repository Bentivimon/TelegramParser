# базовий образ
FROM python:3.11-slim

# робоча директорія
WORKDIR /app

# копіюємо requirements.txt
COPY requirements.txt .

# ставимо залежності
RUN pip install --no-cache-dir -r requirements.txt

# копіюємо весь код
COPY . .

# порт для FastAPI
EXPOSE 8000

# команда запуску
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]