
import os
import re
import html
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

APP_VERSION = "4.1.0"
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

RSS_FEEDS = [
    "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "https://www.espn.com/espn/rss/soccer/news",
    "https://www.skysports.com/rss/12040",
]

TRUSTED_NEWS_DOMAINS = {
    "bbc.co.uk",
    "bbc.com",
    "espn.com",
    "espn.co.uk",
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
}

STOP_WORDS = {
    "about", "after", "again", "against", "among", "also",
    "been", "before", "being", "between", "could", "does",
    "during", "from", "have", "into", "just", "more",
    "most", "other", "over", "said", "same", "should",
    "some", "such", "than", "that", "their", "them",
    "then", "there", "these", "they", "this", "those",
    "through", "under", "very", "were", "what", "when",
    "where", "which", "while", "with", "would", "your",
    "football", "footballer", "soccer", "news", "story",
    "claim", "claims", "reported", "report",
}


class VerificationRequest(BaseModel):
    topic: str = Field(min_length=5, max_length=300)
    claims: list[str] = Field(min_length=1, max_length=10)
    source_urls: list[str] = Field(default_factory=list, max_length=10)


def clean_text(text):
    text = html.unescape(str(text or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def get_domain(url):
    try:
        return (urlparse(url).hostname or "").lower().removeprefix("www.")
    except Exception:
        return ""


def is_trusted_news_domain(domain):
    return any(
        domain == trusted or domain.endswith("." + trusted)
        for trusted in TRUSTED_NEWS_DOMAINS
    )


def validate_source_url(url):
    try:
        parsed = urlparse(url)

        if parsed.scheme not in ("http", "https"):
            return False

        if not parsed.hostname:
            return False

        domain = get_domain(url)

        if not is_trusted_news_domain(domain):
            return False

        # Reject direct IP addresses.
        try:
            ipaddress.ip_address(domain)
            return False
        except ValueError:
            pass

        # Reject private or non-public DNS destinations.
        addresses = socket.getaddrinfo(
            domain, None, type=socket.SOCK_STREAM
        )

        if not addresses:
            return False

        for address in addresses:
            ip = ipaddress.ip_address(address[4][0])

            if not ip.is_global:
                return False

        return True

    except Exception:
        return False


def fetch_article_text(url):
    if not validate_source_url(url):
        return None

    try:
        response = requests.get(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 KICKTALE Research Bot"
            },
            timeout=12,
            allow_redirects=False,
        )

        if response.status_code != 200:
            return None

        content_type = response.headers.get("Content-Type", "")

        if "text/html" not in content_type.lower():
            return None

        soup = BeautifulSoup(response.text, "html.parser")

        for element in soup([
            "script", "style", "nav", "footer",
            "header", "aside", "form"
        ]):
            element.decompose()

        paragraphs = [
            clean_text(p.get_text(" ", strip=True))
            for p in soup.find_all("p")
        ]

        paragraphs = [
            p for p in paragraphs if len(p) > 40
        ]

        article_text = " ".join(paragraphs)

        return article_text[:2000] if article_text else None

    except requests.RequestException:
        return None
    except Exception:
        return None


def extract_keywords(text):
    words = re.findall(
        r"[a-zA-Z0-9]+",
        clean_text(text).lower()
    )

    return {
        word for word in words
        if len(word) > 2 and word not in STOP_WORDS
    }


def calculate_relevance(topic, claims, title, summary):
    topic_words = extract_keywords(topic)

    claim_words = set()

    for claim in claims:
        claim_words.update(extract_keywords(claim))

    article_words = extract_keywords(
        title + " " + summary
    )

    # Topic and claim keywords have different importance.
    topic_matches = topic_words.intersection(article_words)
    claim_matches = claim_words.intersection(article_words)

    score = (
        len(topic_matches) * 3
        + len(claim_matches) * 2
    )

    # Penalise articles that match neither the topic
    # nor the submitted claims.
    if not topic_matches and not claim_matches:
        return 0

    return score


def collect_related_news(topic, claims):
    articles = {}
    seen_urls = set()

    for feed_url in RSS_FEEDS:
        try:
            feed = feedparser.parse(feed_url)

            for entry in feed.entries:
                url = entry.get("link", "")

                if not url or url in seen_urls:
                    continue

                seen_urls.add(url)

                title = clean_text(
                    entry.get("title", "")
                )

                summary = clean_text(
                    entry.get("summary", "")
                )

                relevance = calculate_relevance(
                    topic,
                    claims,
                    title,
                    summary,
                )

                # Minimum relevance threshold.
                if relevance < 4:
                    continue

                domain = get_domain(url)

                if not is_trusted_news_domain(domain):
                    continue

                articles[url] = {
                    "title": title,
                    "url": url,
                    "domain": domain,
                    "summary": summary,
                    "relevance_score": relevance,
                    "published": entry.get(
                        "published", "Unknown"
                    ),
                }

        except Exception:
            continue

    # Most relevant articles first.
    results = sorted(
        articles.values(),
        key=lambda item: item["relevance_score"],
        reverse=True,
    )

    return results[:10]


def prepare_verification_evidence(topic, claims, source_urls):
    articles = collect_related_news(topic, claims)

    # Add user-supplied URLs only after validation.
    existing_urls = {
        article["url"] for article in articles
    }

    for url in source_urls:
        if url in existing_urls:
            continue

        if not validate_source_url(url):
            continue

        articles.append({
            "title": "User-supplied source",
            "url": url,
            "domain": get_domain(url),
            "summary": "",
            "relevance_score": 0,
            "published": "Unknown",
        })

    extracted = []

    with ThreadPoolExecutor(max_workers=4) as executor:
        future_map = {
            executor.submit(
                fetch_article_text,
                article["url"]
            ): article
            for article in articles
        }

        for future in as_completed(future_map):
            article = future_map[future]

            try:
                content = future.result()

                if content:
                    extracted.append({
                        **article,
                        "content": content,
                        "status": "full article text extracted",
                    })

            except Exception:
                continue

    return extracted


def verify_claims_with_ai(topic, claims, evidence):
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="GROQ_API_KEY is not configured."
        )

    client = Groq(api_key=api_key)

    evidence_material = []

    for index, item in enumerate(evidence, start=1):
        evidence_material.append(
            f"""
SOURCE {index}
Title: {item['title']}
Publisher: {item['domain']}
URL: {item['url']}
Relevance score: {item['relevance_score']}
Content:
{item['content'][:1200]}
"""
        )

    prompt = f"""
You are the KICKTALE Football Fact Verification Agent.

TOPIC:
{topic}

CLAIMS:
{claims}

AVAILABLE EVIDENCE:
{evidence_material}

YOUR TASK:

Assess every submitted claim separately.

Use ONLY the evidence provided above.

CLASSIFICATIONS:

CONFIRMED:
Directly supported by strong primary evidence.

REPORTED:
Credible journalism reports the claim, but primary
confirmation is unavailable.

RUMOUR:
Speculative transfer or news reporting without
sufficient reliable evidence.

OPINION:
An interpretation, prediction, or personal viewpoint.

UNVERIFIED:
Insufficient evidence to support or reject the claim.

STRICT RULES:

1. Never invent facts, quotations, sources, or dates.
2. An unrelated article cannot support a claim.
3. A source must directly address the specific claim.
4. Do not use a source merely because it mentions
   the same club or player.
5. Distinguish direct evidence from background context.
6. Multiple articles from the same publisher count as
   ONE publisher, not independent corroboration.
7. Clearly identify the publisher of every source.
8. Do not upgrade a claim to CONFIRMED just because
   several news articles repeat it.
9. If evidence is insufficient, classify as UNVERIFIED.
10. For transfers, distinguish reported interest from
    an agreed deal and an officially completed transfer.
11. Mention conflicting or outdated information.
12. Do not present unsupported claims as facts.

OUTPUT FORMAT:

# KICKTALE FACT VERIFICATION REPORT

## 1. Claim-by-claim assessment

For each claim include:
- Original claim
- Classification
- Supporting evidence
- Contradicting evidence
- Relevant source URLs
- Confidence: High / Medium / Low
- What remains unverified

## 2. Publisher independence

List distinct publishers and explain whether
the evidence is independently corroborated.

## 3. Overall assessment

Summarise which claims are safe to use.

## 4. Safe facts for a football video

Provide only statements supported by relevant evidence.
Clearly label reported claims.

## 5. Claims that must not be presented as facts

Identify unsupported or misleading statements.

## 6. Recommended next steps

Explain what primary or independent evidence
would improve verification.

Return a detailed but concise editorial report.
"""

    try:
        completion = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a strict football fact-checker. "
                        "Never fabricate evidence."
                    ),
                },
                {
                    "role": "user",
                    "content": prompt,
                },
            ],
            temperature=0.1,
            max_tokens=2200,
        )

        return completion.choices[0].message.content

    except RateLimitError:
        raise HTTPException(
            status_code=429,
            detail="Groq rate limit reached. Please retry later."
        )

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Verification failed: {str(error)}"
        )


@router.post("/verify-story")
def verify_story(request: VerificationRequest):
    evidence = prepare_verification_evidence(
        request.topic,
        request.claims,
        request.source_urls,
    )

    report = verify_claims_with_ai(
        request.topic,
        request.claims,
        evidence,
    )

    unique_publishers = sorted({
        item["domain"] for item in evidence
    })

    return {
        "brand": "KICKTALE",
        "agent": "Football Fact Verification Agent",
        "version": APP_VERSION,
        "status": "completed",
        "topic": request.topic,
        "claims_submitted": len(request.claims),
        "related_articles_found": len(evidence),
        "distinct_publishers": len(unique_publishers),
        "publishers": unique_publishers,
        "articles_extracted": len(evidence),
        "supplied_urls_rejected": [
            url for url in request.source_urls
            if not validate_source_url(url)
        ],
        "verification_report": report,
        "evidence_sources": evidence,
    }
