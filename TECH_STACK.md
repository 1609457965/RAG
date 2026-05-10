# 企业资料 RAG 问答系统 — 技术栈详解

## 一、系统架构

```
┌─────────────────────────────────────────────────────────────────┐
│                        前端 (static/)                            │
│              HTML5 + CSS3 + Vanilla JavaScript                   │
│              文件上传 · 资料列表 · 问答对话 · 来源展示             │
└──────────────────────────────┬──────────────────────────────────┘
                               │ HTTP (REST API)
┌──────────────────────────────▼──────────────────────────────────┐
│                      后端 (app/)                                 │
│                         FastAPI                                  │
│           Python 异步 Web 框架，OpenAPI 自动文档                   │
└───────┬──────────────┬──────────────┬──────────────┬────────────┘
        │              │              │              │
   ┌────▼────┐   ┌─────▼──────┐  ┌───▼────┐  ┌─────▼──────┐
   │ 文档解析 │   │  切片引擎   │  │  检索  │  │  LLM 问答  │
   │ text_   │   │ ingestion  │  │retrieval│  │   llm.py   │
   │extractors│  │   .py      │  │  .py    │  │            │
   └────┬────┘   └─────┬──────┘  └───┬────┘  └─────┬──────┘
        │              │              │              │
        │         ┌────▼────┐   ┌─────▼──────┐       │
        │         │ SQLite  │   │  FAISS +   │       │
        │         │ (资料库) │   │ BGE-M3 +   │       │
        │         └─────────┘   │ Reranker   │       │
        │                       └────────────┘       │
        │                                     ┌──────▼──────┐
        │                                     │  DeepSeek   │
        │                                     │  OpenAI API │
        │                                     └─────────────┘
```

## 二、核心技术栈一览

| 层级 | 技术 | 版本 | 用途 |
|------|------|------|------|
| Web 框架 | FastAPI | 0.115.6 | 后端 API（RESTful） |
| ASGI 服务器 | Uvicorn | 0.34.0 | 运行 FastAPI 应用 |
| 数据库 | SQLite | 内置 | 文档/片段/反馈元数据存储 |
| 配置管理 | Pydantic-Settings | 2.7.1 | .env 环境变量加载 |
| 配置解析 | Python-dotenv | 1.0.1 | .env 文件读取 |
| HTTP 客户端 | httpx | 0.28.1 | 调用 LLM API（异步） |
| 表单解析 | python-multipart | 0.0.20 | 文件上传处理 |

## 三、文档解析引擎

支持 7 种办公文档格式，全部离线解析：

| 格式 | 解析库 | 版本 | 说明 |
|------|--------|------|------|
| `.pdf` | pypdf | 5.1.0 | PDF 文本提取 |
| `.docx` | python-docx | 1.1.2 | Word 文档解析 |
| `.xlsx` / `.xls` | openpyxl | 3.1.5 | Excel 表格解析 |
| `.pptx` | python-pptx | 1.0.2 | PowerPoint 幻灯片解析 |
| `.txt` | Python 内置 | — | 纯文本读取 |
| `.md` | Python 内置 | — | Markdown 文件读取 |
| `.csv` | Python 内置 | — | CSV 表格读取 |

**解析流程：**
```
文件 → 识别格式 → 提取文本单元(TextUnit) → 保留页码/章节 → 分词切片
```

## 四、文本切片引擎

自研切片逻辑，位于 `app/ingestion.py`：

- **切片大小**：350 字符（`CHUNK_SIZE`）
- **重叠窗口**：50 字符（`CHUNK_OVERLAP`）
- **智能分段**：优先按自然段落切分，超长段落按字符滑动窗口
- **Markdown 感知**：保留 `#` 标题层级作为 `section` 元数据
- **去重机制**：SHA256 文件哈希，避免重复入库

```
原文段落 → split("\n") → 按段落聚合 → 超长截断(350字+50重叠) → 存入 SQLite
```

## 五、向量检索 — 两阶段管线

### 第一阶段：召回（GPU 加速）

