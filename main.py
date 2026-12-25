
import os
import re
import html
import calendar
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse
import ipaddress
import socket

import feedparser
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from groq import Groq, RateLimitError
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

load_dotenv()

APP_VERSION = "4.0.0"

app = FastAPI(
    title="KICKTALE AI Football Researcher and Fact Checker",
    description="Football trend research, article extraction and claim verification",
    version=APP_VERSION
)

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
# REQUEST MODELS
# --------------------------------------------------

class ResearchRequest(BaseModel):
    niche: str = "European football"
    limit: int = Field(default=10, ge=5, le=15)
    days_back: int = Field(default=7, ge=1, le=30)


class VerificationRequest(BaseModel):
    topic: str = Field(min_length=3, max_length=300)
    claims: list[str] = Field(min_length=1, max_length=10)
    source_urls: list[str] = Field(default_factory=list, max_length=10)


# --------------------------------------------------
# GENERAL HELPERS
# --------------------------------------------------

def clean_text(value):
    value = html.unescape(value or "")
    value = re.sub(r"<[^>]+>", " ", value)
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

        # Reject hostnames resolving to private or local IPs.
        addresses = socket.getaddrinfo(
            parsed.hostname,
            None
        )

        for address in addresses:
            ip = ipaddress.ip_address(address[4][0])

            if not ip.is_global:
                return False

        return True

    except Exception:
        return False


def fetch_article_text(url):
    """
    Extract readable article text from a permitted source.
    """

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

        content = re.sub(r"\s+", " ", content).strip()

        if len(content) < 150:
            return None

        return content[:MAX_ARTICLE_LENGTH]

    except Exception as error:
        print(f"Article extraction error: {url} - {error}")
        return None


# --------------------------------------------------
# FOOTBALL NEWS RESEARCHER
# --------------------------------------------------

def collect_football_news(limit, days_back):
    articles = {}

    cutoff = (
        datetime.now(timezone.utc)
        - timedelta(days=days_back)
    )

    for feed_url in RSS_FEEDS:
        try:
            feed = feedparser.parse(feed_url)

            for entry in feed.entries:
                url = entry.get("link")

                if not url:
                    continue

                parsed_date = (
                    entry.get("published_parsed")
                    or entry.get("updated_parsed")
                )

                if not parsed_date:
                    continue

                published_date = datetime.fromtimestamp(
                    calendar.timegm(parsed_date),
                    tz=timezone.utc
                )

                now = datetime.now(timezone.utc)

                if published_date < cutoff:
                    continue

                if published_date > now + timedelta(days=1):
                    continue

                articles[url] = {
                    "title": clean_text(
                        entry.get("title", "")
                    ),
                    "url": url,
                    "published": published_date.isoformat(),
                    "summary": clean_text(
                        entry.get("summary", "")
                    )[:700],
                    "source": feed.feed.get(
                        "title", feed_url
                    ),
                    "_date": published_date
                }

        except Exception as error:
            print(f"RSS feed error: {error}")

    sorted_articles = sorted(
        articles.values(),
        key=lambda item: item["_date"],
        reverse=True
    )

    selected = sorted_articles[:limit]

    for article in selected:
        article.pop("_date", None)

    return selected


def extract_article(article):
    content = fetch_article_text(article["url"])

    if content:
        article["full_text"] = content
        article["extraction_status"] = "article text extracted"
    else:
        article["full_text"] = article["summary"]
        article["extraction_status"] = (
            "summary only - limited evidence"
        )

    return article


def extract_articles(articles):
    results = []

    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = [
            executor.submit(extract_article, article)
            for article in articles
        ]

        for future in as_completed(futures):
            try:
                results.append(future.result())
            except Exception as error:
                print(f"Extraction task failed: {error}")

    results.sort(
        key=lambda item: item["published"],
        reverse=True
    )

    return results


# --------------------------------------------------
# FACT VERIFICATION AGENT
# --------------------------------------------------

def find_related_news(topic, claims, limit=6):
    """
    Search the existing football RSS feeds for
    additional articles related to the submitted story.

    This is news-source discovery, not a complete
    internet search.
    """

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

                # Require at least two matching terms
                # to reduce unrelated articles.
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
            print(f"Verification RSS error: {error}")

    return list(matches.values())[:limit]


def prepare_verification_evidence(source_urls, related_articles):
    """
    Extract article text from supplied URLs and
    matching RSS-discovered articles.
    """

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
# HOME ENDPOINT
# --------------------------------------------------

