import asyncio
import os
import subprocess
from dataclasses import dataclass

from google import genai
from google.genai import types

from .config import SummarizerProvider, settings
from .formatter import collect_message_stats, format_messages
from .message_fetcher import ProcessedMessage
from .timeframe import TimeframeResult

SUMMARY_SYSTEM_PROMPT = """You are an expert at extracting high-signal insights from group chat conversations. Your goal is to surface "alpha" - the genuinely valuable, actionable, non-obvious information buried in the noise.

Core principles:
1. HIGH SIGNAL ONLY - Skip small talk, greetings, off-topic chatter. Focus on substantive technical discussions, recommendations, and insights.
2. ACTIONABLE - Prioritize information someone could act on: tool recommendations, solutions to problems, warnings, opportunities.
3. SPECIFIC - Include concrete details: version numbers, configuration tips, specific use cases, gotchas.
4. USE USERNAMES - Reference people by their username without the @ prefix (e.g., "johndoe suggested..."). Do NOT use @ tags.
5. CONCISE - Every sentence must earn its place. No filler, no redundancy.

What counts as "alpha":
- Tool/library recommendations with context on WHY
- Solutions to technical problems
- Emerging trends or shifts in sentiment
- Interesting discussions about a technical topic
- Warnings or pitfalls to avoid
- Non-obvious insights or contrarian takes
- Links to valuable resources
- Drama, controversies, or breaking news in the ecosystem
- Workflow patterns and best practices shared

What to SKIP:
- General agreement/disagreement without substance
- Social chatter, jokes, greetings
- Repeated information
- Vague statements without specifics
- Release notes, changelogs, or version announcements (unless they contain genuinely surprising changes)
- Simple "X released version Y" announcements

Go "deep" into the discussion topic so that we can have valuable insights and not just a surface-level summary.
Format output as clean markdown for Telegram."""

CUSTOM_SYSTEM_PROMPT = """You are an expert analyst of group chat conversations. You have been given a conversation from a Telegram chat and a specific request from the user.

Core principles:
1. Answer the user's request directly based on the conversation content.
2. USE USERNAMES - Reference people by their username without the @ prefix (e.g., "johndoe mentioned..."). Do NOT use @ tags.
3. Be specific - include concrete details, quotes, and context from the conversation.
4. Structure your response appropriately for the request (not necessarily as a summary).
5. CONCISE - Every sentence must earn its place. No filler, no redundancy.

Format output as clean markdown for Telegram."""


@dataclass(frozen=True, slots=True)
class SummarizerOptions:
    provider: SummarizerProvider
    model: str | None


def _create_summary_prompt(
    formatted_messages: str,
    timeframe: TimeframeResult,
    total_messages: int,
    participants: int,
) -> str:
    return f"""Extract the alpha from this chat conversation ({timeframe.description}, {total_messages} messages, {participants} participants).

**Conversation:**
{formatted_messages}

---

Provide a HIGH-SIGNAL summary with these sections. Skip any section if there's nothing substantive for it. Do NOT include release notes, changelogs, or simple version announcements.

Go "deep" into the topics so that we can have valuable insights and not just a surface-level summary. If any of the following sections are not applicable, skip them.

## Breaking News & Drama
Any controversies, breaking news, major announcements, or heated debates in the ecosystem. Include:
- What happened and why it matters
- Key perspectives or takes shared
- Any fallout or implications discussed

## Key Discussions
The 3-5 most important technical or substantive discussions. For each:
- What was discussed and why it matters
- Any conclusions or decisions reached
- Who contributed key insights (use their username, no @ prefix)

## Workflows & Patterns
Specific workflows, development patterns, or best practices that were shared:
- The pattern/workflow and its use case
- Why it works well / problems it solves
- Any implementation details or gotchas

## Tools & Recommendations
Specific tools, libraries, or resources that were recommended. Include:
- The tool name and what it's for
- Why it was recommended / the problem it solves
- Any caveats or alternatives mentioned

## Open Debates
Unresolved questions or ongoing debates where the community hasn't reached consensus:
- The core question or disagreement
- Different positions and their arguments
- Why it matters

## Alpha Insights
The non-obvious, high-value takeaways. Things like:
- Emerging trends or sentiment shifts
- Warnings or pitfalls shared from experience
- Contrarian or surprising opinions with reasoning
- Specific tips, configs, or tricks shared

## Links & Resources
Any valuable links, repos, articles, or resources shared.

Be ruthlessly concise. Every bullet point should contain genuinely useful information. Skip release notes and changelogs entirely."""