| 组件 | 技术 | 说明 |
|------|------|------|
| Embedding 模型 | **BAAI/bge-m3** | 1024 维，支持中英多语言，32K 上下文 |
| 加载框架 | **sentence-transformers** 5.4.1 | HuggingFace 模型统一接口 |
| 推理后端 | **PyTorch** 2.6.0+cu124 | GPU (CUDA 12.4) 加速 |
| GPU | NVIDIA GeForce RTX 3050 Laptop (4GB) | 编码速度 ~1.5 batch/s |
| 查询指令前缀 | `为这个句子生成表示以用于检索相关文章：` | BGE-M3 指令感知编码 |
| 向量索引 | **FAISS** 1.13.2 (IndexFlatIP) | 内积索引 = 余弦相似度 |
| 归一化 | L2 Normalization | 保证内积 = 余弦相似度 |
| 召回数量 | Top 30 | 送入精排阶段 |

### 第二阶段：精排（Cross-Encoder Reranker）

| 组件 | 技术 | 说明 |
|------|------|------|
| Reranker 模型 | **BAAI/bge-reranker-base** | Cross-Encoder，联合编码查询-文档对 |
| 加载框架 | **sentence-transformers** (CrossEncoder) | 直接输出 0~1 相关度分数 |
| 推理设备 | CPU | 4GB 显存放不下两个模型 |
| 精排数量 | Top 30 → Top 5 | FAISS 召回 30 条，精排取 Top 5 |
| 分数范围 | **0.85 ~ 1.00** | 强语义匹配得分 |

### 检索评分对比

| 阶段 | 模型 | 最高分 | 说明 |
|------|------|--------|------|
| 第一阶段 | BGE-M3 (Bi-Encoder) | ~0.47 | 余弦相似度，查询-文档独立编码 |
| 第二阶段 | BGE-Reranker (Cross-Encoder) | **0.85~1.00** | 联合编码，精确语义匹配 |

## 六、混合评分算法（备用）

在 Cross-Encoder Reranker 出现兼容性问题时使用：

```
最终分数 = 0.55 × 语义相似度(BGE-M3余弦) + 0.45 × 关键词重叠度(字符bigram Jaccard)
```

- 关键词匹配：中文字符 bigram 分词 + Jaccard 相似度
- 适用场景：GPU 不可用或 Reranker 加载失败时自动降级

## 七、大模型问答

| 组件 | 技术 | 说明 |
|------|------|------|
| API 协议 | OpenAI-compatible | 兼容 DeepSeek / OpenAI / 通义千问 / Qwen |
| 默认模型 | **DeepSeek Chat** | 高性价比中文大模型 |
| 调用方式 | httpx AsyncClient | 异步 HTTP，60s 超时 |
| System Prompt | 企业知识库助手角色定义 | 严格基于资料回答，避免幻觉 |
| Temperature | 0.2 | 低温度保证答案稳定 |
| 来源引用 | `[1]` `[2]` 标注 | 回答中标注资料依据 |

**无 LLM 降级模式：** 未配置 API Key 时，直接返回检索到的原文片段，便于排查资料是否命中。

## 八、数据存储

### SQLite 数据库 (`data/rag.sqlite3`)

```sql
-- 文档表
documents (
    id INTEGER PRIMARY KEY,
    filename TEXT,          -- 文件名
    stored_path TEXT,       -- 存储路径
    content_hash TEXT,      -- SHA256 去重哈希
    status TEXT,            -- ready / error
    chunks_count INTEGER,   -- 切片数量
    error TEXT,             -- 错误信息
    created_at DATETIME
)

-- 切片表
chunks (
    id INTEGER PRIMARY KEY,
    document_id INTEGER,    -- 关联文档
    chunk_index INTEGER,    -- 切片序号
    text TEXT,              -- 切片文本
    source TEXT,            -- 来源文件名
    page TEXT,              -- 页码
    section TEXT,           -- 章节标题
    FOREIGN KEY (document_id) REFERENCES documents(id)
)

-- 用户反馈表
feedback (
    id INTEGER PRIMARY KEY,
    question TEXT,
    answer TEXT,
    rating INTEGER,         -- 1 点赞 / 0 中性 / -1 点踩
    comment TEXT,
    created_at DATETIME
)
```

### FAISS 向量索引 (`data/index/`)

