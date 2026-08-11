# 📊 项目可验证指标

## 1. 代码覆盖率（pytest-cov）

```
29 passed, 85% coverage

Name                          Stmts   Miss  Cover
-----------------------------------------------------------
core/schemas.py                  40      0   100%
core/test_data_generator.py      94      5    95%
core/test_generator.py           94      9    90%
core/swagger_parser.py           52      8    85%
core/defect_analyzer.py          67     12    82%
prompts/test_case_prompt.py       6      1    83%
prompts/test_data_prompt.py       6      1    83%
prompts/defect_prompt.py          9      2    78%
core/llm_client.py               67     27    60%
-----------------------------------------------------------
TOTAL                           435     65    85%
```

> 未覆盖的代码主要是 OpenAI/Claude 真实 API 调用分支（需要 API Key 才能测试）。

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

## 3. 公网示例 API 兼容结果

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

## 4. 结构化输出校验成功率（Pydantic）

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
| 代码覆盖率 | **85%** | pytest-cov 实测，未覆盖部分为真实 LLM API 调用分支 |
| 确定性端到端执行率 | **100%** | 本地受控 API 上生成并执行 9 个测试，9 个全部通过 |
| 公网示例 API 兼容结果 | **89%** | JSONPlaceholder 上 9 个测试通过 8 个 |
| 结构化输出校验成功率 | **100%** | Pydantic 对合法/非法输入的 7 项校验全部正确 |
| 自动化测试 | **29 passed** | 28 个核心测试 + 1 个完整生成执行链路 E2E |
