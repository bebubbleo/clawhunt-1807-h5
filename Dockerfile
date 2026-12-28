FROM python:3.12-slim
WORKDIR /app
COPY app.py ./
ENV PORT=1807
EXPOSE 1807
CMD ["python3", "app.py"]
