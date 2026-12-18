FROM python:3.12-slim
RUN pip install --no-cache-dir "paho-mqtt>=2.1"
WORKDIR /sim
COPY simulate.py .
ENTRYPOINT ["python", "simulate.py"]