@app.get("/")
def home():
    return {
        "brand": "KICKTALE",
        "agent": "Football Researcher and Fact Verification Agent",
        "version": APP_VERSION,
        "status": "online",
        "endpoints": {
            "research": "/research-trends",
            "verification": "/verify-story",
            "documentation": "/docs"
        }
    }


# --------------------------------------------------
# RESEARCH ENDPOINT
# --------------------------------------------------

@app.post("/research-trends")
def research_trends(request: ResearchRequest):

    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="Groq API key is missing."
        )

    articles = collect_football_news(
        request.limit,
        request.days_back
    )

    if not articles:
        raise HTTPException(
            status_code=404,
            detail="No recent dated football articles found."
        )

    extracted_articles = extract_articles(articles)

    research_material = []

    for index, article in enumerate(
        extracted_articles, start=1
    ):
        research_material.append({
            "article_number": index,
            "title": article["title"],
            "source": article["source"],
            "published": article["published"],
            "summary": article["full_text"][:1200],
            "extraction_status": article["extraction_status"],
            "url": article["url"]
        })

    instructions = """
You are the KICKTALE Football Research and Evidence
Assessment Agent.

BRAND:
KICKTALE - Every Goal Has a Story.

MISSION:
Discover strong football storytelling opportunities
for 45-60 second YouTube Shorts.

RULES:
1. Use only supplied article information.
2. Never invent facts, statistics, dates or quotes.
3. Distinguish announcements, reported claims,
   rumours and opinions.
4. Do not claim independent verification.
5. Do not treat repeated reporting as independent
   confirmation.
6. Clearly identify limited evidence.
7. Preserve source URLs.
8. Do not claim access to social media analytics.
9. Editorial scores are estimates, not predictions
   of virality.
10. Do not recommend unauthorized copyrighted footage.

FOR EACH TOPIC INCLUDE:
- Rank
- Suggested video title
- Main story
- Why fans may care
- Opening hook
- Unique storytelling angle
- Supported claims
- Unverified claims
- Evidence quality: Strong, Moderate or Weak
- Source URLs
- Editorial opportunity score out of 100

FINAL REPORT:
1. Number of articles analysed.
2. Up to five strongest opportunities.
3. Rank the opportunities.
4. Select one recommended topic.
5. Explain why it is suitable.
6. Provide a fact-checking checklist before scripting.

Do not force five recommendations.
Keep the report concise and transparent.
"""

    try:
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
                        f"Niche: {request.niche}\n"
                        f"Date range: Last {request.days_back} days\n"
                        f"Current UTC date: "
                        f"{datetime.now(timezone.utc).isoformat()}\n\n"
                        f"Football articles:\n{research_material}"
                    )
                }
            ],
            temperature=0.2,
            max_tokens=1800
        )

        recommendations = (
            response.choices[0].message.content
        )

        full_text_count = sum(
            1 for article in extracted_articles
            if article["extraction_status"]
            == "article text extracted"
        )

        return {
            "brand": "KICKTALE",
            "agent": "Football Researcher with Evidence Assessment",
            "version": APP_VERSION,
            "articles_found": len(extracted_articles),
            "full_text_extracted": full_text_count,
            "summary_only": (
                len(extracted_articles) - full_text_count
            ),
            "date_range_days": request.days_back,
            "recommendations": recommendations,
            "source_material": extracted_articles
        }

    except RateLimitError as error:
        print(f"Groq rate limit error: {error}")

        raise HTTPException(
            status_code=429,
            detail="Groq token limit reached. Please wait before trying again."
        )

    except HTTPException:
        raise

    except Exception as error:
        print(f"Research error: {error}")

        raise HTTPException(
            status_code=500,
            detail="Research failed. Check Render logs."
        )


# --------------------------------------------------
# FACT VERIFICATION ENDPOINT
# --------------------------------------------------

@app.post("/verify-story")
def verify_story(request: VerificationRequest):

    if not os.getenv("GROQ_API_KEY"):
        raise HTTPException(
            status_code=500,
            detail="Groq API key is missing."
        )

    # Remove duplicate claims and URLs.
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

    # Reject unrecognised source domains.
    accepted_urls = []
    rejected_urls = []

    for url in request.source_urls:
        if validate_source_url(url):
            accepted_urls.append(url)
        else:
            rejected_urls.append(url)

    try:
        # Find related reporting in the RSS feeds.
        related_articles = find_related_news(
            request.topic,
            claims,
            limit=6
        )

        # Extract supplied and discovered evidence.
        evidence = prepare_verification_evidence(
            accepted_urls,
            related_articles
        )

        # Ask the LLM to assess every claim.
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
        print(f"Groq verification rate limit: {error}")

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
