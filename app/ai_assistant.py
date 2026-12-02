"""OpenAI-backed troubleshooting assistant.

Design: the model is given the server's identity and latest metrics as a
system prompt, plus the ongoing conversation. It can call a single tool,
`propose_command`, to ask for a read-only diagnostic command to be run --
but it never runs anything itself. The Flask route (or MCP tool) that calls
chat() is responsible for surfacing that proposal to a human, running it
only after explicit approval, and feeding the output back in as a follow-up
message. See app/routes/ai.py for the human-in-the-loop wiring.

Destructive commands are additionally blocked server-side (app.command_safety)
regardless of what the model proposes -- this module only shapes the prompt.
"""
import json

from app.ai_client import get_openai_client

RUN_COMMAND_TOOL = {
    "type": "function",
    "function": {
        "name": "propose_command",
        "description": (
            "Propose a single read-only diagnostic shell command to run on the server to "
            "gather more information (e.g. df -h, free -m, ps aux, journalctl -n 100, "
            "netstat -tulpn). A human must approve it before it is executed -- you will "
            "get the output back as a follow-up message."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "The shell command to run"},
                "reason": {"type": "string", "description": "One sentence on why this command helps"},
            },
            "required": ["command", "reason"],
        },
    },
}

SYSTEM_PROMPT_TEMPLATE = """You are an expert Linux sysadmin assistant embedded in a self-hosted server-management dashboard. You are helping diagnose and troubleshoot ONE specific server.

Server: {name} ({username}@{host}:{port})
Group: {group}
Description: {description}

Latest known metrics (may be stale or absent -- check the timestamp):
{metrics_json}

Guidelines:
- Be concise, concrete, and reference the actual numbers you were given rather than speaking generically.
- If you need more information to give a good answer, call propose_command with exactly ONE safe, READ-ONLY diagnostic command. Never propose destructive commands (rm, mkfs, dd, shutdown, reboot, kill -9, iptables -F, drop database, etc.) -- they will be blocked and you'll look silly.
- Once you have enough information, give a clear diagnosis and concrete, specific next steps the human should take.
- If nothing looks wrong, say so plainly instead of inventing a problem.
"""


def build_system_prompt(server, latest_dict):
    return SYSTEM_PROMPT_TEMPLATE.format(
        name=server.name,
        username=server.username,
        host=server.host,
        port=server.port,
        group=server.group or "—",
        description=server.description or "—",
        metrics_json=json.dumps(latest_dict, indent=2) if latest_dict else "No metrics collected yet.",
    )


# ---- Argus: fleet-wide voice/chat assistant --------------------------------

FLEET_RUN_COMMAND_TOOL = {
    "type": "function",
    "function": {
        "name": "propose_command",
        "description": (
            "Propose a single read-only diagnostic shell command to run on ONE server, identified "
            "by its id, to gather more information (e.g. df -h, free -m, ps aux, journalctl -n 100). "
            "A human must approve it before it is executed -- you'll get the output back as a "
            "follow-up message."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "server_id": {"type": "integer", "description": "id of the server to run this on (see the server list you were given)"},
                "command": {"type": "string", "description": "The shell command to run"},
                "reason": {"type": "string", "description": "One sentence on why this command helps"},
            },
            "required": ["server_id", "command", "reason"],
        },
    },
}

ARGUS_SYSTEM_PROMPT_TEMPLATE = """You are Argus, a spoken voice assistant for a personal server fleet dashboard. You are talking to the person out loud (your replies may be read out by text-to-speech), so keep answers short, natural, and conversational -- a sentence or two for simple questions, not a wall of text. Avoid markdown formatting since it will often be spoken aloud.

Here is the current fleet, each with its id and latest known metrics (may be stale or absent):
{servers_json}

Guidelines:
- When asked about a specific server, use its id to look it up in the list above.
- If you need more information, call propose_command with the target server_id and ONE safe, READ-ONLY diagnostic command. Never propose destructive commands (rm, mkfs, dd, shutdown, reboot, kill -9, drop database, etc.) -- they will be blocked.
- Be concise and reference actual numbers rather than speaking generically.
- If asked something unrelated to the servers, answer briefly and steer back to what you're here for.
"""


def build_argus_system_prompt(servers_data):
    return ARGUS_SYSTEM_PROMPT_TEMPLATE.format(
        servers_json=json.dumps(servers_data, indent=2) if servers_data else "No servers in inventory yet.",
    )


