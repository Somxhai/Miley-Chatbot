FROM denoland/deno:2.4.5

WORKDIR /app

COPY . .

# Cache dependencies
RUN deno cache main.ts

EXPOSE 8000

CMD ["run", "--allow-net", "--allow-env", "main.ts"]