```
faiss.index         — FAISS IndexFlatIP 二进制索引 (~11MB)
chunk_ids.npy       — 切片 ID 映射数组
model_ready.sentinel — 索引就绪标记
```

### 本地文件存储

```
data/documents/     — 批量导入的资料
data/uploads/       — 网页上传的资料
```

## 九、Python 依赖清单

| 包名 | 版本 | 用途 |
|------|------|------|
| fastapi | 0.115.6 | Web 框架 |
| uvicorn[standard] | 0.34.0 | ASGI 服务器 |
| python-multipart | 0.0.20 | 文件上传 |
| pydantic-settings | 2.7.1 | 配置管理 |
| python-dotenv | 1.0.1 | 环境变量 |
| httpx | 0.28.1 | HTTP 客户端 |
| numpy | 2.2.1 | 数值计算 |
| scikit-learn | 1.6.0 | TF-IDF 检索（已弃用，保留备用） |
| joblib | 1.4.2 | 模型序列化（已弃用） |
| sentence-transformers | 5.4.1 | Embedding + Reranker 模型加载 |
| torch | 2.6.0+cu124 | GPU 深度学习推理 |
| faiss-cpu | 1.13.2 | 向量相似度搜索 (IndexFlatIP) |
| transformers | 5.8.0 | HuggingFace 模型底层库 |
| tokenizers | 0.22.2 | 分词器 |
| pypdf | 5.1.0 | PDF 解析 |
| python-docx | 1.1.2 | Word 解析 |
| openpyxl | 3.1.5 | Excel 解析 |
| python-pptx | 1.0.2 | PPT 解析 |
| pytest | 8.3.4 | 测试框架 |

## 十、运行环境

| 环境 | 技术 | 说明 |
|------|------|------|
| 操作系统 | Windows 11 Home China 10.0.26200 | — |
| Python 版本 | 3.11 | Conda 环境 |
| 包管理器 | Conda 24.9.2 + pip | 环境隔离 |
| 环境位置 | `F:\conda\envs\rag` | 全在 F 盘 |
| CUDA 版本 | 12.4 | RTX 3050 Laptop GPU (4GB VRAM) |
| CPU 编码 | Intel CPU | BGE-Reranker 回退推理 |

## 十一、前端技术

| 技术 | 说明 |
|------|------|
| HTML5 | 语义化单页应用 |
| CSS3 | 响应式布局，企业级 UI |
| Vanilla JavaScript | 零依赖，Fetch API 异步通信 |
| 文件上传 | FormData + 多文件并发 |
| Markdown 渲染 | 纯文本展示 + 来源折叠面板 |

## 十二、数据集

| 数据集 | 来源 | 数量 | 用途 |
|--------|------|------|------|
| MaxKB 官方文档 | GitHub: 1Panel-dev/MaxKB-docs (v2) | 92 篇 Markdown | 企业知识库平台文档问答 |
| 中文维基百科 | HuggingFace: 0xDing/wikipedia-cn-20230720-filtered | 1000 条样本 | 中文百科知识检索 |
| 企业制度示例 | 本地脱敏示例 | 1 篇 | 企业制度问答测试 |
| 用户个人资料 | 用户自上传 | cv.md 等 | 个人资料问答 |

## 十三、周边工具

| 工具 | 用途 | 部署位置 |
|------|------|---------|
| **MaxKB** (Docker) | 企业级知识库平台，备用方案 | `http://127.0.0.1:8080` |
| Docker Desktop | 容器运行时 | 安装在 C 盘，数据迁移到 `F:\DockerData` |
| Git Bash | Unix 风格命令行 | Windows 下运行 bash 脚本 |
| Conda (miniana) | Python 环境管理 | `D:\anaconda3\miniana`，envs/pkg 迁移到 F 盘 |

## 十四、缓存目录规划

所有缓存永久指向 F 盘：