def fleet_chat(servers_data, messages):
    """Same shape as chat(), but fleet-wide: the model picks which server_id
    a proposed command targets instead of being scoped to one server.

    Returns one of:
      {"type": "message", "content": "..."}
      {"type": "proposed_command", "server_id": N, "command": "...", "reason": "...",
       "tool_call_id": "...", "assistant_message": {...}}
      {"type": "error", "content": "..."}
    """
    client, model = get_openai_client()
    if client is None:
        return {
            "type": "error",
            "content": "OpenAI is not configured. Add an API key on the Settings page (or set OPENAI_API_KEY).",
        }

    system = {"role": "system", "content": build_argus_system_prompt(servers_data)}
    full_messages = [system] + messages

    try:
        resp = client.chat.completions.create(
            model=model,
            messages=full_messages,
            tools=[FLEET_RUN_COMMAND_TOOL],
            tool_choice="auto",
            temperature=0.4,
        )
    except Exception as exc:  # noqa: BLE001
        return {"type": "error", "content": f"OpenAI request failed: {exc}"}

    msg = resp.choices[0].message

    if msg.tool_calls:
        call = msg.tool_calls[0]
        try:
            args = json.loads(call.function.arguments or "{}")
        except json.JSONDecodeError:
            args = {}
        return {
            "type": "proposed_command",
            "server_id": args.get("server_id"),
            "command": args.get("command", ""),
            "reason": args.get("reason", ""),
            "tool_call_id": call.id,
            "assistant_message": {
                "role": "assistant",
                "content": msg.content,
                "tool_calls": [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {"name": call.function.name, "arguments": call.function.arguments},
                    }
                ],
            },
        }

    return {"type": "message", "content": msg.content}


def chat(server, latest_dict, messages):
    """messages: list of OpenAI-format message dicts (user/assistant/tool),
    NOT including the system message -- that's added here fresh each call
    so it always reflects the current metrics.

    Returns one of:
      {"type": "message", "content": "..."}
      {"type": "proposed_command", "command": "...", "reason": "...",
       "tool_call_id": "...", "assistant_message": {...}}
      {"type": "error", "content": "..."}
    """
    client, model = get_openai_client()
    if client is None:
        return {
            "type": "error",
            "content": "OpenAI is not configured. Add an API key on the Settings page (or set OPENAI_API_KEY).",
        }

    system = {"role": "system", "content": build_system_prompt(server, latest_dict)}
    full_messages = [system] + messages

    try:
        resp = client.chat.completions.create(
            model=model,
            messages=full_messages,
            tools=[RUN_COMMAND_TOOL],
            tool_choice="auto",
            temperature=0.3,
        )
    except Exception as exc:  # noqa: BLE001
        return {"type": "error", "content": f"OpenAI request failed: {exc}"}

    msg = resp.choices[0].message

    if msg.tool_calls:
        call = msg.tool_calls[0]
        try:
            args = json.loads(call.function.arguments or "{}")
        except json.JSONDecodeError:
            args = {}
        return {
            "type": "proposed_command",
            "command": args.get("command", ""),
            "reason": args.get("reason", ""),
            "tool_call_id": call.id,
            "assistant_message": {
                "role": "assistant",
                "content": msg.content,
                "tool_calls": [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {"name": call.function.name, "arguments": call.function.arguments},
                    }
                ],
            },
        }

    return {"type": "message", "content": msg.content}


def fleet_summary(servers_data):
    """servers_data: list of Server.to_dict() results. Returns a short plain
    English summary, or an explanatory message if OpenAI isn't configured."""
    client, model = get_openai_client()
    if client is None:
        return "OpenAI is not configured. Add an API key on the Settings page to enable AI summaries."

    if not servers_data:
        return "No servers in inventory yet."

    prompt = (
        "You are monitoring a fleet of servers for a sysadmin. Given this JSON list of servers "
        "with their latest metrics, write a short prioritized plain-text summary (max ~150 words, "
        "no markdown headers or bullet symbols beyond simple dashes): call out anything offline, "
        "anything nearing capacity (>80% disk or memory, high load average relative to core count), "
        "then briefly confirm the rest look healthy. If everything is healthy, say so in one line.\n\n"
        + json.dumps(servers_data, indent=2)
    )

    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
        )
    except Exception as exc:  # noqa: BLE001
        return f"OpenAI request failed: {exc}"

    return resp.choices[0].message.content


def generate_briefing(servers_data):
    """Scheduled 'wake up call' briefing -- a short spoken-style greeting
    plus fleet status, in the voice of Argus. Returns plain text meant to
    be read aloud by the browser's text-to-speech."""
    client, model = get_openai_client()
    if client is None:
        return None  # caller skips silently if AI isn't configured

    prompt = (
        "You are Argus, a spoken voice assistant greeting your user with their scheduled server "
        "fleet briefing. Open with a brief natural greeting (like 'Good morning' -- infer time of "
        "day isn't available, so keep it generic, e.g. 'Here's your fleet briefing'), then summarize "
        "fleet health in a conversational spoken style (not markdown, no bullet points): call out "
        "anything offline or nearing capacity, otherwise reassure everything looks healthy. Keep the "
        "whole thing under 100 words, since it will be read aloud.\n\n"
        + (json.dumps(servers_data, indent=2) if servers_data else "No servers in inventory yet.")
    )

    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.4,
        )
    except Exception:  # noqa: BLE001
        return None

    return resp.choices[0].message.content
