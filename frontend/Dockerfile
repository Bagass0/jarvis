# ---------------------------------------------------------------- dépendances
FROM node:24-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

# ---------------------------------------------------------------- dev (docker-compose.yml)
# Serveur Vite avec rechargement à chaud ; le code est monté en volume.
# `npm install` au démarrage : rapide si rien n'a changé, sinon installe les nouvelles dépendances.
FROM deps AS dev
EXPOSE 5173
CMD ["sh", "-c", "npm install --no-audit --no-fund && npm run dev -- --host 0.0.0.0 --port 5173"]

# ---------------------------------------------------------------- build (prod)
FROM deps AS build
COPY . .
RUN npm run build

# ---------------------------------------------------------------- service (prod) — doit rester la dernière étape
# nginx sert les fichiers statiques et redirige /api vers le backend.
FROM nginx:1.29-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
