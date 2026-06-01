"""
outreach_gen.py -- personalised cold-DM generator for the billboard-problem
research sprint.

You give it a LinkedIn profile (pasted text or structured args). It gives you:

  1. A connection-request note (<200 chars, LinkedIn's hard limit)
  2. A first DM (under 100 words) framed as student research, not a sale

Two modes:

  TEMPLATE MODE (default, no API key needed)
      python tools/outreach_gen.py \\
          --name "Mike Cessario" \\
          --role "Co-founder & CEO" \\
          --company "Liquid Death" \\
          --notes "Just ran their Super Bowl spot in Feb. Tons of OOH at airports."

  CLAUDE MODE (better personalisation, requires ANTHROPIC_API_KEY)
      export ANTHROPIC_API_KEY=sk-ant-...
      python tools/outreach_gen.py --use-claude
      # then paste the LinkedIn profile text and press Ctrl-Z + Enter (Windows)
      # or Ctrl-D (Mac/Linux)

  PASTE MODE (no API, just pastes profile text and extracts inferred fields)
      python tools/outreach_gen.py --paste

The defaults assume:
  - You're Rohan, Dartmouth '28 (undergrad)
  - You're researching how brands measure physical media incrementality
  - You have a working tool (causal-lift) you can offer but don't lead with

Override your own context with --your-name, --your-class, --research-topic.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import textwrap
from dataclasses import dataclass
from typing import Optional


# ── Your context (defaults) ───────────────────────────────────────────────────

DEFAULT_YOUR_NAME = "Rohan"
DEFAULT_YOUR_SCHOOL = "Dartmouth '28"
DEFAULT_RESEARCH_TOPIC = (
    "how brands measure if their TV, OOH, and podcast spend is actually working "
    "(the channels with no pixel)"
)
DEFAULT_TOOL_MENTION = (
    "I built a small open-source tool for designing TV/OOH geo holdouts, but "
    "I'm mostly trying to understand the workflow before I keep going."
)


# ── Data classes ──────────────────────────────────────────────────────────────

@dataclass
class Prospect:
    name: str
    first_name: str
    role: str
    company: str
    notes: str = ""    # free-form: what you noticed, why you're reaching out
    school: str = ""   # if they're a Dartmouth alum, fill in their class


# ── Template mode ─────────────────────────────────────────────────────────────

def template_connection_note(p: Prospect, your: dict) -> str:
    """LinkedIn caps notes at 300 chars; aim for ~200 to be safe."""
    school_hook = (
        f"Fellow Dartmouth -- I'm '{your['school'].split(chr(39))[1]}, you're {p.school}. "
        if p.school
        else ""
    )
    note = (
        f"Hi {p.first_name} -- {your['name']}, {your['school']}. {school_hook}"
        f"Doing research on {your['research_topic_short']}. "
        f"Would love 15 min to learn how you approach it at {p.company} -- not selling. Open?"
    )
    # Hard truncate to 290 chars
    return note[:290]


def template_first_dm(p: Prospect, your: dict) -> str:
    school_hook = (
        f"Fellow {p.school} alum if that helps the read -- Rohan '{your['school'].split(chr(39))[1]}.\n\n"
        if p.school
        else ""
    )

    # Strip leading "I saw" / "I noticed" / "I noticed that" if the user
    # included it in --notes, so we don't double up.
    cleaned_notes = re.sub(
        r"^(i\s+(saw|noticed|read|spotted)\s+(that\s+)?)",
        "",
        p.notes.strip(),
        flags=re.IGNORECASE,
    ).rstrip(".")

    role_hook = ""
    if cleaned_notes:
        role_hook = f"I saw {cleaned_notes}. "
    else:
        role_hook = (
            f"I noticed you run {p.role.lower()} at {p.company} -- "
            "the kind of role I'd love to learn from. "
        )

    body = textwrap.dedent(
        f"""\
        Hi {p.first_name} -- thanks for connecting.

        {school_hook}I'm a Dartmouth undergrad researching {your['research_topic']}. {role_hook}Most brand folks I've talked to so far do MMM from the agency + Google Trends + vibes -- curious if that matches your experience at {p.company}.

        Could I borrow 15 minutes next week to hear how you measure if a campaign actually worked? Not selling anything. {your['tool_mention']}

        -- {your['name']} ({your['school']})"""
    )
    return body


# ── Claude mode ───────────────────────────────────────────────────────────────

CLAUDE_SYSTEM_PROMPT = """\
You write cold-outreach LinkedIn messages for an undergraduate student doing
customer-discovery research on physical-media measurement (TV, OOH, podcast,
radio). The goal of the messages is to get a 15-minute discovery call, NOT to
sell anything.

