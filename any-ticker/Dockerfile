FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml requirements.txt LICENSE README.md ./
COPY edgarval ./edgarval
RUN pip install --no-cache-dir .
COPY adapter.py server.py ./
RUN useradd -m -u 1000 appuser && mkdir -p /app/web_workbooks && chown -R appuser:appuser /app
USER appuser
ENV PORT=7860 MODEL_OUTPUT_DIR=/app/web_workbooks
EXPOSE 7860
CMD ["python", "server.py"]
