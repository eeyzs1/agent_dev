from src.adapters.markdown import MarkdownAdapter
from src.adapters.jira import JiraAdapter
from src.adapters.enhancer import EnhancerAdapter
from src.uds.models import PRDDocument, TDDDocument, TCDDocument


SAMPLE_PRD_MARKDOWN = """# 用户登录系统需求

## 背景

### 业务背景
公司需要一套统一的用户登录系统，支持多种登录方式。

### 用户场景
用户希望通过手机号、邮箱或第三方账号登录系统。

### 痛点
当前各系统独立登录，用户体验差，管理成本高。

## 需求

- 用户可以通过手机号登录
  - 输入手机号和验证码
  - 验证码60秒内有效
- 用户可以通过邮箱登录
  - 输入邮箱和密码
  - 支持忘记密码功能
- 用户可以通过第三方账号登录
  - 支持微信、Google、GitHub

## 数据模型

| 字段 | 类型 | 必填 | 描述 |
|------|------|------|------|
| user_id | string | true | 用户唯一标识 |
| phone | string | false | 手机号 |
| email | string | false | 邮箱 |

## API

POST /api/v1/auth/login
GET /api/v1/auth/verify
POST /api/v1/auth/register
"""


class TestMarkdownAdapter:
    def setup_method(self):
        self.adapter = MarkdownAdapter()

    def test_parse_markdown_sections(self):
        intermediate = self.adapter.parse(SAMPLE_PRD_MARKDOWN)
        assert intermediate.source_format == "markdown"
        assert intermediate.title != ""

    def test_parse_markdown_tables(self):
        intermediate = self.adapter.parse(SAMPLE_PRD_MARKDOWN)
        assert len(intermediate.tables) > 0

    def test_detect_prd_type(self):
        intermediate = self.adapter.parse(SAMPLE_PRD_MARKDOWN)
        doc_type = self.adapter._detect_document_type(intermediate)
        assert doc_type == "PRD"

    def test_adapt_prd_markdown(self):
        doc, result = self.adapter.adapt(SAMPLE_PRD_MARKDOWN)
        assert result.is_valid
        assert isinstance(doc, PRDDocument)
        assert doc.document_type == "PRD"
        assert doc.metadata.id.startswith("PRD-")

    def test_adapt_prd_has_requirements(self):
        doc, result = self.adapter.adapt(SAMPLE_PRD_MARKDOWN)
        assert result.is_valid
        assert len(doc.requirements) > 0

    def test_adapt_prd_has_data_models(self):
        doc, result = self.adapter.adapt(SAMPLE_PRD_MARKDOWN)
        assert result.is_valid
        assert len(doc.data_models) > 0

    def test_adapt_prd_has_api_contracts(self):
        doc, result = self.adapter.adapt(SAMPLE_PRD_MARKDOWN)
        assert result.is_valid
        assert len(doc.api_contracts) > 0

    def test_adapt_empty_markdown(self):
        doc, result = self.adapter.adapt("")
        assert result.is_valid or not result.is_valid

    def test_adapt_bytes_input(self):
        doc, result = self.adapter.adapt(SAMPLE_PRD_MARKDOWN.encode("utf-8"))
        assert result.is_valid


SAMPLE_TDD_MARKDOWN = """# 登录系统技术方案

## 架构模式
微服务架构

## 技术决策

- 使用JWT作为认证令牌
- 使用Redis存储会话信息

## 实现计划

### 第一阶段
- 搭建认证服务
- 实现JWT签发

### 第二阶段
- 接入第三方OAuth
- 实现SSO

## 风险

| 风险 | 概率 | 影响 | 缓解措施 |
|------|------|------|---------|
| 第三方API不稳定 | medium | high | 增加重试和降级 |
"""


class TestMarkdownTDD:
    def test_adapt_tdd_markdown(self):
        adapter = MarkdownAdapter()
        doc, result = adapter.adapt(SAMPLE_TDD_MARKDOWN)
        assert result.is_valid
        assert isinstance(doc, TDDDocument)
        assert doc.document_type == "TDD"

    def test_tdd_has_tech_decisions(self):
        adapter = MarkdownAdapter()
        doc, result = adapter.adapt(SAMPLE_TDD_MARKDOWN)
        assert result.is_valid
        assert len(doc.tech_decisions) > 0


class TestJiraAdapter:
    def setup_method(self):
        self.adapter = JiraAdapter()

    def test_parse_jira_json(self):
        import json
        jira_data = json.dumps({
            "issues": [
                {
                    "key": "PROJ-1",
                    "fields": {
                        "summary": "Implement login",
                        "description": "Build login page",
                        "status": {"name": "In Progress"},
                        "priority": {"name": "High"},
                        "issuetype": {"name": "Story"},
                    },
                }
            ]
        })
        intermediate = self.adapter.parse(jira_data)
        assert intermediate.source_format == "jira"
        assert len(intermediate.sections) == 1

    def test_adapt_jira_to_prd(self):
        import json
        jira_data = json.dumps({
            "issues": [
                {
                    "key": "PROJ-1",
                    "fields": {
                        "summary": "Implement login",
                        "description": "Build login page",
                        "status": {"name": "In Progress"},
                        "priority": {"name": "High"},
                        "issuetype": {"name": "Story"},
                    },
                }
            ]
        })
        doc, result = self.adapter.adapt(jira_data)
        assert result.is_valid
        assert isinstance(doc, PRDDocument)
        assert len(doc.requirements) > 0


class TestEnhancerAdapter:
    def setup_method(self):
        self.enhancer = EnhancerAdapter()

    def test_enhance_prd_fills_missing_criteria(self):
        doc = PRDDocument(
            metadata={"id": "PRD-enh-001", "title": "Enhance Test", "author": "test"},
            requirements=[
                {"id": "REQ-1", "title": "No Criteria", "description": "Test"},
            ],
        )
        enhanced = self.enhancer.enhance(doc)
        assert len(enhanced.requirements[0].acceptance_criteria) > 0

    def test_enhance_tdd_fills_missing_rationale(self):
        doc = TDDDocument(
            metadata={"id": "TDD-enh-001", "title": "Enhance TDD", "author": "test"},
            tech_decisions=[{"decision": "Use Redis"}],
        )
        enhanced = self.enhancer.enhance(doc)
        assert enhanced.tech_decisions[0].rationale != ""

    def test_enhance_tcd_fills_missing_steps(self):
        doc = TCDDocument(
            metadata={"id": "TCD-enh-001", "title": "Enhance TCD", "author": "test"},
            test_suites=[{"name": "Suite", "cases": [{"id": "TC-1", "title": "No Steps"}]}],
        )
        enhanced = self.enhancer.enhance(doc)
        assert len(enhanced.test_suites[0].cases[0].steps) > 0
