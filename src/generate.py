"""Synthetic data generator (C03-T07).

Builds seven coherent platform exports for a fictional support operation:
agent profiles -> shifts -> state timelines -> contacts, CSAT and QA, then injects
export defects (X1-X10) and planted stories (P1-P7). Process: reports/data_generation.md.

Usage (from the case folder):
    python -m src.generate                      # published period (91 days)
    python -m src.generate --period scale       # scale run (364 days)
    python -m src.generate --overwrite          # replace an earlier run of the same period
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import config as C

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
UTC = timezone.utc
HELPDESK_TZ = ZoneInfo(C.HELPDESK_TZ)

FIRST_NAMES = [
    "Alejandro", "Andrés", "Ana", "Beatriz", "Brian", "Camila", "Carlos", "Daniel", "Diana", "Emma",
    "Eduardo", "Elena", "Fernanda", "Gabriel", "Héctor", "Inés", "Iván", "Jimena", "José", "Julia",
    "Kevin", "Laura", "Lucía", "Manuel", "María", "Martín", "Natalia", "Óscar", "Paola", "Raúl",
    "Ramón", "Sara", "Sofía", "Teresa", "Tomás", "Valentina", "Víctor", "Ximena", "Yolanda", "Zoe",
]
LAST_NAMES = [
    "Acuña", "Aguilar", "Benítez", "Cabrera", "Campos", "Castro", "Cortés", "Cruz", "Delgado", "Duarte",
    "Esquivel", "Flores", "Franco", "Fuentes", "Gómez", "Hernández", "Herrera", "Ibáñez", "Lara", "Martínez",
    "Medina", "Méndez", "Molina", "Morales", "Navarro", "Núñez", "Ortiz", "Paredes", "Pérez", "Ramírez",
    "Reyes", "Ríos", "Rojas", "Romero", "Salazar", "Silva", "Soto", "Torres", "Vargas", "Vega",
]


# ---------------------------------------------------------------- helpers

def strip_accents(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))


def lognormal(rng: np.random.Generator, mean: float, sigma: float = C.LOGNORMAL_SIGMA) -> float:
    return float(rng.lognormal(math.log(mean) - sigma ** 2 / 2, sigma))


def weighted_choice(rng: np.random.Generator, options: list):
    values, weights = zip(*options)
    return values[int(rng.choice(len(values), p=np.array(weights) / sum(weights)))]


def hms(seconds: int) -> str:
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


# ---------------------------------------------------------------- model

@dataclass
class Ticket:
    ticket_id: str
    channel: str
    required: int
    replies: int = 0
    ready_at: datetime | None = None


@dataclass
class Agent:
    employee_id: str
    first: str
    last: str
    site: str
    team: str
    skill: str
    hire: date
    term: date | None
    login: str
    email: str
    speed: float
    quality: float
    absence: float
    shift_offset: int
    off_days: tuple
    fast: bool = False
    in_roster: bool = True
    transfers: list = field(default_factory=list)      # [(from_date, team)]
    worked_days: int = 0
    open_tickets: list = field(default_factory=list)
    contacts: list = field(default_factory=list)       # [(local_date, type, id)]

    @property
    def display(self) -> str:
        return f"{self.first} {self.last}"

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(C.SITES[self.site])

    def employed(self, day: date) -> bool:
        return self.hire <= day and (self.term is None or day <= self.term)

    def team_on(self, day: date) -> str:
        team = self.team
        for start, new_team in self.transfers:
            if day >= start:
                team = new_team
        return team

    def efficiency(self, day: date) -> float:
        tenure = (day - self.hire).days
        return 1.0 - C.LEARNING_DEPTH * math.exp(-tenure / C.LEARNING_TAU)

    def handle_mult(self, day: date) -> float:
        mult = math.exp(-C.SPEED_AHT_COEF * self.speed) * C.TEAM_AHT_MULT[self.team_on(day)]
        if self.fast:
            mult *= C.PLANTED["p5_aht_mult"]
        return mult / self.efficiency(day)


class Generator:
    def __init__(self, start: date, days: int, seed: int):
        self.start, self.days, self.seed = start, days, seed
        self.end = start + timedelta(days=days - 1)
        streams = np.random.SeedSequence(seed).spawn(7)
        (self.r_agents, self.r_sched, self.r_states, self.r_calls,
         self.r_tickets, self.r_csat, self.r_qa) = [np.random.default_rng(s) for s in streams]
        self.agents: list[Agent] = []
        self.rows = defaultdict(list)
        self.counters = defaultdict(int)
        self.agent_days = []   # summary only, not exported

    def day(self, offset: int) -> date:
        return self.start + timedelta(days=offset)

    def next_id(self, kind: str, prefix: str, width: int, base: int = 0) -> str:
        self.counters[kind] += 1
        return f"{prefix}{base + self.counters[kind]:0{width}d}"

    # ------------------------------------------------------------ agents

    def build_agents(self) -> None:
        rng = self.r_agents
        pairs = [(f, l) for f in FIRST_NAMES for l in LAST_NAMES]
        order = rng.permutation(len(pairs))
        name_iter = iter(pairs[i] for i in order)
        emails: set[str] = set()

        def make(team: str, hire: date, skill: str | None = None, in_roster: bool = True,
                 login: str | None = None) -> Agent:
            first, last = next(name_iter)
            eid = self.next_id("employee", "E", 4, 1000)
            base = f"{strip_accents(first)}.{strip_accents(last)}".lower()
            email = f"{base}@example.com"
            n = 2
            while email in emails:
                email, n = f"{base}{n}@example.com", n + 1
            emails.add(email)
            z1, z2 = rng.standard_normal(2)
            rho = C.SPEED_QUALITY_RHO
            agent = Agent(
                employee_id=eid, first=first, last=last,
                site=str(rng.choice(sorted(C.SITES))), team=team,
                skill=skill or weighted_choice(rng, list(C.SKILL_SHARES.items())),
                hire=hire, term=None,
                login=login or f"{strip_accents(first[0] + last).lower()}{int(eid[1:]) % 100:02d}",
                email=email, speed=float(z1), quality=float(rho * z1 + math.sqrt(1 - rho ** 2) * z2),
                absence=float(rng.beta(*C.ABSENCE_BETA)),
                shift_offset=int(rng.choice([0, 15, 30])),
                off_days=weighted_choice(rng, C.OFF_DAY_PATTERNS), in_roster=in_roster)
            self.agents.append(agent)
            return agent

        initial = {team: [make(team, self.start - timedelta(days=int(rng.integers(120, 1500))))
                          for _ in range(C.AGENTS_PER_TEAM)] for team in C.TEAMS}
        p, d = C.PLANTED, C.DEFECTS

        # P5: fast agents with lower quality (voice or blended, so they have AHT)
        voice_capable = [a for team in C.TEAMS for a in initial[team] if a.skill != "digital"]
        for idx in rng.choice(len(voice_capable), p["p5_size"], replace=False):
            a = voice_capable[int(idx)]
            a.fast, a.quality = True, a.quality + p["p5_quality_offset"]

        # P3: one Boreal agent moves to Ember
        mover = next(a for a in initial[p["p3_from"]] if not a.fast)
        mover.transfers.append((self.day(p["p3_day"]), p["p3_to"]))

        # X8: an Aurora agent leaves; the replacement reuses the phone login
        leaver = next(a for a in initial["Aurora"] if a.skill != "digital" and not a.fast)
        leaver.term = self.day(d["x8_leave_day"])
        make("Aurora", self.day(d["x8_hire_day"]), skill=leaver.skill, login=leaver.login)

        # Other leavers
        for team, offset in zip(("Delta", "Ember"), d["leaver_days"]):
            a = next(x for x in reversed(initial[team]) if not x.fast and x is not mover)
            a.term = self.day(offset)

        # P4: new-hire cohort
        teams = list(C.TEAMS)
        for i in range(p["p4_size"]):
            make(teams[i % len(teams)], self.day(p["p4_day"]), skill=["voice", "blended"][i % 2])

        # X9: contractor working in the platforms but missing from the roster
        contractor = make("Ember", self.day(d["x9_days"][0]), skill="blended", in_roster=False,
                          login="ext.contractor01")
        contractor.email, contractor.term = "contractor01@partner.example.com", self.day(d["x9_days"][1])
        contractor.off_days = (5, 6)

    def supervisor_on(self, team: str, day: date) -> str:
        if team == C.PLANTED["p2_team"] and day >= self.day(C.PLANTED["p2_day"]):
            return C.PLANTED["p2_new_supervisor"]
        return C.SUPERVISORS[team]

    # ------------------------------------------------------------ simulation

    def simulate(self) -> None:
        for offset in range(self.days):
            day = self.day(offset)
            for agent in self.agents:
                if not agent.employed(day):
                    continue
                if agent.in_roster:
                    works = day.weekday() not in agent.off_days and self.r_sched.random() >= agent.absence
                else:
                    works = day.weekday() < 5
                if works:
                    self.simulate_day(agent, day, offset)
        self.pre_period_surveys()
        self.qa_evaluations()

    def state(self, agent: Agent, name: str, t0: datetime, a: int, b: int) -> None:
        if b > a:
            self.rows["states"].append((agent.login, name, t0 + timedelta(seconds=a), t0 + timedelta(seconds=b),
                                        agent.employee_id))

    def simulate_day(self, agent: Agent, day: date, offset: int) -> None:
        rs = self.r_states
        team = agent.team_on(day)
        jitter = int(rs.integers(C.LOGIN_JITTER[0], C.LOGIN_JITTER[1] + 1))
        local_start = datetime.combine(day, time(C.TEAMS[team]["start_hour"])) + timedelta(
            minutes=agent.shift_offset + jitter)
        t0 = local_start.replace(tzinfo=agent.tz).astimezone(UTC)
        length = (C.SHIFT_MIN + int(rs.integers(0, 11))) * 60
        agent.worked_days += 1
        new_hire = agent.in_roster and agent.hire >= self.start
        minute = 60

        if new_hire and agent.worked_days <= C.TRAINING_DAYS:
            blocks = [(0, 240 * minute, "Training"), (240 * minute, 270 * minute, "Lunch"),
                      (270 * minute, 450 * minute, "Training")]
        else:
            b1 = (120 + int(rs.integers(-15, 16))) * minute
            lunch = (240 + int(rs.integers(-20, 21))) * minute
            b2 = (390 + int(rs.integers(-15, 16))) * minute
            blocks = [(b1, b1 + C.BREAK_MIN * minute, "Break"), (lunch, lunch + C.LUNCH_MIN * minute, "Lunch"),
                      (b2, b2 + C.BREAK_MIN * minute, "Break")]
            if day.weekday() == C.TEAMS[team]["meeting_weekday"]:
                blocks.append((60 * minute, (60 + C.MEETING_MIN) * minute, "Meeting"))
            if rs.random() < C.ONE_ON_ONE_PROB:
                label = "Coaching" if offset >= C.DEFECTS["x7_day"] else "Meeting"   # X7
                blocks.append((330 * minute, (330 + C.ONE_ON_ONE_MIN) * minute, label))
        blocks.sort()

        productive, cursor = [], 0
        for a, b, name in blocks:
            self.state(agent, name, t0, a, b)
            if a > cursor:
                productive.append((cursor, a))
            cursor = max(cursor, b)
        if length > cursor:
            productive.append((cursor, length))

        stats = {"productive": 0, "calls": 0, "replies": 0, "tickets": set(), "handle": 0}
        for a, b in productive:
            for seg_a, seg_b, channel in self.split_channels(agent, a, b):
                stats["productive"] += seg_b - seg_a
                if channel == "voice":
                    self.voice_segment(agent, day, t0, seg_a, seg_b, stats)
                else:
                    self.digital_segment(agent, day, t0, seg_a, seg_b, stats)
        self.agent_days.append({
            "employee_id": agent.employee_id, "date": day, "team": team, "skill": agent.skill,
            "fast": agent.fast, "new_hire": new_hire, "tenure_days": (day - agent.hire).days,
            "productive_sec": stats["productive"], "calls": stats["calls"], "handle_sec": stats["handle"],
            "replies": stats["replies"], "tickets": len(stats["tickets"]), "in_roster": agent.in_roster})

    def split_channels(self, agent: Agent, a: int, b: int):
        if agent.skill != "blended":
            return [(a, b, agent.skill)]
        segments, t = [], a
        channel = "voice" if self.r_states.random() < 0.5 else "digital"
        while t < b:
            size = int(self.r_states.integers(*C.BLENDED_BLOCK_MIN)) * 60
            segments.append((t, min(b, t + size), channel))
            t += size
            channel = "digital" if channel == "voice" else "voice"
        return segments

    def voice_segment(self, agent, day, t0, a, b, stats) -> None:
        rc, mult, t = self.r_calls, agent.handle_mult(day), a
        while True:
            gap = int(self.r_calls.exponential(C.CALL_GAP_MEAN))
            talk = max(20, int(lognormal(rc, C.TALK_MEAN * mult)))
            hold = int(lognormal(rc, C.HOLD_MEAN)) if rc.random() < C.HOLD_PROB else 0
            acw = max(5, int(lognormal(rc, C.ACW_MEAN * mult)))
            if t + gap + talk + hold + acw > b:
                self.state(agent, "Available", t0, t, b)
                return
            start = t + gap
            self.state(agent, "Available", t0, t, start)
            self.state(agent, "On Call", t0, start, start + talk + hold)
            self.state(agent, "After Call Work", t0, start + talk + hold, start + talk + hold + acw)
            call_id = self.next_id("call", "C", 8)
            direction = "outbound" if rc.random() < C.OUTBOUND_SHARE else "inbound"
            began = t0 + timedelta(seconds=start)
            self.rows["calls"].append((call_id, agent.login, direction, began, talk, hold, acw,
                                       weighted_choice(rc, C.DISPOSITIONS), agent.employee_id))
            agent.contacts.append((day, "call", call_id))
            stats["calls"] += 1
            stats["handle"] += talk + hold + acw
            t = start + talk + hold + acw
            self.maybe_survey(agent, day, "call", call_id, t0 + timedelta(seconds=t))

    def digital_segment(self, agent, day, t0, a, b, stats) -> None:
        rt, mult, t = self.r_tickets, agent.handle_mult(day), a
        self.state(agent, "Digital", t0, a, b)
        while True:
            gap = int(rt.exponential(C.REPLY_GAP_MEAN))
            now = t0 + timedelta(seconds=t + gap)
            ready = [tk for tk in agent.open_tickets if tk.ready_at is not None and tk.ready_at <= now]
            follow_up = bool(ready) and rt.random() < C.FOLLOW_UP_PROB
            if follow_up:
                ticket = ready[0]
            else:
                channel = "chat" if rt.random() < C.CHAT_SHARE else "email"
                required = min(C.MAX_REPLIES, int(rt.geometric(C.REPLIES_GEOMETRIC_P)))
                ticket = Ticket("", channel, required)
            handle = max(30, int(lognormal(rt, C.REPLY_MEAN[ticket.channel] * mult)))
            if t + gap + handle > b:
                return
            begin, end = t + gap, t + gap + handle
            if not follow_up:
                ticket.ticket_id = self.next_id("ticket", "T", 7, 1_000_000)
                agent.open_tickets.append(ticket)
                self.event(agent, ticket, "assigned", t0 + timedelta(seconds=begin))
            if rt.random() < C.INTERNAL_NOTE_PROB:
                self.event(agent, ticket, "internal_note", t0 + timedelta(seconds=begin + handle // 2))
            replied = t0 + timedelta(seconds=end)
            self.event(agent, ticket, "public_reply", replied)
            ticket.replies += 1
            agent.contacts.append((day, "ticket", ticket.ticket_id))
            stats["replies"] += 1
            stats["tickets"].add(ticket.ticket_id)
            if ticket.replies >= ticket.required:
                solved = replied + timedelta(seconds=int(rt.integers(5, 31)))
                self.event(agent, ticket, "solved", solved)
                self.maybe_survey(agent, day, "ticket", ticket.ticket_id, solved)
                reopen = rt.random() < C.REOPEN_PROB
                if reopen:
                    reopened = solved + timedelta(days=int(rt.integers(C.REOPEN_DELAY_DAYS[0], C.REOPEN_DELAY_DAYS[1] + 1)),
                                                  hours=int(rt.integers(0, 6)))
                    # A ticket reopened after its agent left would be reassigned: not simulated, so it stays solved.
                    reopen = agent.term is None or reopened.astimezone(agent.tz).date() <= agent.term
                if reopen:
                    self.event(agent, ticket, "reopened", reopened)
                    ticket.required += 1
                    ticket.ready_at = reopened
                else:
                    agent.open_tickets.remove(ticket)
            else:
                ticket.ready_at = replied + timedelta(hours=lognormal(rt, C.CUSTOMER_DELAY_MEAN_H))
            t = end

    def event(self, agent: Agent, ticket: Ticket, kind: str, when: datetime) -> None:
        self.rows["tickets"].append((self.next_id("event", "EV", 8), ticket.ticket_id, ticket.channel,
                                     agent.email, when, kind, agent.site, agent.employee_id))

    # ------------------------------------------------------------ CSAT and QA

    def typed_name(self, rng: np.random.Generator, agent: Agent) -> str:
        r, v = rng.random(), C.NAME_VARIANTS
        if r < v["last_first"]:
            return f"{agent.last}, {agent.first}"
        r -= v["last_first"]
        if r < v["no_accents"]:
            return strip_accents(agent.display)
        r -= v["no_accents"]
        if r < v["upper"]:
            return agent.display.upper()
        r -= v["upper"]
        if r < v["typo"]:
            last = agent.last
            i = int(rng.integers(1, len(last) - 1))
            return f"{agent.first} {last[:i]}{last[i + 1]}{last[i]}{last[i + 2:]}"
        return agent.display

    def csat_score(self, agent: Agent, day: date) -> int:
        rng = self.r_csat
        latent = (C.CSAT_QUALITY_WEIGHT * agent.quality + C.TEAM_CSAT_OFFSET[agent.team_on(day)]
                  - 0.6 * (1 - agent.efficiency(day)) / C.LEARNING_DEPTH + rng.standard_normal())
        return 1 + sum(latent > cut for cut in C.CSAT_CUTS)

    def maybe_survey(self, agent: Agent, day: date, kind: str, contact_id: str, done: datetime) -> None:
        rng = self.r_csat
        if rng.random() >= C.CSAT_RESPONSE_RATE:
            return
        responded = done + timedelta(minutes=lognormal(rng, C.CSAT_DELAY_MEAN_MIN[kind]))
        self.rows["csat"].append((self.next_id("survey", "S", 7), kind, contact_id, self.typed_name(rng, agent),
                                  responded, self.csat_score(agent, day), agent.site, agent.employee_id))

    def pre_period_surveys(self) -> None:
        """F4: responses on days 0-2 about tickets solved before the period (contact not in the data)."""
        rng = self.r_csat
        pool = [a for a in self.agents if a.in_roster and a.employed(self.start)]
        for _ in range(C.PRE_PERIOD_SURVEYS):
            agent = pool[int(rng.integers(len(pool)))]
            local = datetime.combine(self.day(int(rng.integers(0, 3))), time(int(rng.integers(9, 18)), int(rng.integers(0, 60))))
            responded = local.replace(tzinfo=agent.tz).astimezone(UTC)
            self.rows["csat"].append((self.next_id("survey", "S", 7), "ticket", f"T{int(rng.integers(900_000, 999_999)):07d}",
                                      self.typed_name(rng, agent), responded, self.csat_score(agent, self.start), agent.site,
                                      agent.employee_id))

    def qa_evaluations(self) -> None:
        rng = self.r_qa
        period = [self.day(i) for i in range(self.days)]
        months = sorted({(d.year, d.month) for d in period})
        for agent in self.agents:
            if not agent.in_roster:
                continue
            for year, month in months:
                mdays = [d for d in period if (d.year, d.month) == (year, month)]
                month_len = (date(year + month // 12, month % 12 + 1, 1) - date(year, month, 1)).days
                n = int(round(int(rng.integers(C.QA_PER_MONTH[0], C.QA_PER_MONTH[1] + 1)) * len(mdays) / month_len))
                candidates = [d for d in mdays if d.weekday() < 5 and agent.employed(d)
                              and (d - agent.hire).days > 7]
                if n == 0 or not candidates:
                    continue
                picks = sorted(rng.choice(len(candidates), min(n, len(candidates)), replace=False))
                for idx in picks:
                    when = candidates[int(idx)]
                    pool = [c for c in agent.contacts if when - timedelta(days=C.QA_LOOKBACK_DAYS) <= c[0] < when]
                    if not pool:
                        continue
                    c_day, c_type, c_id = pool[int(rng.integers(len(pool)))]
                    mean = (C.QA_BASE + C.QA_QUALITY_COEF * agent.quality + C.TEAM_QA_OFFSET[agent.team_on(c_day)]
                            - C.QA_LEARNING_PENALTY * (1 - agent.efficiency(c_day)) / C.LEARNING_DEPTH)
                    score = int(np.clip(round(rng.normal(mean, C.QA_SD)), 0, 100))
                    critical = rng.random() < C.QA_CRITICAL_BASE * math.exp(-0.5 * agent.quality)
                    self.rows["qa"].append((self.next_id("qa", "QA", 6), self.typed_name(rng, agent),
                                            C.QA_EVALUATORS[int(rng.integers(len(C.QA_EVALUATORS)))],
                                            when, c_type, c_id, score, "Y" if critical else "N", agent.employee_id))

    # ------------------------------------------------------------ output

    def tables(self) -> dict[str, dict[str, pd.DataFrame]]:
        """Return {source: {file_name: DataFrame}} with defects applied."""
        out: dict[str, dict[str, pd.DataFrame]] = {s: {} for s in C.SOURCES}
        fmt = "%Y-%m-%d %H:%M:%S"

        roster = [a for a in sorted(self.agents, key=lambda a: a.employee_id) if a.in_roster]
        out["roster"]["roster.csv"] = pd.DataFrame([{
            "employee_id": a.employee_id, "first_name": a.first, "last_name": a.last, "site": a.site,
            "hire_date": a.hire.isoformat(), "termination_date": a.term.isoformat() if a.term else "",
            "phone_login": a.login, "agent_email": a.email, "display_name": a.display, "skill": a.skill}
            for a in roster])

        history = []
        p2_day = self.day(C.PLANTED["p2_day"])
        for a in roster:
            cuts = [(a.hire, a.team)] + [(d, t) for d, t in a.transfers]
            for i, (frm, team) in enumerate(cuts):
                to = cuts[i + 1][0] - timedelta(days=1) if i + 1 < len(cuts) else a.term
                pieces = [(frm, to)]
                if team == C.PLANTED["p2_team"] and frm < p2_day and (to is None or to >= p2_day):
                    pieces = [(frm, p2_day - timedelta(days=1)), (p2_day, to)]
                for p_from, p_to in pieces:
                    history.append({"employee_id": a.employee_id, "team": team,
                                    "supervisor": self.supervisor_on(team, p_from),
                                    "valid_from": p_from.isoformat(), "valid_to": p_to.isoformat() if p_to else ""})
        out["team-history"]["team_history.csv"] = pd.DataFrame(history)

        last_utc = self.end + timedelta(days=1)   # late shifts of the last day spill into the next UTC date

        states = defaultdict(list)
        for login, name, a, b, _ in sorted(self.rows["states"], key=lambda r: (r[0], r[2])):
            if a.date() <= last_utc:
                states[a.date()].append((login, name, a.strftime(fmt), b.strftime(fmt), int((b - a).total_seconds())))
        for d, rows in sorted(states.items()):
            df = pd.DataFrame(rows, columns=["Agent Login", "State", "Start Time (UTC)", "End Time (UTC)", "Duration"])
            total = int(df["Duration"].sum())
            df["Duration"] = df["Duration"].map(hms)
            df.loc[len(df)] = ["", "Total", "", "", hms(total)]                       # X4
            out["agent-states"][f"agent_states_{d}.csv"] = df

        calls = defaultdict(list)
        for r in sorted(self.rows["calls"], key=lambda r: r[0]):
            if r[3].date() <= last_utc:
                calls[r[3].date()].append((r[0], r[1], r[2], r[3].strftime("%Y-%m-%dT%H:%M:%SZ"), *r[4:8]))
        for d, rows in sorted(calls.items()):
            df = pd.DataFrame(rows, columns=["call_id", "agent_login", "direction", "start_utc",
                                             "talk_sec", "hold_sec", "acw_sec", "disposition"])
            df.loc[len(df)] = ["TOTAL", "", "", "", int(df["talk_sec"].sum()), int(df["hold_sec"].sum()),
                               int(df["acw_sec"].sum()), ""]                             # X4
            out["calls"][f"calls_{d}.csv"] = df
            if d == self.day(C.DEFECTS["x5_day"]):
                out["calls"][f"calls_{d}_reexport.csv"] = df.copy()                     # X5

        tickets = defaultdict(list)
        for ev, tk, ch, email, when, kind, site, _ in sorted(self.rows["tickets"], key=lambda r: r[0]):
            file_day = when.astimezone(HELPDESK_TZ).date()
            if self.start <= file_day <= self.end:
                local = when.astimezone(ZoneInfo(C.SITES[site])).isoformat(timespec="seconds")
                tickets[file_day].append((ev, tk, ch, email, local, kind))
        for d, rows in sorted(tickets.items()):
            if d == self.day(C.DEFECTS["x6_day"]):
                continue                                                                  # X6
            out["ticket-events"][f"ticket_events_{d}.csv"] = pd.DataFrame(
                rows, columns=["event_id", "ticket_id", "channel", "agent_email", "event_time", "event_type"])

        csat = defaultdict(list)
        for sid, kind, cid, name, when, score, site, _ in sorted(self.rows["csat"], key=lambda r: r[0]):
            file_day = when.astimezone(HELPDESK_TZ).date()
            if self.start <= file_day <= self.end:
                local = when.astimezone(ZoneInfo(C.SITES[site])).strftime(fmt)        # X3: no offset
                csat[file_day].append((sid, kind, cid, name, local, score))
        for d, rows in sorted(csat.items()):
            out["csat"][f"csat_{d}.csv"] = pd.DataFrame(
                rows, columns=["Survey ID", "Contact Type", "Contact ID", "Agent Name", "Responded At", "Score"])

        qa = defaultdict(list)
        for r in sorted(self.rows["qa"], key=lambda r: r[0]):
            qa[f"{r[3]:%Y-%m}"].append((r[0], r[1], r[2], r[3].isoformat(), *r[4:8]))
        for month, rows in sorted(qa.items()):
            out["qa"][f"qa_{month}.csv"] = pd.DataFrame(
                rows, columns=["Evaluation ID", "Evaluated Agent", "Evaluator", "Evaluation Date",
                               "Contact Type", "Contact ID", "Score", "Critical Fail"])
        return out


def config_hash() -> str:
    values = {k: repr(getattr(C, k)) for k in sorted(dir(C)) if k.isupper()}
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()[:16]


def build(period: str, seed: int = C.MASTER_SEED) -> Generator:
    spec = C.PERIODS[period]
    gen = Generator(spec["start"], spec["days"], seed)
    gen.build_agents()
    gen.simulate()
    return gen


def write(gen: Generator, period: str, overwrite: bool, raw_dir: Path = RAW) -> Path:
    prefix = f"{gen.start:%Y-%m}"
    folders = {s: raw_dir / f"{prefix}_synthetic-{s}" for s in C.SOURCES}
    run_file = raw_dir / f"{prefix}_synthetic-run.json"
    existing = [p for p in [*folders.values(), run_file] if p.exists()]
    if existing and not overwrite:
        raise SystemExit(f"Raw data for {prefix} already exists; rerun with --overwrite to regenerate it.")
    for p in existing:
        shutil.rmtree(p) if p.is_dir() else p.unlink()

    files = []
    for source, tables in gen.tables().items():
        folders[source].mkdir(parents=True, exist_ok=True)
        for name, df in tables.items():
            path = folders[source] / name
            encoding = "utf-8-sig" if source == "calls" else "utf-8"               # X10: BOM on one export
            df.to_csv(path, index=False, encoding=encoding, lineterminator="\n")
            files.append({"path": path.relative_to(raw_dir).as_posix(), "rows": len(df),
                          "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    manifest = {"period": period, "start": gen.start.isoformat(), "end": gen.end.isoformat(), "days": gen.days,
                "seed": gen.seed, "config_hash": config_hash(), "files": files}
    run_file.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return run_file


def summary(gen: Generator) -> None:
    ad = pd.DataFrame(gen.agent_days)
    ad = ad[ad["in_roster"]]
    prod_h = ad["productive_sec"] / 3600
    ad["contacts"] = ad["calls"] + ad["tickets"]
    print(f"Roster employees: {sum(a.in_roster for a in gen.agents)} | worked agent-days: {len(ad)}")
    print(f"Calls: {len(gen.rows['calls']):,} | public replies: {int(ad['replies'].sum()):,} | "
          f"ticket events: {len(gen.rows['tickets']):,} | interactions: {int(ad['calls'].sum() + ad['replies'].sum()):,}")
    for skill, g in ad[~ad["new_hire"]].groupby("skill"):
        print(f"  CPH {skill:8s}: {g['contacts'].sum() / (g['productive_sec'].sum() / 3600):.2f}")
    v = ad[ad["calls"] > 0]
    print(f"AHT all: {v['handle_sec'].sum() / v['calls'].sum():.0f} s | fast (P5): "
          f"{v[v['fast']]['handle_sec'].sum() / v[v['fast']]['calls'].sum():.0f} s")
    scores = np.array([r[5] for r in gen.rows["csat"]])
    print(f"CSAT responses: {len(scores):,} | satisfied: {np.mean(scores >= 4):.1%} | mean: {scores.mean():.2f}")
    qa = pd.DataFrame(gen.rows["qa"], columns=["id", "name", "ev", "date", "t", "c", "score", "crit", "emp"])
    print(f"QA evaluations: {len(qa)} | mean: {qa['score'].mean():.1f} | critical: {(qa['crit'] == 'Y').mean():.1%}")
    print(f"Productive hours per worked day (non-training): {prod_h[~ad['new_hire']].mean():.2f}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--period", choices=sorted(C.PERIODS), default="published")
    parser.add_argument("--seed", type=int, default=C.MASTER_SEED)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    gen = build(args.period, args.seed)
    run_file = write(gen, args.period, args.overwrite)
    if not args.quiet:
        summary(gen)
    print(f"Run manifest: {run_file.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
