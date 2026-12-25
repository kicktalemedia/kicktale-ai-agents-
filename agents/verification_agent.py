
import os
import re
import ipaddress
import socket
from urllib.parse import urlparse
from concurrent.futures import ThreadPoolExecutor, as_completed

import feedparser
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from groq import Groq, RateLimitError
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

load_dotenv()

router = APIRouter()

APP_VERSION = "4.0.0"

GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

RSS_FEEDS = [
    "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "https://www.espn.com/espn/rss/soccer/news",
    "https://www.skysports.com/rss/12040"
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; KICKTALEBot/4.0)"
}

REQUEST_TIMEOUT = 12
MAX_ARTICLE_LENGTH = 1500

TRUSTED_NEWS_DOMAINS = [
    "bbc.co.uk",
    "bbc.com",
    "espn.com",
    "skysports.com",
    "reuters.com",
    "theguardian.com",
    "apnews.com",
    "theathletic.com",
    "goal.com",
    "uefa.com",
    "fifa.com",
    "premierleague.com",
    "laliga.com",
    "bundesliga.com",
    "legaseriea.it",
    "ligue1.com",
    "thefa.com"
]


# --------------------------------------------------
# REQUEST MODEL
# --------------------------------------------------

class VerificationRequest(BaseModel):
    topic: str = Field(min_length=3, max_length=300)
    claims: list[str] = Field(min_length=1, max_length=10)
    source_urls: list[str] = Field(default_factory=list, max_length=10)


# --------------------------------------------------
# GENERAL HELPERS
# --------------------------------------------------

def clean_text(value):
    value = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", value).strip()


def get_domain(url):
    try:
        return urlparse(url).hostname.lower().removeprefix("www.")
    except Exception:
        return ""


def is_trusted_news_domain(url):

    domain = get_domain(url)

    return any(
        domain == trusted or domain.endswith("." + trusted)
        for trusted in TRUSTED_NEWS_DOMAINS
    )


def validate_source_url(url):
    """
    Accept only HTTP/HTTPS URLs from recognised
    football news or competition domains.
    """

    try:

        parsed = urlparse(url)

        if parsed.scheme not in ("http", "https"):
            return False

        if not parsed.hostname:
            return False

        if not is_trusted_news_domain(url):
            return False

        # Reject direct IP addresses.
        try:
            ipaddress.ip_address(parsed.hostname)
            return False
        except ValueError:
            pass

        # Reject private or local IP addresses.
        addresses = socket.getaddrinfo(
            parsed.hostname,
            None
        )

        for address in addresses:

            ip = ipaddress.ip_address(
                address[4][0]
            )

            if not ip.is_global:
                return False

        return True

    except Exception:
        return False


# --------------------------------------------------
# ARTICLE EXTRACTION
# --------------------------------------------------

def fetch_article_text(url):

    if not validate_source_url(url):
        return None

    try:

        response = requests.get(
            url,
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT,
            allow_redirects=False
        )

        response.raise_for_status()

        if "text/html" not in response.headers.get(
            "Content-Type", ""
        ).lower():
            return None

        soup = BeautifulSoup(
            response.text,
            "html.parser"
        )

        for element in soup([
            "script", "style", "nav", "footer",
            "header", "aside", "form"
        ]):
            element.decompose()

        paragraphs = soup.find_all("p")

        content = " ".join(
            clean_text(paragraph.get_text(" "))
            for paragraph in paragraphs
        )

        content = re.sub(
            r"\s+", " ", content
        ).strip()

        if len(content) < 150:
            return None

        return content[:MAX_ARTICLE_LENGTH]

    except Exception as error:

        print(
            f"Article extraction error: "
            f"{url} - {error}"
        )

        return None


# --------------------------------------------------
# RELATED NEWS DISCOVERY
# --------------------------------------------------

def find_related_news(topic, claims, limit=6):

    search_terms = set(
        re.findall(
            r"[a-zA-Z0-9]+",
            (topic + " " + " ".join(claims)).lower()
        )
    )

    stop_words = {
        "the", "and", "for", "with", "that",
        "this", "from", "has", "have", "are",
        "was", "were", "will", "into", "their",
        "about", "after", "before", "been"
    }

    search_terms -= stop_words

    matches = {}

    for feed_url in RSS_FEEDS:

        try:

            feed = feedparser.parse(feed_url)

            for entry in feed.entries:

                title = clean_text(
                    entry.get("title", "")
                )

                summary = clean_text(
                    entry.get("summary", "")
                )

                combined = (
                    title + " " + summary
                ).lower()

                matching_terms = [
                    term for term in search_terms
                    if len(term) > 2 and term in combined
                ]

                if len(matching_terms) < 2:
                    continue

                url = entry.get("link")

                if not url or url in matches:
                    continue

                matches[url] = {
                    "title": title,
                    "url": url,
                    "source": feed.feed.get(
                        "title", feed_url
                    ),
                    "summary": summary[:700],
                    "matching_terms": matching_terms
                }

        except Exception as error:

            print(
                f"Verification RSS error: {error}"
            )

    return list(matches.values())[:limit]


# --------------------------------------------------
# PREPARE VERIFICATION EVIDENCE
# --------------------------------------------------

def prepare_verification_evidence(
    source_urls,
    related_articles
):

    urls = []

    for url in source_urls:

        if url not in urls:
            urls.append(url)

    for article in related_articles:

        if article["url"] not in urls:
            urls.append(article["url"])

    evidence = []

    with ThreadPoolExecutor(max_workers=4) as executor:

        future_map = {
            executor.submit(fetch_article_text, url): url
            for url in urls[:10]
        }

        for future in as_completed(future_map):

            url = future_map[future]

            try:

                content = future.result()

                if content:

                    evidence.append({
                        "url": url,
                        "domain": get_domain(url),
                        "content": content,
                        "status": "full article text extracted"
                    })

            except Exception as error:

                print(
                    f"Verification extraction failed: "
                    f"{url} - {error}"
                )

    return evidence


