"""대화형 CLI. `uv run recipe-agent`로 실행.

deepagents의 stream_events(version="v3")로 메인 agent와 subagent의
reasoning / tool call / 응답을 rich UI로 출력한다.

입력 지시어 (자동완성 지원):
    @<subagent>  : 해당 subagent에 위임 지시   (예: @spas-analyst)
    #<run|recipe>: 데이터를 컨텍스트로 첨부     (예: #RUN_0001, #HARC_RCP_001)
    !<tool>      : 해당 tool 사용 지시          (예: !rank_runs_by_item)
"""

from __future__ import annotations

import json
import re
import sys
import warnings

from langchain.messages import AIMessage
from langchain_core._api import LangChainBetaWarning
from langgraph.checkpoint.memory import InMemorySaver
from prompt_toolkit import PromptSession
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.styles import Style
from rich.console import Console
from rich.markdown import Markdown
from rich.padding import Padding
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.theme import Theme

from .agent import build_agent, load_config
from .db import query
from .tools import ALL_TOOLS, get_recipe_detail, get_run_report

warnings.filterwarnings("ignore", category=LangChainBetaWarning)

# Tokyo Night 계열 팔레트
THEME = Theme({
    "primary": "#7aa2f7",        # 파랑 — 메인 agent
    "accent": "#bb9af7",         # 보라 — subagent
    "tool": "#7dcfff",           # 하늘 — tool 호출
    "muted": "#565f89",          # 회청 — reasoning, 보조 정보
    "comment": "#9aa5ce",        # 밝은 회청 — 중간 코멘트
    "warn": "#e0af68",           # 앰버 — 경고
    "err": "#f7768e",            # 붉은 — 오류
})
console = Console(theme=THEME)

EXAMPLES = [
    "ETCH01 CHA 챔버에서 MIN_CD_IH 균일도가 가장 좋은 recipe 추천해줘",
    "#RUN_0022 이 실험 왜 이렇게 나왔는지 분석해줘",
    "#RUN_0001 #RUN_0045 비교를 @spas-analyst 시켜줘",
    "!rank_runs_by_item DEPTH 5200에 가까운 run 찾아줘",
]

MENTION_RE = re.compile(r"([@#!])([\w\-.:]+)")


def _reasoning_text(msg: AIMessage) -> str:
    """provider별 표기 차이를 흡수해 reasoning 텍스트를 뽑는다."""
    parts = [
        block.get("reasoning") or block.get("text") or ""
        for block in (msg.content_blocks or [])
        if block.get("type") == "reasoning"
    ]
    if not any(parts):
        for key in ("reasoning_content", "reasoning"):
            value = msg.additional_kwargs.get(key)
            if isinstance(value, str) and value:
                parts.append(value)
    return "\n".join(p for p in parts if p)


def _fmt_args(args: dict, limit: int = 110) -> str:
    s = json.dumps(args, ensure_ascii=False, default=str)
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _render_turn(item, subagent: str | None = None) -> None:
    """model turn 하나를 출력: reasoning → (중간 코멘트) → tool call → 최종 답변.

    v3 messages 스트림은 ChatModelStream 핸들을 내보낸다. output_message는
    projection을 소비해야 채워지므로 text를 먼저 전부 소비(pump)한다.
    """
    who = f"[accent]{subagent}[/]" if subagent else "[primary]agent[/]"
    if not isinstance(item, AIMessage):
        with console.status(f"{who} 생각 중…", spinner="dots"):
            "".join(item.text)
    msg = getattr(item, "output_message", item)
    if not isinstance(msg, AIMessage):
        return

    indent = 2 if subagent else 0
    reasoning = _reasoning_text(msg)
    if reasoning:
        console.print(Padding(
            Text("✻ ", style="muted") + Text(reasoning, style="muted italic"),
            (0, 0, 0, indent + 2),
        ))

    if msg.tool_calls:
        # tool call과 함께 나온 텍스트는 중간 경과 코멘트 → 패널 없이 출력
        if msg.text:
            console.print(Padding(Text(msg.text, style="comment"), (0, 0, 0, indent + 2)))
        for tc in msg.tool_calls:
            line = Text.assemble(
                ("⚙ ", "tool"),
                (tc["name"], "bold #7dcfff"),
                (f"  {_fmt_args(tc['args'])}", "muted"),
            )
            console.print(Padding(line, (0, 0, 0, indent + 2)))
    elif msg.text:
        # tool call 없는 turn = 해당 agent 루프의 최종 답변 → 패널로 강조
        panel = Panel(
            Markdown(msg.text),
            title=f"[bold accent]◆ {subagent}[/]" if subagent else "[bold primary]◆ 답변[/]",
            title_align="left",
            border_style="accent" if subagent else "primary",
            padding=(1, 2),
        )
        console.print(Padding(panel, (0, 0, 0, indent)))


