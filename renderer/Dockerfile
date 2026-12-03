# Official Playwright image: Chromium + system dependencies. Keep the tag in sync with the
# `playwright` version in package.json.
FROM mcr.microsoft.com/playwright:v1.65.1-noble AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY tsconfig.json tsconfig.build.json ./
COPY src ./src
RUN npm run build

FROM mcr.microsoft.com/playwright:v1.65.1-noble
WORKDIR /app
ENV NODE_ENV=production RENDERER_HOST=0.0.0.0 RENDERER_PORT=4001
COPY package.json package-lock.json ./
RUN npm ci --omit=dev
COPY --from=build /app/dist ./dist
# Vendored shadcn/ui components + theme, bundled into each render at runtime.
COPY ui ./ui
EXPOSE 4001
USER pwuser
CMD ["node", "dist/index.js"]