You will be given:
  - The undergrad's identity (name, school + class year, research topic, tool)
  - A LinkedIn profile of the prospect (raw pasted text)

You will output TWO messages and nothing else:

  1. CONNECTION REQUEST NOTE
     - Strict cap: 290 characters (LinkedIn limit is 300)
     - First-name basis
     - State who you are, school + class year, research topic in one breath
     - End with "not selling -- open?" or similar
     - Reference one specific detail you noticed about them or their company IF
       it makes the note feel personal without being creepy
     - If they're a Dartmouth alum, lead with that

  2. FIRST DM (sent after they accept)
     - Under 110 words
     - Open with thanks for connecting
     - One sentence with a specific observation about the prospect's company /
       role / public posts (use the profile you were given)
     - One sentence framing the research: "Most folks I've talked to do X+Y to
       justify TV/OOH budgets -- curious how it works at [company]"
     - Brief, honest mention of the tool -- but never as a pitch
     - Specific 15-minute ask, soft close
     - Sign off with name + school+class year

Rules:
  - Never overpromise or use words like "revolutionary," "innovative,"
    "game-changing"
  - Never use ChatGPT-style filler ("I hope this finds you well", "I came across
    your profile and was incredibly impressed")
  - Voice: smart undergrad, slightly self-deprecating, learning-mode
  - The prospect's time is more valuable than yours -- acknowledge that

Output format:
  --- CONNECTION REQUEST (___ chars) ---
  <text>

  --- FIRST DM (___ words) ---
  <text>
"""


def claude_generate(profile_text: str, your: dict) -> str:
    try:
        import anthropic
    except ImportError:
        print("Install the Anthropic SDK first:", file=sys.stderr)
        print("  pip install anthropic", file=sys.stderr)
        sys.exit(1)

    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        print("Set ANTHROPIC_API_KEY in your environment first.", file=sys.stderr)
        sys.exit(1)

    user_msg = textwrap.dedent(f"""\
        Undergrad's context:
          Name: {your['name']}
          School + class: {your['school']}
          Research topic: {your['research_topic']}
          Tool to mention casually: {your['tool_mention']}

        LinkedIn profile of the prospect (pasted from their public page):
        ---
        {profile_text}
        ---

        Write the two messages now.
    """)

    client = anthropic.Anthropic(api_key=api_key)
    resp = client.messages.create(
        model="claude-opus-4-5",
        max_tokens=900,
        system=CLAUDE_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_msg}],
    )
    return resp.content[0].text


# ── Paste-mode profile parsing (best-effort) ──────────────────────────────────

def parse_profile_text(text: str) -> Prospect:
    """Best-effort extraction of name/role/company from raw LinkedIn paste."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    name = lines[0] if lines else "there"
    first_name = name.split()[0] if name else "there"

    # LinkedIn profiles usually have role on line 2-3, formatted as
    # "Senior Brand Manager at Company" or "Title · Company"
    role = ""
    company = ""
    for line in lines[1:6]:
        if " at " in line:
            role, _, company = line.partition(" at ")
            break
        if " · " in line:
            role, _, company = line.partition(" · ")
            break
        if " @ " in line:
            role, _, company = line.partition(" @ ")
            break

    school = ""
    for line in lines:
        if "Dartmouth" in line:
            m = re.search(r"Dartmouth.*?(\d{4})", line)
            if m:
                school = f"Dartmouth '{m.group(1)[-2:]}"
                break

    return Prospect(
        name=name.strip(),
        first_name=first_name.strip(),
        role=role.strip() or "[role unknown]",
        company=company.strip() or "[company unknown]",
        school=school,
    )


# ── CLI ───────────────────────────────────────────────────────────────────────

def build_argparser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="outreach_gen",
        description="Generate personalised cold-DM messages for the billboard "
                    "discovery sprint.",
    )

    # Your context
    parser.add_argument("--your-name", default=DEFAULT_YOUR_NAME)
    parser.add_argument(
        "--your-school", default=DEFAULT_YOUR_SCHOOL,
        help="e.g. \"Dartmouth '28\" -- used in sign-off + school hook",
    )
    parser.add_argument(
        "--research-topic",
        default=DEFAULT_RESEARCH_TOPIC,
        help="Long form, used in the DM body",
    )
    parser.add_argument(
        "--research-topic-short",
        default="how brands measure TV, OOH, and podcast spend",
        help="Short form, used in the connection note",
    )
    parser.add_argument(
        "--tool-mention",
        default=DEFAULT_TOOL_MENTION,
        help="One-line, honest description of the tool you built",
    )

    # Mode
    parser.add_argument(
        "--use-claude", action="store_true",
        help="Use the Claude API for richer personalisation",
    )
    parser.add_argument(
        "--paste", action="store_true",
        help="Read LinkedIn profile text from stdin (Ctrl-Z + Enter on Windows)",
    )

    # Prospect (template-mode args)
    parser.add_argument("--name", help="Prospect's full name")
    parser.add_argument("--role", help="Prospect's role title")
    parser.add_argument("--company", help="Prospect's company")
    parser.add_argument(
        "--notes", default="",
        help="One thing you noticed about them or their company "
             "(e.g. 'they ran a Super Bowl ad in Feb')",
    )
    parser.add_argument(
        "--school", default="",
        help="Prospect's school + class year if they're a fellow alum "
             "(e.g. \"Dartmouth '15\")",
    )

    return parser


