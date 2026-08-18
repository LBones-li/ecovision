# 后端镜像（GPU：CUDA 12.1；模型缓存为进程内内存态，必须单 worker）
FROM pytorch/pytorch:2.5.1-cuda12.1-cudnn9-runtime

WORKDIR /app

COPY backend/ /app/backend/
COPY backend/requirements_docker.txt /app/requirements_docker.txt

RUN pip install --no-cache-dir -r /app/requirements_docker.txt

WORKDIR /app/backend
ENV WASTE_DATABASE_PATH=/app/backend/data/app.db

EXPOSE 8000

# 硬约束：单 worker（模型缓存/训练状态为进程内内存态）
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
