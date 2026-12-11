"""The agent skill is the operating contract: it must match the live tools.

`skills/base-stock/SKILL.md` is what the user's LLM reads. If a tool is renamed,
added or removed, or the skill's frontmatter breaks, the agent is handed
instructions that do not exist — so those two stay pinned to each other here.
"""

from pathlib import Path

import anyio
import pytest

from app import mcp_server
from tests.test_mcp_http import EXPECTED_TOOLS

SKILL = Path(__file__).resolve().parents[2] / "skills/base-stock/SKILL.md"

# Tools that were removed; the skill must not tell an agent to call them.
RETIRED_TOOLS = ("register_key", "add_holding", "remove_holding")


@pytest.fixture(scope="module")
def skill_text() -> str:
    return SKILL.read_text(encoding="utf-8")


def test_frontmatter_is_loadable(skill_text):
    assert skill_text.startswith("---\n"), "skill must open with YAML frontmatter"
    front, separator, _ = skill_text[3:].partition("\n---\n")
    assert separator, "frontmatter block is not closed"
    fields = {}
    for line in front.splitlines():
        if ":" in line and not line.startswith(" "):
            key, _, value = line.partition(":")
            fields[key.strip()] = value.strip()
    assert fields.get("name") == "base-stock"
    description = fields.get("description", "")
    assert 40 <= len(description) <= 1024, "description must fit skill limits"
    for word in ("tokenized stock", "Base", "agent wallet"):
        assert word.lower() in description.lower()


def test_every_tool_is_documented(skill_text):
    missing = sorted(name for name in EXPECTED_TOOLS if name not in skill_text)
    assert missing == [], f"tools an agent cannot find in the skill: {missing}"


def test_retired_tools_are_not_taught(skill_text):
    taught = sorted(name for name in RETIRED_TOOLS if name in skill_text)
    assert taught == [], f"skill still teaches removed tools: {taught}"


def test_skill_matches_live_registry(skill_text):
    async def names():
        return {tool.name for tool in await mcp_server.mcp.list_tools()}

    live = anyio.run(names)
    assert live == EXPECTED_TOOLS, "registry and pinned tool set drifted apart"
    assert sorted(name for name in live if name not in skill_text) == []


def test_installation_target_is_documented(skill_text):
    assert "https://base-stock-production.up.railway.app/mcp" in skill_text
    for name in ("get_agent_wallet", "register_agent_wallet", "buy_stock",
                 "create_standing_order", "rebalance"):
        assert f"`{name}" in skill_text
