# ===== Stage 1: Build =====
FROM node:20-alpine AS build

WORKDIR /app

# Копіюємо package.json і package-lock.json
COPY package*.json ./

# Встановлюємо залежності
RUN npm install

# Копіюємо весь проект
COPY . .

# Збираємо продакшен-бандл
RUN npm run build

# ===== Stage 2: Serve =====
FROM nginx:1.27-alpine AS production

# Видаляємо дефолтний конфіг nginx
RUN rm /etc/nginx/conf.d/default.conf

# Копіюємо свій конфіг
COPY nginx.conf /etc/nginx/conf.d/default.conf

# Копіюємо зібраний бандл у nginx
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]