FROM python:3.11-slim

WORKDIR /app

# Cài thư viện trước để tận dụng layer cache khi chỉ sửa code
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Chép mã nguồn backend
COPY . .

# Chuẩn hóa xuống dòng LF cho entrypoint.sh và tạo thư mục chứa SQLite
RUN sed -i 's/\r$//' /app/entrypoint.sh \
    && chmod +x /app/entrypoint.sh \
    && mkdir -p /app/db

EXPOSE 8000
ENTRYPOINT ["/app/entrypoint.sh"]