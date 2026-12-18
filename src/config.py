"""Generator parameters (C03-T07). Every value here is documented in reports/data_generation.md.

Day offsets (``*_day``) count from the first day of the period (day 0), so the same
planted stories and defects appear in the published run and in the scale run.
"""

from datetime import date

MASTER_SEED = 20261217

# Published: 13 full ISO weeks. Scale: 52 full ISO weeks ending on the same day.
PERIODS = {
    "published": {"start": date(2026, 6, 29), "days": 91},
    "scale": {"start": date(2025, 9, 29), "days": 364},
}

SITES = {"North": "America/Mexico_City", "South": "America/Bogota"}
HELPDESK_TZ = "America/Mexico_City"  # account time zone: daily helpdesk and CSAT files are cut on this calendar

# team -> default shift start (local hour), weekly team-meeting weekday (0 = Monday)
TEAMS = {
    "Aurora": {"start_hour": 7, "meeting_weekday": 1},
    "Boreal": {"start_hour": 9, "meeting_weekday": 2},
    "Cedar": {"start_hour": 9, "meeting_weekday": 3},
    "Delta": {"start_hour": 13, "meeting_weekday": 1},
    "Ember": {"start_hour": 11, "meeting_weekday": 4},
}
SUPERVISORS = {
    "Aurora": "Renata Valdés",
    "Boreal": "Tomás Echeverría",
    "Cedar": "Gloria Inzunza",
    "Delta": "Fabián Quiroga",
    "Ember": "Noemí Arriaga",
}
QA_EVALUATORS = ["Patricia Lozano", "Hugo Bermúdez", "Clara Montoya"]

AGENTS_PER_TEAM = 10
SKILL_SHARES = {"voice": 0.30, "digital": 0.30, "blended": 0.40}
OFF_DAY_PATTERNS = [((5, 6), 0.55), ((6, 0), 0.15), ((4, 5), 0.10), ((0, 1), 0.10), ((2, 3), 0.10)]
ABSENCE_BETA = (2.0, 38.0)  # mean 5 %

# Team effects (small, except the planted ones)
TEAM_AHT_MULT = {"Aurora": 1.00, "Boreal": 0.97, "Cedar": 1.03, "Delta": 1.02, "Ember": 0.98}
TEAM_QA_OFFSET = {"Aurora": 1.0, "Boreal": 0.0, "Cedar": -1.0, "Delta": -8.0, "Ember": 1.0}  # P1
TEAM_CSAT_OFFSET = {"Aurora": 0.0, "Boreal": 0.05, "Cedar": 0.0, "Delta": -0.15, "Ember": 0.05}

# Agent latent traits
SPEED_QUALITY_RHO = -0.30
SPEED_AHT_COEF = 0.10           # aht_mult = exp(-coef * speed)
LEARNING_DEPTH = 0.35           # efficiency = 1 - depth * exp(-tenure_days / tau)
LEARNING_TAU = 25.0
TRAINING_DAYS = 5               # first worked days mostly in Training

# Shift and states (minutes)
SHIFT_MIN = 510                 # 8 h paid + 30 min lunch
LOGIN_JITTER = (-5, 10)
BREAK_MIN, LUNCH_MIN, MEETING_MIN, ONE_ON_ONE_MIN = 15, 30, 30, 20
ONE_ON_ONE_PROB = 0.12
BLENDED_BLOCK_MIN = (45, 90)

# Calls (seconds)
TALK_MEAN, HOLD_MEAN, ACW_MEAN, CALL_GAP_MEAN = 420.0, 60.0, 50.0, 120.0
HOLD_PROB = 0.40
OUTBOUND_SHARE = 0.10
LOGNORMAL_SIGMA = 0.55
DISPOSITIONS = [("resolved", 0.78), ("transferred", 0.08), ("escalated", 0.06), ("callback", 0.08)]

# Tickets (seconds unless noted)
REPLY_MEAN = {"email": 420.0, "chat": 240.0}
CHAT_SHARE = 0.40
REPLY_GAP_MEAN = 60.0
REPLIES_GEOMETRIC_P = 0.55      # replies needed per ticket, capped at MAX_REPLIES
MAX_REPLIES = 4
FOLLOW_UP_PROB = 0.45           # chance the next touch is a follow-up when one is waiting
CUSTOMER_DELAY_MEAN_H = 6.0
INTERNAL_NOTE_PROB = 0.10
REOPEN_PROB = 0.04
REOPEN_DELAY_DAYS = (1, 3)

# CSAT
CSAT_RESPONSE_RATE = 0.15
CSAT_DELAY_MEAN_MIN = {"call": 40.0, "ticket": 600.0}
CSAT_QUALITY_WEIGHT = 0.60
CSAT_CUTS = [-1.92, -1.64, -1.30, -0.15]  # latent -> 1..5; ~85 % satisfied (4-5)
PRE_PERIOD_SURVEYS = 15         # surveys on days 0-2 about contacts from before the period (F4 fallback)

# QA
QA_PER_MONTH = (4, 6)
QA_BASE, QA_QUALITY_COEF, QA_SD = 84.0, 6.0, 6.0
QA_LEARNING_PENALTY = 10.0
QA_CRITICAL_BASE = 0.03
QA_LOOKBACK_DAYS = 14

# Hand-typed names (X2)
NAME_VARIANTS = {"last_first": 0.10, "no_accents": 0.05, "upper": 0.03, "typo": 0.015}

# Planted stories (reports/data_generation.md §6)
PLANTED = {
    "p2_team": "Cedar", "p2_day": 45, "p2_new_supervisor": "Mauricio Elizondo",
    "p3_day": 60, "p3_from": "Boreal", "p3_to": "Ember",
    "p4_day": 28, "p4_size": 5,
    "p5_size": 5, "p5_aht_mult": 0.75, "p5_quality_offset": -1.0,
}

# Export defects (reports/data_generation.md §5)
DEFECTS = {
    "x5_day": 20,                 # calls file exported twice
    "x6_day": 40,                 # ticket events file missing
    "x7_day": 50,                 # new state code "Coaching"
    "x8_leave_day": 35, "x8_hire_day": 49,   # phone login reused
    "x9_days": (60, 75),          # contractor not in roster
    "leaver_days": (55, 70),      # other leavers (no login reuse)
}

SOURCES = ["roster", "team-history", "agent-states", "calls", "ticket-events", "csat", "qa"]
