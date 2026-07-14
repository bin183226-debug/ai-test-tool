# 🤖 AI Test Tool

基于 **大模型 (LLM)** 的智能测试辅助工具，实现从 API 文档到可执行测试用例的自动化生成。

## 📌 项目亮点

- **AI 测试用例生成**：输入 API 文档（自然语言/Swagger），自动生成结构化 Pytest 测试用例
- **AI 测试数据构造**：根据接口字段定义，智能生成边界值、异常值等测试数据
- **AI 缺陷分析**：解析测试失败日志，定位根因并给出修复建议
- **Prompt Engineering**：精心设计的提示词模板，确保输出结构化、可执行
- **多 LLM 支持**：兼容 OpenAI / Claude / 本地模型，支持 Demo 离线模式

## 🏗️ 项目结构

```
ai-test-tool/
├── core/
│   ├── __init__.py
│   ├── llm_client.py          # LLM 客户端（多 provider 适配）
│   ├── test_generator.py      # 测试用例生成器（核心）
│   ├── test_data_generator.py # 测试数据构造器
│   ├── defect_analyzer.py     # 缺陷分析器
│   └── swagger_parser.py      # Swagger/OpenAPI 文档解析
├── prompts/
│   ├── test_case_prompt.py    # 测试用例生成提示词模板
│   ├── test_data_prompt.py    # 测试数据构造提示词模板
│   └── defect_prompt.py       # 缺陷分析提示词模板
├── examples/
│   ├── api_doc_sample.json    # 示例 API 文档
│   └── error_log_sample.txt   # 示例错误日志
├── output/                    # 生成的测试用例输出目录
├── tests/
│   └── test_core.py           # 工具自身的单元测试
├── main.py                    # CLI 入口
├── requirements.txt
└── README.md
```

## 🚀 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. Demo 模式（无需 API Key）

```bash
# 使用内置 Demo 模式，无需配置 LLM API
python main.py generate --input examples/api_doc_sample.json --demo
```

### 3. 接入 LLM

```bash
# 使用 OpenAI
export OPENAI_API_KEY="sk-xxx"
python main.py generate --input examples/api_doc_sample.json --provider openai

# 使用 Claude
export ANTHROPIC_API_KEY="sk-ant-xxx"
python main.py generate --input examples/api_doc_sample.json --provider claude
```

## 📖 核心功能

### 功能一：AI 测试用例生成

输入 API 文档 → 输出可执行的 Pytest 测试代码

```
输入: GET /api/users/{id} - 根据ID获取用户信息
输出:
  - 正常场景：有效ID返回200及完整字段
  - 异常场景：无效ID返回404
  - 边界值：ID=0, ID=负数, ID=超大值
  - 参数校验：缺少ID、ID类型错误
```

### 功能二：AI 测试数据构造

根据接口字段自动生成测试数据集：

```
字段 email → 正常值/边界值/异常值:
  ✅ "user@example.com"
  ✅ "a@b.c"（最小合法邮箱）
  ❌ ""（空字符串）
  ❌ "not-an-email"（格式错误）
  ❌ "a@.com"（缺少域名）
```

### 功能三：AI 缺陷分析

输入失败日志 → 输出根因分析 + 修复建议

```
输入: AssertionError: status_code 400 != 201
输出:
  根因: 请求体缺少必填字段 'email'
  修复: 在 test payload 中添加有效的 email 字段
  建议: 增加参数校验的前置断言，避免因前置条件失败导致误判
```

## 📊 可验证指标

| 指标 | 数值 | 说明 |
|------|------|------|
| 代码覆盖率 | **85%** | pytest-cov 实测，未覆盖部分为真实 LLM API 调用分支 |
| 生成用例可执行率 | **89%** | 9 个测试函数直接运行在真实 API 上，8 个通过 |
| 结构化输出校验成功率 | **100%** | Pydantic 对合法/非法输入的 7 项校验全部正确 |
| 单元测试 | **23 passed** | 覆盖 LLM 客户端、三个生成器、Swagger 解析、Pydantic 校验 |

详见 [METRICS.md](METRICS.md)

## 🛠️ 技术栈

- **Python 3.9+**
- **OpenAI API / Anthropic Claude API** - 大模型调用
- **LangChain** - LLM 编排与 Prompt 管理（可选）
- **Pydantic** - 结构化输出校验
- **JSONPath** - Swagger 文档解析
- **Rich** - 终端美化输出

## 📝 License

MIT
