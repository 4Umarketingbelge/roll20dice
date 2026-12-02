FROM python:3.12-slim
WORKDIR /app
COPY dice.py bot.py ./
RUN useradd --system --uid 10001 botuser
USER botuser
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
CMD ["python", "bot.py"]
