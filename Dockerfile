FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir "mcp==1.30.0" "asyncpg==0.30.0" "pyjwt==2.10.1" "pyyaml==6.0.2" "uvicorn==0.34.0"
COPY server ./server
COPY db ./db
COPY live_writer ./live_writer
