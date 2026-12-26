import os
import re
import html
import json
import time
import calendar
import socket
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

import feedparser
from dotenv import load_dotenv
from groq import Groq, RateLimitError
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

load_dotenv()
router = APIRouter()

APP_VERSION = "9.6.0"
BRAND = "KICKTALE"
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

AI_ARTICLES_PER_CATEGORY = 4
MAX_SUMMARY_LENGTH = 180
AI_MAX_TOKENS = 1200
MIN_STORY_CANDIDATES = 3
MIN_WINNER_ARTICLES = 2
MIN_WINNER_SOURCES = 2
MAX_CANDIDATES_PER_CATEGORY = 2

REQUEST_DELAY_SECONDS = 5
MAX_RATE_LIMIT_RETRIES = 3
URL_RESOLVE_TIMEOUT = 5

PROMOTION_TERMS = [
    "movie trailer", "film trailer", "official trailer",
    "netflix series", "netflix show", "tv series",
    "streaming series", "movie review", "film review",
    "box office", "cast interview", "celebrity interview",
    "theatre promotion", "theater promotion",
