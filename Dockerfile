FROM python:3.11-slim

LABEL org.opencontainers.image.title="企业资料 RAG 问答系统"
LABEL org.opencontainers.image.description="基于 BGE-M3 + FAISS + DeepSeek 的企业知识库问答系统"

ENV PYTHONUNBUFFERED=1
ENV HF_HOME=/app/models/hf
ENV TORCH_HOME=/app/models/torch

WORKDIR /app

# Install system deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install PyTorch CPU (override with CUDA image if GPU needed)
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt sentence-transformers faiss-cpu

# Copy application
COPY app/ ./app/
COPY static/ ./static/
COPY scripts/ ./scripts/
COPY .env.example .

# Create data directories
RUN mkdir -p data/documents data/uploads data/index models

# Pre-download embedding models
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-m3', device='cpu')" && \
    python -c "from sentence_transformers import CrossEncoder; CrossEncoder('BAAI/bge-reranker-base', device='cpu')"

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
