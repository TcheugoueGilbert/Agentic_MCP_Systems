FROM python:3.12-slim
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PYTHONPATH=/app/src MPLBACKEND=Agg
USER app
CMD ["python", "-m", "agentic_mcp", "attacks"]