# --------------------------------------------------
# AI CLAIM VERIFICATION
# --------------------------------------------------

def verify_claims_with_ai(topic, claims, evidence):

    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="Groq API key is missing."
        )

    instructions = """
You are the KICKTALE Football Fact Verification Agent.

Your task is to assess football-related factual claims
using ONLY the evidence supplied in the user message.

IMPORTANT:
- Do not invent facts, statistics, quotes or sources.
- Do not use your own background knowledge as evidence.
- Do not claim that you searched the entire internet.
- Do not claim that a club officially confirmed something
  unless the supplied evidence shows an official statement.
- A news report is not an official announcement.
- Multiple articles repeating the same original report
  do not automatically count as independent confirmation.
- An article headline alone is not sufficient proof.
- If evidence is missing, classify the claim as UNVERIFIED.
- Clearly distinguish current facts from predictions.
- Treat transfer speculation as RUMOUR unless stronger
  evidence supports a different classification.
- Treat opinions and predictions as OPINION.

CLASSIFICATION:

CONFIRMED:
Directly supported by reliable evidence, preferably
an official club, league or federation source.

REPORTED:
Credibly reported by an identifiable independent
sports journalism source, but not officially confirmed.

RUMOUR:
Speculative transfer or other unconfirmed reporting.

OPINION:
A prediction, interpretation or personal assessment.

UNVERIFIED:
The supplied evidence does not sufficiently support
or contradict the claim.

SOURCE ASSESSMENT:
- Identify the domain and source.
- Distinguish official sources from journalism.
- Do not assume a source is official just because
  it reports an official statement.
- Mention when article extraction is incomplete.
- Explain whether sources appear independent.

For EVERY claim provide:
1. Original claim.
2. Classification.
3. Evidence supporting the claim.
4. Evidence contradicting the claim, if any.
5. Source URLs.
6. Confidence: High, Medium or Low.
7. What still needs checking.

FINAL REPORT:
- Topic
- Overall assessment
- Claim-by-claim results
- Important missing evidence
- Safe facts that may be used in a video
- Claims that must not be presented as established facts
- Recommended next step

Be conservative. Accuracy is more important than
making a story sound exciting.

Return a clear, structured report.
"""

    evidence_material = []

    for index, item in enumerate(evidence, start=1):

        evidence_material.append({
            "source_number": index,
            "domain": item["domain"],
            "url": item["url"],
            "content": item["content"][:1200],
            "extraction_status": item["status"]
        })

    client = Groq(api_key=api_key)

    response = client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {
                "role": "system",
                "content": instructions
            },
            {
                "role": "user",
                "content": (
                    f"TOPIC:\n{topic}\n\n"
                    f"CLAIMS TO VERIFY:\n{claims}\n\n"
                    f"AVAILABLE EVIDENCE:\n"
                    f"{evidence_material}\n\n"
                    "Assess every claim separately. "
                    "If evidence is insufficient, say so."
                )
            }
        ],
        temperature=0.1,
        max_tokens=2200
    )

    return response.choices[0].message.content


# --------------------------------------------------
# FACT VERIFICATION ENDPOINT
# --------------------------------------------------

@router.post("/verify-story")
def verify_story(request: VerificationRequest):

    if not os.getenv("GROQ_API_KEY"):
        raise HTTPException(
            status_code=500,
            detail="Groq API key is missing."
        )

    claims = list(dict.fromkeys(
        claim.strip()
        for claim in request.claims
        if claim.strip()
    ))

    if not claims:

        raise HTTPException(
            status_code=400,
            detail="At least one non-empty claim is required."
        )

    accepted_urls = []
    rejected_urls = []

    for url in request.source_urls:

        if validate_source_url(url):
            accepted_urls.append(url)
        else:
            rejected_urls.append(url)

    try:

        related_articles = find_related_news(
            request.topic,
            claims,
            limit=6
        )

        evidence = prepare_verification_evidence(
            accepted_urls,
            related_articles
        )

        report = verify_claims_with_ai(
            request.topic,
            claims,
            evidence
        )

        return {
            "brand": "KICKTALE",
            "agent": "Football Fact Verification Agent",
            "version": APP_VERSION,
            "status": "completed",
            "topic": request.topic,
            "claims_submitted": len(claims),
            "related_articles_found": len(related_articles),
            "articles_extracted": len(evidence),
            "supplied_urls_rejected": rejected_urls,
            "verification_report": report,
            "evidence_sources": evidence,
            "additional_articles_found": [
                {
                    "title": article["title"],
                    "source": article["source"],
                    "url": article["url"]
                }
                for article in related_articles
            ],
            "limitations": [
                "RSS discovery is limited to the configured feeds.",
                "Not every discovered article can be extracted.",
                "The report is an AI evidence assessment, not a guarantee of truth.",
                "Official confirmation must be checked when relevant."
            ]
        }

    except RateLimitError as error:

        print(
            f"Groq verification rate limit: {error}"
        )

        raise HTTPException(
            status_code=429,
            detail="Groq token limit reached. Wait before trying again."
        )

    except HTTPException:
        raise

    except Exception as error:

        print(f"Verification error: {error}")

        raise HTTPException(
            status_code=500,
            detail="Verification failed. Check Render logs."
        )
