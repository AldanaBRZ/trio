"""Run one Research step with the Python Agent SDK. Input is private to the starter."""
import asyncio, json, os, sys

SDK = "claude-agent-sdk-0.2.205"  # its folder among Trio's tools

SANDBOX = {"enabled": True, "failIfUnavailable": True, "autoAllowBashIfSandboxed": True,
           "allowUnsandboxedCommands": False}


def emit(**event):
    print(json.dumps(event), flush=True)


async def run(q):
    from claude_agent_sdk import ClaudeAgentOptions, query, AssistantMessage, ResultMessage, SystemMessage, TextBlock, ToolUseBlock
    preset = {"type": "preset", "preset": "claude_code"}
    options = ClaudeAgentOptions(
        cwd=os.getcwd(), model=q["model"], effort=q["effort"], resume=q["session"],
        tools=preset, system_prompt=preset, permission_mode="acceptEdits", strict_mcp_config=True,
        allowed_tools=["WebFetch"], disallowed_tools=["WebSearch"], setting_sources=["user"],
        settings=json.dumps({"sandbox": SANDBOX}), extra_args={"permission-prompts": "none"},
        env={"ANTHROPIC_BASE_URL": f"http://127.0.0.1:{q['port']}", "ANTHROPIC_AUTH_TOKEN": q["ticket"],
             "ANTHROPIC_DEFAULT_HAIKU_MODEL": q["model"],  # also for small side jobs: the relay takes only this one
             "CLAUDE_CONFIG_DIR": "/tmp/trio-claude", "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(q["output"]),
             "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "CLAUDE_AGENT_SDK_CLIENT_APP": "trio/1"})
    async for m in query(prompt=q["prompt"], options=options):
        if isinstance(m, SystemMessage) and m.subtype == "init":
            emit(type="system", session_id=m.data.get("session_id"))
        elif isinstance(m, AssistantMessage):
            blocks = []
            for block in m.content:
                if isinstance(block, TextBlock):
                    blocks.append({"type": "text", "text": block.text})
                elif isinstance(block, ToolUseBlock):
                    blocks.append({"type": "tool_use", "name": block.name, "input": block.input})
            emit(type="assistant", message={"model": m.model, "content": blocks},
                 parent_tool_use_id=m.parent_tool_use_id)
        elif isinstance(m, ResultMessage):
            if m.is_error:
                raise ValueError
            emit(type="result", session_id=m.session_id, is_error=False, result=m.result, usage=m.usage)


if __name__ == "__main__":
    sys.path[:0] = sys.argv[1:2]
    try:
        asyncio.run(run(json.load(sys.stdin)))
    except Exception:
        emit(type="result", is_error=True, result="The Claude credit step did not finish.")
        sys.exit(1)
