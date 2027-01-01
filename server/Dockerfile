FROM python:3.12
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir --no-deps --find-links=. websockets==15.0.1
CMD ["python", "-Bu", "relay.py"]
