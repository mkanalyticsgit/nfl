# Claude agent removed — AI features not part of current MVP.
# Reserved for future use.


import os
import anthropic
from typing import Optional

from claude.prompts import SYSTEM_PROMPT
from data.cache import (
    get_cached_claude_response,
    set_cached_claude_response,
    search_players,
    get_player_seasonal_stats,
    get_player_weekly_stats,
    get_opponent_defense_stats,
    get_player_info,
)

# ---------------------------------------------------------------------------
# Model selection — override with env var to use a different model
# ---------------------------------------------------------------------------
MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-5")
MAX_TOKENS = int(os.getenv("CLAUDE_MAX_TOKENS", "1024"))

# ---------------------------------------------------------------------------
# Tool definitions (Claude tool-use schema)
# ---------------------------------------------------------------------------

TOOLS: list[dict] = [
    {
        "name": "search_players",
        "description": "Search for NFL players by name. Returns player IDs and basic info.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Player name or partial name"},
                "limit": {"type": "integer", "default": 5},
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_player_weekly_stats",
        "description": (
            "Retrieve weekly game-by-game stats for a player. "
            "Provide season and/or last_n_weeks to limit results."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "player_id": {"type": "string"},
                "season": {"type": "integer", "description": "e.g. 2024"},
                "last_n_weeks": {"type": "integer", "description": "Most recent N weeks"},
            },
            "required": ["player_id"],
        },
    },
    {
        "name": "get_player_seasonal_stats",
        "description": "Retrieve per-season aggregated stats for a player.",
        "input_schema": {
            "type": "object",
            "properties": {
                "player_id": {"type": "string"},
                "seasons": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "description": "List of seasons, e.g. [2022, 2023, 2024]",
                },
            },
            "required": ["player_id"],
        },
    },
    {
        "name": "get_opponent_defense_stats",
        "description": (
            "Get how many points/yards a defence has allowed to a specific position "
            "this season — useful for matchup analysis."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "opponent_team": {
                    "type": "string",
                    "description": "Team abbreviation, e.g. KC, DAL, SF",
                },
                "position": {"type": "string", "description": "QB, RB, WR, or TE"},
                "season": {"type": "integer"},
            },
            "required": ["opponent_team", "position", "season"],
        },
    },
]


# ---------------------------------------------------------------------------
# Tool dispatcher
# ---------------------------------------------------------------------------

def _dispatch_tool(name: str, inputs: dict) -> str:
    """Execute a tool call requested by Claude and return a string result."""
    import json

    if name == "search_players":
        results = search_players(inputs["query"], limit=inputs.get("limit", 5))
        return json.dumps(results)

    if name == "get_player_weekly_stats":
        results = get_player_weekly_stats(
            inputs["player_id"],
            season=inputs.get("season"),
            last_n_weeks=inputs.get("last_n_weeks"),
        )
        return json.dumps(results)

    if name == "get_player_seasonal_stats":
        results = get_player_seasonal_stats(
            inputs["player_id"],
            seasons=inputs.get("seasons"),
        )
        return json.dumps(results)

    if name == "get_opponent_defense_stats":
        results = get_opponent_defense_stats(
            inputs["opponent_team"],
            inputs["season"],
            inputs["position"],
        )
        return json.dumps(results)

    return f"Unknown tool: {name}"


# ---------------------------------------------------------------------------
# Main agent function
# ---------------------------------------------------------------------------

def ask_claude(
    user_message: str,
    inject_context: Optional[str] = None,
    use_tools: bool = True,
) -> str:
    """
    Send a message to Claude, optionally with tool-use enabled.

    Args:
        user_message: The natural-language question from the user.
        inject_context: Pre-fetched data to add to the message (skips tool loop).
        use_tools: If True, Claude can call our data-fetching tools.

    Returns:
        Claude's final text response.
    """
    # Build the user content block
    full_user_text = user_message
    if inject_context:
        full_user_text += f"\n\nRelevant data:\n{inject_context}"

    # Check flat-file cache first
    cache_payload = {
        "model": MODEL,
        "user": full_user_text,
        "tools": use_tools,
    }
    cached = get_cached_claude_response(cache_payload)
    if cached:
        return cached

    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

    # System prompt with cache_control for prompt caching
    system_blocks = [
        {
            "type": "text",
            "text": SYSTEM_PROMPT,
            "cache_control": {"type": "ephemeral"},  # reuse within session
        }
    ]

    messages = [{"role": "user", "content": full_user_text}]

    kwargs: dict = {
        "model": MODEL,
        "max_tokens": MAX_TOKENS,
        "system": system_blocks,
        "messages": messages,
    }
    if use_tools:
        kwargs["tools"] = TOOLS

    # Agentic loop — keep going until Claude returns a final text response
    while True:
        response = client.messages.create(**kwargs)

        # If Claude wants to use tools, dispatch them and continue
        if response.stop_reason == "tool_use":
            # Collect all tool-use blocks
            tool_results = []
            assistant_content = response.content  # list of content blocks

            for block in response.content:
                if block.type == "tool_use":
                    result_text = _dispatch_tool(block.name, block.input)
                    tool_results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": result_text,
                        }
                    )

            # Append assistant turn + tool results and loop
            messages.append({"role": "assistant", "content": assistant_content})
            messages.append({"role": "user", "content": tool_results})
            kwargs["messages"] = messages
            continue

        # Final text response
        text_blocks = [b.text for b in response.content if hasattr(b, "text")]
        final = "\n".join(text_blocks).strip()
        set_cached_claude_response(cache_payload, final)
        return final