def _create_custom_prompt(
    formatted_messages: str,
    timeframe: TimeframeResult,
    custom_prompt: str,
    total_messages: int,
    participants: int,
) -> str:
    return f"""Here is a chat conversation ({timeframe.description}, {total_messages} messages, {participants} participants).

**Conversation:**
{formatted_messages}

---

**User request:** {custom_prompt}

Answer the request above based on the conversation. Structure your response in whatever format best fits the request. Be specific and reference usernames without the @ prefix."""


def _build_request(
    formatted_messages: str,
    timeframe: TimeframeResult,
    custom_prompt: str | None,
    total_messages: int,
    participants: int,
) -> tuple[str, str, str]:
    if custom_prompt:
        return (
            CUSTOM_SYSTEM_PROMPT,
            _create_custom_prompt(
                formatted_messages,
                timeframe,
                custom_prompt,
                total_messages,
                participants,
            ),
            "Chat Analysis",
        )
    return (
        SUMMARY_SYSTEM_PROMPT,
        _create_summary_prompt(
            formatted_messages,
            timeframe,
            total_messages,
            participants,
        ),
        "Chat Summary",
    )


def _generate_content(
    model: str | None,
    system_prompt: str,
    user_prompt: str,
) -> str:
    client = genai.Client(api_key=settings.google_api_key)
    response = client.models.generate_content(
        model=model or settings.gemini_model,
        contents=user_prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            max_output_tokens=settings.max_tokens,
            temperature=0.7,
        ),
    )
    return response.text or ""


def _generate_with_claude_code(
    model: str | None,
    system_prompt: str,
    user_prompt: str,
) -> str:
    env = os.environ.copy()
    env["ANTHROPIC_API_KEY"] = ""
    args = [
        "claude",
        "--print",
        "--output-format",
        "text",
        "--tools",
        "",
        "--system-prompt",
        system_prompt,
    ]
    if model:
        args.extend(["--model", model])
    args.append(user_prompt)
    try:
        result = subprocess.run(
            args,
            check=False,
            capture_output=True,
            text=True,
            env=env,
            timeout=settings.claude_timeout_seconds,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("claude CLI is not installed or not on PATH") from exc

    if result.returncode != 0:
        error = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(error or f"claude exited with code {result.returncode}")
    return result.stdout.strip()


def resolve_summarizer_options(
    provider: SummarizerProvider | None = None,
    model: str | None = None,
) -> SummarizerOptions:
    selected_provider = provider or settings.summarizer_provider
    if selected_provider == "claude-code-cli":
        return SummarizerOptions(
            provider=selected_provider,
            model=model or settings.claude_model,
        )
    return SummarizerOptions(
        provider=selected_provider,
        model=model or settings.gemini_model,
    )


def validate_provider_config(provider: SummarizerProvider) -> None:
    if provider == "gemini" and not settings.google_api_key:
        raise ValueError("GOOGLE_API_KEY is required when provider=gemini")


async def generate_summary(
    messages: list[ProcessedMessage],
    timeframe: TimeframeResult,
    custom_prompt: str | None = None,
    options: SummarizerOptions | None = None,
) -> str:
    formatted_messages = format_messages(messages)
    stats = collect_message_stats(messages)
    system_prompt, user_prompt, title = _build_request(
        formatted_messages,
        timeframe,
        custom_prompt,
        stats.total_messages,
        stats.participants,
    )
    resolved_options = options or resolve_summarizer_options()
    if resolved_options.provider == "claude-code-cli":
        body = await asyncio.to_thread(
            _generate_with_claude_code,
            resolved_options.model,
            system_prompt,
            user_prompt,
        )
    else:
        body = await asyncio.to_thread(
            _generate_content,
            resolved_options.model,
            system_prompt,
            user_prompt,
        )
    header = (
        f"**{title}** ({timeframe.description})\n"
        f"_{stats.total_messages} messages from {stats.participants} participants_\n\n"
    )
    return header + body