| 缓存类型 | 目录 | 环境变量 |
|---------|------|---------|
| HuggingFace 模型 | `F:\hf-cache` | `HF_HOME` |
| PyTorch 模型 | `F:\torch-cache` | `TORCH_HOME` |
| pip 下载缓存 | `F:\pip-cache` | `PIP_CACHE_DIR` + pip.ini |
| NVIDIA/CUDA | `F:\nvidia-cache` | `CUDA_CACHE_PATH` |
| Conda 环境 | `F:\conda\envs` | conda config envs_dirs |
| Conda 包缓存 | `F:\conda\pkgs` | conda config pkgs_dirs |
| Docker 数据 | `F:\DockerData` | C 盘目录链接 |

## 十五、API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/` | 前端页面 |
| GET | `/api/health` | 健康检查 |
| GET | `/api/stats` | 系统统计（文档数、片段数、LLM 状态） |
| GET | `/api/documents` | 已入库资料列表 |
| POST | `/api/documents/upload` | 文件上传入库 |
| POST | `/api/ingest/source-folder` | 批量导入 data/documents |
| DELETE | `/api/documents/{id}` | 删除资料 |
| POST | `/api/chat` | 问答接口（检索+LLM） |
| POST | `/api/feedback` | 用户反馈 |

## 十六、数据流转

```
┌──────────────────────────────────────────────────────────────────┐
│                         添加资料                                  │
│                                                                  │
│  网页上传 ──→ data/uploads/ ──→ 文档解析 ──→ 文本切片             │
│      │                              │              │              │
│  本地放入 ──→ data/documents/ ──────┘              │              │
│                                                     ▼              │
│                                              SQLite (元数据)       │
│                                                     │              │
│                                                     ▼              │
│                                           FAISS 向量索引           │
│                                           (BGE-M3 GPU 编码)        │
└──────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────┐
│                         用户提问                                  │
│                                                                  │
│  用户问题 ──→ BGE-M3 编码 ──→ FAISS 召回 Top30                   │
│                                    │                             │
│                                    ▼                             │
│                          BGE-Reranker 精排 Top5                   │
│                                    │                             │
│                                    ▼                             │
│                          DeepSeek 大模型生成回答                   │
│                                    │                             │
│                                    ▼                             │
│                          返回答案 + 来源引用 [1][2]                │
└──────────────────────────────────────────────────────────────────┘
```

## 十七、项目文件结构

```
F:\rag\
├── app/                        # FastAPI 后端
│   ├── __init__.py
│   ├── main.py                 # API 路由 + FastAPI 应用入口
│   ├── config.py               # 配置管理（Pydantic Settings）
│   ├── db.py                   # SQLite 数据库连接与初始化
│   ├── ingestion.py            # 文档入库、切片、去重
│   ├── retrieval.py            # FAISS 向量检索 + Reranker 精排
│   ├── llm.py                  # LLM API 调用（OpenAI 兼容）
│   └── text_extractors.py      # 多格式文档解析（PDF/Word/Excel/PPT）
├── data/                       # 本地数据
│   ├── documents/              # 批量导入的资料源
│   ├── uploads/                # 网页上传的文件
│   ├── index/                  # FAISS 向量索引文件
│   └── rag.sqlite3             # 元数据数据库
├── static/                     # 前端
│   ├── index.html              # 主页面
│   ├── app.js                  # 前端逻辑（含 SSE 流式）
│   └── style.css               # 样式
├── scripts/                    # 实用脚本
│   ├── ingest_folder.py        # 批量导入 data/documents
│   ├── prepare_maxkb_docs.py   # 复制 MaxKB 文档到资料目录
│   ├── download_wikipedia_cn.py # 下载中文维基样本
│   └── maxkb_import_documents.py # 导入到 MaxKB（备用）
├── tests/                      # 测试
│   └── test_ingestion.py       # 入库功能测试
├── external/                   # 外部数据源
│   └── MaxKB-docs/             # MaxKB 官方文档 (92 篇)
├── maxkb_import/               # MaxKB 上传包
│   ├── maxkb-docs/             # MaxKB 文档包
│   └── wikipedia-cn-sample/    # 维基样本包
├── .env                        # 环境配置（API Key 等）
├── .env.example                # 配置模板
├── requirements.txt            # Python 依赖清单
├── start_server.bat            # 一键启动脚本
├── README.md                   # 项目说明
└── TECH_STACK.md               # 本文档
```
