FROM python:latest
WORKDIR /app
COPY . /app
ENV DB_PASSWORD=supersecretpassword
RUN pip install -r requirements.txt
EXPOSE 5000
CMD ["python", "app.py"]
