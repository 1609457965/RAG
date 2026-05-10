# 企业资料 RAG 问答系统

这是一个可本地运行的企业知识库问答系统原型。当前按你的要求使用：

- 开源项目文档：[1Panel-dev/MaxKB-docs](https://github.com/1Panel-dev/MaxKB-docs)
- 中文数据集：[0xDing/wikipedia-cn-20230720-filtered](https://huggingface.co/datasets/0xDing/wikipedia-cn-20230720-filtered)

你也可以把公司制度、项目手册、FAQ、流程说明等资料上传或放进 `data/documents/`，系统会自动解析、切片、建立检索索引，并在回答时返回引用来源。

## 功能

- 支持上传资料并入库：`.txt`、`.md`、`.pdf`、`.docx`、`.xlsx`、`.csv`、`.pptx`
- 本地知识库检索：无需 GPU，默认使用本地 TF-IDF 字符 ngram 索引
- 大模型问答：支持 OpenAI / DeepSeek / 通义千问等 OpenAI-compatible API
- 来源引用：回答后显示命中的文件、页码/章节和原文片段
- 无依据保护：没有配置大模型时也能返回检索结果，便于排查资料是否命中
- 可持续添加资料：后续直接上传文件或放入 `data/documents/` 后重新导入

## 快速启动（Docker，推荐）

```bash
git clone https://github.com/1609457965/RAG.git
cd RAG
cp .env.example .env
# 编辑 .env 填入 LLM_API_KEY
docker compose up -d
```

打开 http://localhost:8000

**GPU 加速：**
```bash
docker compose --profile gpu up -d
```

## 本地开发启动

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt sentence-transformers faiss-cpu
Copy-Item .env.example .env
python -m app.main
```

## 配置大模型

编辑 `.env`：

```env
LLM_API_KEY=你的_API_KEY
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-chat
```

如果使用 OpenAI：

```env
LLM_BASE_URL=https://api.openai.com
LLM_MODEL=gpt-4o-mini
```

如果暂时不填 `LLM_API_KEY`，系统仍然可以检索知识库，并返回相关资料片段。

## 添加资料的两种方式

方式一：网页上传

1. 打开首页
2. 点击“上传资料”
3. 选择 PDF、Word、Excel、PPT、Markdown 等文件
4. 上传完成后直接提问

方式二：放进本地资料目录

```powershell
Copy-Item "你的资料.pdf" .\data\documents\
python scripts\ingest_folder.py
```

## 推荐测试问题

当前已导入 MaxKB 文档和中文维基样本，可以先问：

```text
MaxKB 如何创建知识库？
MaxKB 支持哪些模型供应商？
昭通机场是什么时候恢复通航的？
```

## 指定开源项目和数据集

如果需要重新准备 MaxKB 文档：

```powershell
python scripts\prepare_maxkb_docs.py
```

如果需要重新下载中文维基数据集样本：

```powershell
python scripts\download_wikipedia_cn.py --limit 1000
```

这个 Hugging Face 数据集约 254,547 行，完整文件约 524MB。当前脚本默认下载前 1000 条，适合本地演示；如果你要全量导入，可以把 `--limit` 改大，但本地 TF-IDF 索引会明显变慢。

## 项目结构

```text
F:\rag
├── app/                    # FastAPI 后端
├── data/
│   ├── documents/          # 你后续可自行放资料
│   ├── uploads/            # 网页上传的资料
│   ├── index/              # 检索索引
│   └── rag.sqlite3         # 本地数据库
├── scripts/
│   └── ingest_folder.py    # 批量导入 data/documents
├── static/                 # 前端页面
├── tests/                  # 基础测试
├── .env.example
└── requirements.txt
```

## 安全提醒

真实公司资料不要上传到公开 GitHub。建议先用脱敏资料测试，删除客户名称、合同金额、手机号、身份证、账号密码等敏感信息。企业内部正式使用时，需要补充登录鉴权、部门权限、操作审计和数据备份。
