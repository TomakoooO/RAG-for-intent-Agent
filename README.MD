# 养老规划 Agent

这是一个面向养老规划场景的智能问答项目，入口是 `run.py`。系统会结合数据库查询、金融公式计算、规则引擎、RAG 检索和大模型规划能力，对客户经理的自然语言问题进行自动分析，并返回最终答案。

## 项目做了什么

- 支持客户基础信息查询、行为偏好分析、退休测算、养老金缺口计算、产品推荐和养老建议书生成。
- 使用 RAG + LLM 的方式做多意图识别，降低纯 LLM 分类不稳定的问题。
- 使用 Text2SQL 访问 MySQL，只按需查询目标数据，不把全量数据拉到本地。
- 使用规则引擎完成确定性的金融计算和资产配置，保证数值题稳定可控。
- 使用会话上下文管理区分“观点”和“假设”，让后续问题可以继承有效上下文。

## 技术栈

- Python 3.12
- MySQL + `pymysql`
- LLM 调用：One API + `requests`
- 向量检索：FAISS
- 中文嵌入模型：`BAAI/bge-small-zh-v1.5`
- RAG 语料生成与检索
- ReAct 风格 Agent 执行链
- 单元测试：`unittest`

## 核心能力

- `DB_Query_Base`：客户基础信息单表查询
- `DB_Query_Action`：客户行为表单表查询
- `DB_Query_Join`：基础表与行为表联查
- `Math_Calculate`：退休年龄、退休支出、养老金缺口、终值等计算
- `Behavior_Predict`：根据历史行为预测最可能购买的产品
- `Asset_Allocation`：根据风险等级和养老目标生成配置方案
- `Proposal_Generate`：生成养老规划建议书

## 系统架构

- `run.py`
  - 命令行入口，接收用户问题，加载会话上下文，调用 Agent，最终只输出答案
- `route/agent_executor.py`
  - 多意图规划、工具调度、ReAct 执行循环、答案收口
- `route/intent_rag.py`
  - 使用 FAISS 和嵌入模型做相似度检索，提供候选意图
- `route/text2sql.py`
  - 基于意图动态裁剪 schema，生成安全只读 SQL 并执行
- `route/tools_registry.py`
  - 统一维护工具定义和处理函数
- `calculate/`
  - 封装退休、金融、行为分析、资产配置等确定性业务能力
- `session_context.py`
  - 管理会话记忆、观点继承、历史上下文构造
- `knowledge/`
  - 维护政策、公式、产品库和默认假设
- `data/`
  - 存放意图语料、FAISS 索引和元信息

## 一次完整询问流程

下面是系统处理一个问题时的完整链路：

1. 用户在命令行输入问题，例如：

```bash
python run.py "客户V500001在退休时最低需要积攒多少钱？"
```

2. `run.py` 读取问题文本，并从会话文件中加载历史上下文。

3. `agent_executor.py` 先做安全检查，拦截删除、修改、新增等危险数据库请求。

4. `intent_rag.py` 用用户问题去 FAISS 中检索最相近的语料，召回 top-k 候选意图。

5. LLM 结合：
   - 当前问题
   - RAG 检索结果
   - few-shot 样例
   - 知识包提示词
   
   输出结构化规划结果，包括：
   - `intents`
   - `execution_plan`
   - `required_tools`
   - `required_knowledge`
   - `entities`

6. `agent_executor.py` 对规划结果做归一化，并结合规则对高价值题型进行兜底修正。

7. Agent 按规划调用对应工具：
   - 查数据库问题走 `execute_text2sql`
   - 数值题走 `calculate/` 下的公式工具
   - 配置题走资产配置工具
   - 建议书题走汇总与生成逻辑

8. 工具执行结果回灌给 Agent，Agent 再决定是否继续调用下一个工具。

9. 当执行计划完成后，系统对答案做压缩和格式规范化，只输出最终结果到标准输出。

## RAG 意图识别流程

- 先基于现有大意图构造扩展语料
- 将语料整理为 `query + intent` 结构
- 使用 `BAAI/bge-small-zh-v1.5` 将 query 转成向量
- 使用 FAISS 建立向量索引
- 用户提问时先召回最相似样本，再将候选意图注入规划器
- 最终由 LLM 完成多意图规划、工具选择和实体抽取

这样做的好处是：

- 比纯 LLM 分类更稳定
- 可以复用已有样例语料
- 对口语化改写更鲁棒
- 还能保留 LLM 在多意图规划和实体抽取上的优势

## 环境变量

项目通过根目录 `.env` 读取运行配置，建议先复制一份示例文件：

```powershell
Copy-Item .env.example .env
```

然后填写你的实际配置。

### 数据库相关

- `TASK2_DB_HOST`
- `TASK2_DB_PORT`
- `TASK2_DB_USER`
- `TASK2_DB_PASSWORD`
- `TASK2_DB_NAME`
- `TASK2_BASE_TABLE`
- `TASK2_ACTION_TABLE`

### LLM 相关

- `ONE_API_URL`
- `ONE_API_KEY`
- `ONE_API_MODEL`

### HuggingFace 相关

- `HF_ENDPOINT`
- `HF_HUB_DISABLE_SYMLINKS`
- `HF_HUB_DISABLE_SYMLINKS_WARNING`

## 启动前准备

1. 安装 Python 3.12
2. 安装依赖
3. 准备本地 MySQL 数据库
4. 配置 `.env`
5. 如果首次运行 RAG，需要保证机器能下载嵌入模型

## 安装依赖

在项目根目录执行：

```bash
pip install -r requirements.txt
```

## 启动项目

### 方式一：直接命令行运行

在项目根目录执行：

```bash
python run.py "客户V500001现在年龄多大？"
```

### 方式二：PowerShell 中逐步运行

```powershell
cd d:\AppData\code\pycharm\zsyh
python run.py "客户V500001未来一个星期内最可能购买什么产品？"
```

## 常见问题

### 1. 提示缺少数据库环境变量

- 先确认根目录存在 `.env`
- 再确认 `.env` 中的 `TASK2_DB_*` 都已填写

### 2. 提示缺少 `ONE_API_KEY`

- 在 `.env` 中配置 `ONE_API_KEY`
- 当前项目已经改为从 `.env` 读取，不再在代码里硬编码 key

### 3. RAG 首次加载较慢

- 首次需要下载嵌入模型并构建索引
- 后续会直接复用 `data/intent_index.faiss`

### 4. 本地与题目示例答案不一致

- 先检查本地数据库中的样例数据是否和题目口径一致
- 本地造数不同，数值题结果自然也会不同

## 一个最小可运行示例

```bash
python run.py "客户V500001现在年龄多大？"
python run.py "客户V500001距离退休还有多久？"
python run.py "客户V500001在退休时最低需要积攒多少钱？"
python run.py "请为客户V500001生成养老规划建议书"
```

## 项目特点总结

- 查询类问题尽量走 SQL，不浪费 token
- 数值类问题尽量走确定性公式工具，避免 LLM 幻觉
- 意图识别引入 RAG，提高分类稳定性
- 多意图问题支持规划后串行调用多个工具
- 通过会话上下文支持“观点继承、假设不继承”
- 输出端只返回最终答案，符合比赛要求
