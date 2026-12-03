FROM node:22.23.3-bookworm-slim AS build
WORKDIR /app
RUN npm install --global pnpm@11.25.0
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml tsconfig.json ./
COPY packages/api-client/package.json ./packages/api-client/package.json
COPY packages/design-tokens/package.json ./packages/design-tokens/package.json
COPY packages/shared/package.json ./packages/shared/package.json
COPY packages/ui/package.json ./packages/ui/package.json
COPY apps/admin/package.json ./apps/admin/package.json
COPY apps/employee/package.json ./apps/employee/package.json
RUN --mount=type=cache,target=/.cp-time-pnpm-store pnpm install --frozen-lockfile
COPY packages/ ./packages/
COPY apps/employee/ ./apps/employee/
RUN pnpm --filter @cp-time/employee build

FROM nginx:1.30.8-alpine AS runtime
COPY infrastructure/nginx/employee.conf /etc/nginx/nginx.conf
COPY --from=build /app/apps/employee/dist /usr/share/nginx/html
USER nginx
EXPOSE 8080
ENTRYPOINT ["nginx"]
CMD ["-g", "daemon off;"]
