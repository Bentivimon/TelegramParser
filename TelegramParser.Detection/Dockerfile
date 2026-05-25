# Використовуємо офіційний Python образ
FROM python:3.10-slim

# Встановлюємо робочу директорію
WORKDIR /app

# Копіюємо requirements.txt і ставимо залежності
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Копіюємо весь код у контейнер
COPY . .

# Виставляємо порт
EXPOSE 8000

# Запускаємо uvicorn сервер
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]