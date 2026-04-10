import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.adapters.markdown import MarkdownAdapter
from src.adapters.jira import JiraAdapter
from src.adapters.enhancer import EnhancerAdapter
from src.uds.validator import UDSValidator
from src.uds.models import PRDDocument, TDDDocument, TCDDocument

SAMPLE_DOCUMENTS = {
    "prd_user_system.md": """# 用户管理系统 PRD

## 背景

### 业务背景
需要统一的用户管理平台。

### 用户场景
管理员管理用户账号和权限。

### 痛点
各系统用户数据不统一。

## 需求

- 用户注册功能
  - 支持邮箱注册
  - 密码强度校验
- 用户登录功能
  - 支持邮箱密码登录
  - 支持 OAuth 登录
- 用户信息管理
  - 修改个人资料
  - 修改密码

## 数据模型

| 字段 | 类型 | 必填 | 描述 |
|------|------|------|------|
| user_id | string | true | 用户ID |
| email | string | true | 邮箱 |
| password_hash | string | true | 密码哈希 |
| status | string | true | 状态 |

## API

POST /api/v1/auth/register
POST /api/v1/auth/login
GET /api/v1/users/me
PUT /api/v1/users/me
""",
    "tdd_user_system.md": """# 用户管理系统技术方案

## 架构模式
微服务架构

## 技术决策

- 使用JWT认证
- 使用bcrypt加密密码
- 使用Redis缓存会话

## 实现计划

### 第一阶段
- 用户注册登录
- JWT签发验证

### 第二阶段
- OAuth集成
- 用户信息管理

## 风险

| 风险 | 概率 | 影响 | 缓解措施 |
|------|------|------|---------|
| 密码泄露 | low | high | bcrypt + salt |
| JWT过期 | medium | low | Refresh token |
""",
    "jira_issues.json": json.dumps({
        "issues": [
            {
                "key": "USER-1",
                "fields": {
                    "summary": "User Registration",
                    "description": "Implement user registration with email validation",
                    "status": {"name": "In Progress"},
                    "priority": {"name": "High"},
                    "issuetype": {"name": "Story"},
                },
            },
            {
                "key": "USER-2",
                "fields": {
                    "summary": "User Login",
                    "description": "Implement email/password and OAuth login",
                    "status": {"name": "To Do"},
                    "priority": {"name": "High"},
                    "issuetype": {"name": "Story"},
                },
            },
        ]
    }),
}


def validate_pilot_import() -> bool:
    print("=" * 60)
    print("Pilot Project Document Import Validation")
    print("=" * 60)

    md_adapter = MarkdownAdapter()
    jira_adapter = JiraAdapter()
    enhancer = EnhancerAdapter()
    validator = UDSValidator()

    total = 0
    passed = 0
    failed_details: list[str] = []

    for name, content in SAMPLE_DOCUMENTS.items():
        total += 1
        print(f"\n--- Validating: {name} ---")

        try:
            if name.endswith(".md"):
                doc, result = md_adapter.adapt(content)
            elif name.endswith(".json"):
                doc, result = jira_adapter.adapt(content)
            else:
                print(f"  SKIP: Unknown format")
                continue

            if not result.is_valid:
                errors = "; ".join(str(e) for e in result.errors)
                print(f"  FAIL: Validation errors: {errors}")
                failed_details.append(f"{name}: {errors}")
                continue

            print(f"  PASS: Document type = {doc.document_type}")
            print(f"  PASS: Document ID = {doc.metadata.id}")

            enhanced = enhancer.enhance(doc)
            print(f"  PASS: Enhancement completed")

            if isinstance(enhanced, PRDDocument):
                print(f"  INFO: Requirements count = {len(enhanced.requirements)}")
                print(f"  INFO: Data models count = {len(enhanced.data_models)}")
                print(f"  INFO: API contracts count = {len(enhanced.api_contracts)}")
                for req in enhanced.requirements:
                    if not req.acceptance_criteria:
                        print(f"  WARN: REQ {req.id} has no acceptance criteria")
            elif isinstance(enhanced, TDDDocument):
                print(f"  INFO: Tech decisions count = {len(enhanced.tech_decisions)}")
                print(f"  INFO: Implementation phases = {len(enhanced.implementation_plan)}")

            passed += 1

        except Exception as e:
            print(f"  FAIL: Exception: {e}")
            failed_details.append(f"{name}: {e}")

    print("\n" + "=" * 60)
    success_rate = passed / total if total > 0 else 0
    print(f"Results: {passed}/{total} passed ({success_rate:.0%})")

    if failed_details:
        print("\nFailed details:")
        for d in failed_details:
            print(f"  - {d}")

    threshold = 0.9
    if success_rate >= threshold:
        print(f"\nVALIDATION PASSED (threshold: {threshold:.0%})")
        return True
    else:
        print(f"\nVALIDATION FAILED (threshold: {threshold:.0%}, got: {success_rate:.0%})")
        return False


if __name__ == "__main__":
    sys.exit(0 if validate_pilot_import() else 1)
