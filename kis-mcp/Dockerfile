FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir .

# 플랫폼이 PORT 를 주입한다. 서버가 읽어서 바인딩한다.
EXPOSE 8000
CMD ["kis-mcp"]
