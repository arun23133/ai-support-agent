FROM python:3.12-slim

WORKDIR /app
COPY ai_support_agent ./ai_support_agent
COPY pyproject.toml README.md ./

# No dependencies to install: standard library only.
RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

EXPOSE 8766
HEALTHCHECK --interval=30s --timeout=3s \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8766/health')"

CMD ["python3", "-m", "ai_support_agent", "serve", "--host", "0.0.0.0", "--port", "8766"]
