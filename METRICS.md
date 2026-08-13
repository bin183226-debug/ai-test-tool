# 📊 项目可验证指标

## 1. 代码覆盖率（pytest-cov）

```
66 passed, 92% coverage

Name                          Stmts   Miss  Cover
-----------------------------------------------------------
core/schemas.py                  42      0   100%
core/code_validator.py           78      7    91%
core/structured_output.py       101      3    97%
core/test_data_generator.py      94      3    97%
core/test_generator.py          160     10    94%
core/swagger_parser.py           52      8    85%
core/defect_analyzer.py          65     10    85%
prompts/repair_prompt.py          4      0   100%
prompts/test_case_prompt.py       6      1    83%
prompts/test_data_prompt.py       6      1    83%
prompts/defect_prompt.py          9      2    78%
core/llm_client.py              168     20    88%
-----------------------------------------------------------
TOTAL                           785     65    92%
```

> OpenAI/Claude 使用 Mock SDK 覆盖请求参数、超时、重试和限流；测试不需要
> API Key，也不会产生模型调用费用。

---

## 2. 确定性端到端可执行率

`tests/test_e2e.py` 使用标准库在随机本地端口启动受控 API，随后执行完整链路：

```
CLI 读取 API 文档
  -> 生成 Pytest 文件和 conftest.py
  -> 独立 Pytest 子进程加载 api fixture
  -> 发起真实 HTTP 请求
  -> 9 个生成测试全部通过
```

实测结果：

```
9 collected, 9 passed — 确定性端到端执行率 100%
```

测试不依赖公网；只有生成、fixture 加载、Base URL 配置、HTTP 请求和业务断言
全部正常时才会通过。

---

## 3. 生成校验与自动修复闭环

自动化测试覆盖以下故障路径：

- Python 语法错误被 AST/编译阶段拦截并自动修复
- 文件操作、系统命令、动态执行和额外网络客户端被安全规则拦截
- Pytest 断言失败输出反馈给 LLM，修复后重新执行通过
- 受限子进程超时会被强制终止并生成可序列化报告
- 修复次数耗尽时不保存生成代码，只保存失败报告

`core/code_validator.py` 覆盖率为 **91%**，修复 Prompt 覆盖率为 **100%**。

---

## 4. 确定性 Bug 回归

- 测试数据终端展示不再修改原对象，生成 JSON 中 4/4 个 `scenario` 标签保留
- 测试用例汇总根据实际用例重算；Demo 数据从错误的 `3/3/1` 修正为
  `P0=4, P1=3, P2=0`
- Windows GBK 父进程环境下 CLI 可正常输出中文和 emoji，不再出现
  `UnicodeEncodeError`

---

## 5. LLM 调用可靠性 Mock

`tests/test_llm_client.py` 的 22 项测试覆盖：

- OpenAI/Claude SDK 初始化时传入请求超时并关闭 SDK 内置重试
- 两个 Provider 的消息参数、模型参数及响应文本提取
- 超时、连接类错误、HTTP 429 与 5xx 重试，HTTP 400 不重试
- `Retry-After` 退避和最大等待限制
- 客户端最小请求间隔限流
- Markdown JSON、说明文字、BOM、括号字符串与尾随逗号修复
- JSON 解析失败或 Pydantic Schema 失败后的模型修复
- 结构化修复重试耗尽后抛出明确异常

```
22 passed — 0 次真实 OpenAI/Claude 请求
```

---

## 6. 公网示例 API 兼容结果

将 Demo 模式生成的 7 个测试用例（9 个测试函数，含参数化）直接运行在 JSONPlaceholder 真实 API 上：

```
9 collected, 8 passed, 1 failed — 可执行率 89%

PASSED  TC-001  获取用户列表-正常场景
PASSED  TC-002  获取用户详情-有效ID [1]
PASSED  TC-002  获取用户详情-有效ID [5]
PASSED  TC-002  获取用户详情-有效ID [10]
PASSED  TC-003  获取用户详情-无效ID
PASSED  TC-004  创建用户-正常场景
FAILED  TC-005  创建用户-缺少必填字段（JSONPlaceholder 不校验字段，始终返回 201）
PASSED  TC-006  更新用户信息
PASSED  TC-007  删除用户
```

> TC-005 失败原因是 JSONPlaceholder 为假 API，不会校验请求体是否缺少字段（始终返回 201），不是生成代码的问题。在真实业务 API 上该用例可正常执行。

---

## 7. 结构化输出校验成功率（Pydantic）

对三种输出类型分别进行合法数据 + 异常数据的校验测试：

```
校验项                                          结果
────────────────────────────────────────────────────
合法测试用例数据通过校验                          PASS
缺少必填字段（id/method/endpoint）被拦截          PASS
字段类型错误（expected_status="不是数字"）被拦截   PASS
合法测试数据通过校验                              PASS
缺少 test_data_sets 被拦截                        PASS
合法缺陷分析数据通过校验                          PASS
缺少 root_cause 被拦截                            PASS
────────────────────────────────────────────────────
总测试: 7 | 通过: 7 | 失败: 0 | 校验成功率: 100%
```

---

## 简历可写的指标

| 指标 | 数值 | 说明 |
|------|------|------|
| 代码覆盖率 | **92%** | pytest-cov 实测，LLM 客户端 88%、结构化输出组件 97% |
| 确定性端到端执行率 | **100%** | 本地受控 API 上生成并执行 9 个测试，9 个全部通过 |
| 公网示例 API 兼容结果 | **89%** | JSONPlaceholder 上 9 个测试通过 8 个 |
| 结构化输出校验成功率 | **100%** | Pydantic 对合法/非法输入的 7 项校验全部正确 |
| 自动化测试 | **66 passed** | 含 22 项 LLM Mock 可靠性测试和完整闭环 E2E |