def main() -> int:
    parser = build_argparser()
    args = parser.parse_args()

    your = {
        "name": args.your_name,
        "school": args.your_school,
        "research_topic": args.research_topic,
        "research_topic_short": args.research_topic_short,
        "tool_mention": args.tool_mention,
    }

    if args.use_claude or args.paste:
        print("Paste the LinkedIn profile text. Press Ctrl-Z + Enter "
              "(Windows) or Ctrl-D (Mac/Linux) when done:", file=sys.stderr)
        profile_text = sys.stdin.read().strip()
        if not profile_text:
            print("No profile text provided.", file=sys.stderr)
            return 2

        if args.use_claude:
            print(claude_generate(profile_text, your))
            return 0

        prospect = parse_profile_text(profile_text)
    else:
        if not (args.name and args.role and args.company):
            print("Must provide --name, --role, --company "
                  "(or use --paste / --use-claude).", file=sys.stderr)
            parser.print_help()
            return 2
        prospect = Prospect(
            name=args.name,
            first_name=args.name.split()[0],
            role=args.role,
            company=args.company,
            notes=args.notes,
            school=args.school,
        )

    note = template_connection_note(prospect, your)
    dm = template_first_dm(prospect, your)

    print(f"--- CONNECTION REQUEST ({len(note)} chars) ---")
    print(note)
    print()
    word_count = len(dm.split())
    print(f"--- FIRST DM ({word_count} words) ---")
    print(dm)
    return 0


if __name__ == "__main__":
    sys.exit(main())
