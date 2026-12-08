FROM python:3.12-slim
WORKDIR /app
ENV EINVOICE_RULES_DIR=/app/rules PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY einvoice ./einvoice
# download and compile the official EN 16931 / Peppol rules into the image
RUN python -m einvoice fetch-rules
EXPOSE 8000
CMD ["uvicorn", "einvoice.api:app", "--host", "0.0.0.0", "--port", "8000"]