def _expand_mentions(text: str, subagent_names: set[str], tool_names: set[str]) -> str:
    """@/#/! 지시어를 해석해 사용자 메시지에 컨텍스트/지시를 첨부한다."""
    contexts: list[str] = []
    for sigil, token in dict.fromkeys(MENTION_RE.findall(text)):  # 순서 유지 dedup
        if sigil == "@":
            if token in subagent_names:
                contexts.append(f"(지시: 분석 작업은 반드시 '{token}' subagent에 위임해서 처리하라)")
                console.print(f"[muted]  @{token} → subagent 위임 지시[/]")
            else:
                console.print(f"[warn]  @{token} → 없는 subagent (사용 가능: {sorted(subagent_names)})[/]")
        elif sigil == "!":
            if token in tool_names:
                contexts.append(f"(지시: 이 요청 처리에 '{token}' tool을 반드시 사용하라)")
                console.print(f"[muted]  !{token} → tool 사용 지시[/]")
            else:
                console.print(f"[warn]  !{token} → 없는 tool[/]")
        elif query("SELECT 1 FROM runs WHERE run_id = ?", (token,)):
            report = get_run_report.invoke({"run_id": token})
            contexts.append(f'<context type="run_report" run_id="{token}">\n{report}\n</context>')
            console.print(f"[muted]  #{token} → run report 첨부[/]")
        elif query("SELECT 1 FROM recipes WHERE recipe_id = ?", (token,)):
            detail = get_recipe_detail.invoke({"recipe_id": token})
            contexts.append(f'<context type="recipe" recipe_id="{token}">\n{detail}\n</context>')
            console.print(f"[muted]  #{token} → recipe 정보 첨부[/]")
        else:
            console.print(f"[warn]  #{token} → run/recipe에 없음, 원문 유지[/]")
    if not contexts:
        return text
    return text + "\n\n" + "\n".join(contexts)


class MentionCompleter(Completer):
    """@/#/! 뒤에서 각각 subagent / run·recipe / tool 후보를 제안한다."""

    def __init__(self, subagent_names: set[str], tool_names: set[str]):
        self.by_sigil: dict[str, list[tuple[str, str]]] = {
            "@": [(n, "subagent 위임") for n in sorted(subagent_names)],
            "#": [(r["run_id"], "run 첨부")
                  for r in query("SELECT run_id FROM runs ORDER BY run_id")]
                 + [(r["recipe_id"], "recipe 첨부")
                    for r in query("SELECT recipe_id FROM recipes ORDER BY recipe_id")],
            "!": [(n, "tool 지시") for n in sorted(tool_names)],
        }

    def get_completions(self, document, complete_event):
        m = re.search(r"([@#!])([\w\-.:]*)$", document.text_before_cursor)
        if not m:
            return
        sigil, prefix = m.groups()
        for name, meta in self.by_sigil.get(sigil, []):
            if name.lower().startswith(prefix.lower()):
                yield Completion(name, start_position=-len(prefix), display_meta=meta)


def _make_input(subagent_names: set[str], tool_names: set[str]):
    """지시어 자동완성이 붙은 입력 함수. 파이프 입력이면 일반 input으로 폴백."""
    if not sys.stdin.isatty():
        return lambda: console.input("[bold #9ece6a]❯[/] ").strip()
    session = PromptSession(
        [("class:prompt", "❯ ")],
        style=Style.from_dict({"prompt": "#9ece6a bold"}),
        completer=MentionCompleter(subagent_names, tool_names),
        complete_while_typing=True,
        reserve_space_for_menu=6,
    )
    return lambda: session.prompt().strip()


def _banner() -> None:
    table = Table(show_header=False, box=None, padding=(0, 1))
    for ex in EXAMPLES:
        table.add_row("[muted]·[/]", f"[muted]{ex}[/]")
    console.print(Panel(
        table,
        title="[bold]⏣ Etch Recipe 추천 Agent[/]",
        title_align="left",
        subtitle="[muted]@subagent · #run/recipe · !tool · q 종료[/]",
        subtitle_align="right",
        border_style="muted",
    ))


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "init":
        from .init_cmd import run_init
        run_init()
        return

    from .agent import AGENTS_YAML
    if not AGENTS_YAML.exists():
        console.print(f"[err]설정이 없습니다: {AGENTS_YAML}[/]")
        console.print("[muted]이 디렉토리에서 `recipe-agent init`을 먼저 실행하세요.[/]")
        sys.exit(1)

    agent = build_agent(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "cli-session"}}
    subagent_names = set(load_config().get("subagents") or {})
    tool_names = {t.name for t in ALL_TOOLS}
    read_input = _make_input(subagent_names, tool_names)
    _banner()

    while True:
        try:
            console.print()
            user_input = read_input()
        except (EOFError, KeyboardInterrupt):
            break
        if not user_input or user_input.lower() in ("q", "quit", "exit"):
            break

        if any(s in user_input for s in "@#!"):
            user_input = _expand_mentions(user_input, subagent_names, tool_names)

        stream = agent.stream_events(
            {"messages": [{"role": "user", "content": user_input}]},
            config=config,
            version="v3",
        )
        try:
            for name, item in stream.interleave("messages", "subagents"):
                if name == "messages":
                    _render_turn(item)
                else:  # subagent 핸들: 내부 진행을 순서대로 소비
                    console.rule(f"[accent]▶ {item.name}[/]", style="accent")
                    for message in item.messages:
                        _render_turn(message, subagent=item.name)
                    console.rule(f"[accent]◀ {item.name} · {item.status}[/]", style="accent")
        except KeyboardInterrupt:
            console.print("[err]⏹ 중단됨[/]")

    console.print("[muted]bye[/]")


if __name__ == "__main__":
    main()
