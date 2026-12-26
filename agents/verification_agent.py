
import os
import re
import json
import html
import ipaddress
import socket

from urllib.parse import urlparse
from datetime import datetime, timedelta, timezone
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

APP_VERSION = "5.0.0"

GROQ_MODEL = os.getenv(
    "GROQ_MODEL",
    "openai/gpt-oss-120b"
)

RSS_FEEDS = [
    "https://feeds.bbci.co.uk/news/world/rss.xml",
    "https://www.theguardian.com/world/rss",
    "https://www.sciencedaily.com/rss/top/science.xml",
    "https://www.nasa.gov/rss/dyn/breaking_news.rss",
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
    "nature.com",
    "scientificamerican.com",
    "nationalgeographic.com",
    "smithsonianmag.com",
    "history.com",
    "science.org",
    "nasa.gov",
    "noaa.gov",
    "nih.gov",
    "who.int",
    "unesco.org",
    "si.edu",
}

# Sources that can provide primary evidence for KICKTALE's broad subject areas.
# A news article quoting an official is still secondary evidence unless the original
# statement, dataset, paper, archive record, or institutional page is supplied.
PRIMARY_SOURCE_DOMAINS = {
    "nasa.gov", "noaa.gov", "nih.gov", "nsf.gov", "who.int",
    "unesco.org", "si.edu", "loc.gov", "archives.gov", "nationalarchives.gov.uk",
    "europa.eu", "gov.uk", "gov.au", "gov.in", "gov.np",
    "nature.com", "science.org", "cell.com", "pnas.org",
}

STOP_WORDS = {
    "about", "after", "again", "against", "also",
    "among", "been", "before", "being", "between",
    "could", "does", "during", "from", "have",
    "into", "just", "more", "most", "other",
    "over", "said", "same", "should", "some",
    "such", "than", "that", "their", "them",
    "then", "there", "these", "they", "this",
    "those", "through", "under", "very", "were",
    "what", "when", "where", "which", "while",
    "with", "would", "your", "football", "soccer",
    "news", "story", "claim", "claims", "reported",
    "report", "possible", "according", "currently",
}


class VerificationRequest(BaseModel):
    topic: str = Field(min_length=5, max_length=300)

    claims: list[str] = Field(
        min_length=1,
        max_length=10
    )

    source_urls: list[str] = Field(
        default_factory=list,
        max_length=10
    )


def clean_text(text):
    text = html.unescape(str(text or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)

    return text.strip()


def get_domain(url):
    try:
        return (
            urlparse(url).hostname or ""
        ).lower().removeprefix("www.")

    except Exception:
        return ""


def is_trusted_domain(domain):
    return any(
        domain == trusted
        or domain.endswith("." + trusted)
        for trusted in TRUSTED_NEWS_DOMAINS
    )


def is_primary_source(domain):
    return any(
        domain == trusted
        or domain.endswith("." + trusted)
        for trusted in PRIMARY_SOURCE_DOMAINS
    )


def validate_source_url(url):
    try:
        parsed = urlparse(url)

        if parsed.scheme not in ("http", "https"):
            return False

        if not parsed.hostname:
            return False

        domain = get_domain(url)

        if not is_trusted_domain(domain):
            return False

        try:
            ipaddress.ip_address(domain)
            return False
        except ValueError:
            pass

        addresses = socket.getaddrinfo(
            domain,
            None,
            type=socket.SOCK_STREAM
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


def extract_keywords(text):
    words = re.findall(
        r"[a-zA-Z0-9]+",
        clean_text(text).lower()
    )

    return {
        word for word in words
        if len(word) > 2 and word not in STOP_WORDS
    }


def parse_publication_date(entry):
    parsed = entry.get("published_parsed")

    if not parsed:
        parsed = entry.get("updated_parsed")

    if not parsed:
        return None

    try:
        return datetime(
            parsed.tm_year,
            parsed.tm_mon,
            parsed.tm_mday,
            parsed.tm_hour,
            parsed.tm_min,
            parsed.tm_sec,
            tzinfo=timezone.utc
        )

    except (ValueError, TypeError):
        return None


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
            allow_redirects=False
        )

        if response.status_code != 200:
            return None

        content_type = response.headers.get(
            "Content-Type", ""
        )

        if "text/html" not in content_type.lower():
            return None

        soup = BeautifulSoup(
            response.text,
            "html.parser"
        )

        for element in soup([
            "script",
            "style",
            "nav",
            "footer",
            "header",
            "aside",
            "form"
        ]):
            element.decompose()

        paragraphs = [
            clean_text(p.get_text(" ", strip=True))
            for p in soup.find_all("p")
        ]

        paragraphs = [
            p for p in paragraphs
            if len(p) > 40
        ]

        article_text = " ".join(paragraphs)

        return article_text[:2500] if article_text else None

    except Exception:
        return None


def calculate_claim_relevance(claim, title, summary):
    claim_words = extract_keywords(claim)

    article_words = extract_keywords(
        title + " " + summary
    )

    matches = claim_words.intersection(article_words)

    # An article must match at least two meaningful
    # words from the individual claim.
    if len(matches) < 2:
        return 0

    return len(matches)


def collect_news_for_claim(claim, days_back=14):
    results = {}
    cutoff = datetime.now(timezone.utc) - timedelta(
        days=days_back
    )

    for feed_url in RSS_FEEDS:
        try:
            feed = feedparser.parse(feed_url)

            for entry in feed.entries:
                url = entry.get("link", "")

                if not url or url in results:
                    continue

                domain = get_domain(url)

                if not is_trusted_domain(domain):
                    continue

                title = clean_text(
                    entry.get("title", "")
                )

                summary = clean_text(
                    entry.get("summary", "")
                )

                relevance = calculate_claim_relevance(
                    claim,
                    title,
                    summary
                )

                if relevance < 2:
                    continue

                published_date = parse_publication_date(
                    entry
                )

                # Exclude old articles and entries with
                # missing publication dates.
                if not published_date:
                    continue

                if published_date < cutoff:
                    continue

                results[url] = {
                    "title": title,
                    "url": url,
                    "domain": domain,
                    "summary": summary,
                    "relevance_score": relevance,
                    "published": published_date.isoformat(),
                    "primary_source": is_primary_source(
                        domain
                    ),
                }

        except Exception:
            continue

    return sorted(
        results.values(),
        key=lambda item: (
            item["relevance_score"],
            item["published"]
        ),
        reverse=True
    )[:6]


def prepare_claim_evidence(claims, source_urls):
    # Search separately for each claim.
    claim_articles = {}

    for index, claim in enumerate(claims):
        claim_articles[index] = collect_news_for_claim(
            claim
        )

    # Add validated user-supplied sources.
    supplied_articles = []

    for url in source_urls:
        if not validate_source_url(url):
            continue

        supplied_articles.append({
            "title": "User-supplied source",
            "url": url,
            "domain": get_domain(url),
            "summary": "",
            "relevance_score": 0,
            "published": "Unknown",
            "primary_source": is_primary_source(
                get_domain(url)
            ),
        })

    # Build a unique list of articles to extract.
    all_articles = {}

    for articles in claim_articles.values():
        for article in articles:
            all_articles[article["url"]] = article

    for article in supplied_articles:
        all_articles[article["url"]] = article

    extracted_articles = []

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            executor.submit(
                fetch_article_text,
                article["url"]
            ): article
            for article in all_articles.values()
        }

        for future in as_completed(futures):
            article = futures[future]

            try:
                content = future.result()

                if content:
                    extracted_articles.append({
                        **article,
                        "content": content,
                        "status": "full article text extracted"
                    })

            except Exception:
                continue

    # Match extracted evidence back to each claim.
    evidence_by_claim = {}

    for index, claim in enumerate(claims):
        matched = []

        for article in extracted_articles:
            relevance = calculate_claim_relevance(
                claim,
                article["title"],
                article["summary"] + " " + article["content"]
            )

            if relevance >= 2:
                matched.append({
                    **article,
                    "claim_relevance": relevance
                })

        matched.sort(
            key=lambda item: item["claim_relevance"],
            reverse=True
        )

        evidence_by_claim[index] = matched[:5]

    return evidence_by_claim, extracted_articles


def build_verification_prompt(topic, claims, evidence_by_claim):
    claim_material = []

    for index, claim in enumerate(claims):
        sources = evidence_by_claim.get(index, [])

        source_text = []

        for source in sources:
            source_text.append({
                "publisher": source["domain"],
                "title": source["title"],
                "url": source["url"],
                "published": source["published"],
                "primary_source": source["primary_source"],
                "content": source["content"][:1200]
            })

        claim_material.append({
            "claim": claim,
            "relevant_evidence": source_text
        })

    return f"""
You are the KICKTALE Universal Fact and Evidence Verification Agent.

TOPIC:
{topic}

CLAIMS AND THEIR INDIVIDUAL EVIDENCE:
{json.dumps(claim_material, ensure_ascii=False)}

IMPORTANT CLASSIFICATION RULES:

CONFIRMED:
Use only when direct primary evidence is supplied.
Examples: an original research paper or dataset, official government or institutional
statement, archive record, original interview transcript, or original video supplied as evidence.

REPORTED:
A reputable news publisher reports the claim, but
primary evidence is not available.

RUMOUR:
A claim is explicitly speculative, alleged, folkloric, paranormal, or attributed to uncertain sources.

OPINION:
A prediction, analysis or personal interpretation.

UNVERIFIED:
The supplied evidence does not adequately support
the claim.

STRICT RULES:

1. Assess every claim independently.
2. Use only evidence listed for that specific claim.
3. Never use an unrelated article as supporting evidence.
4. Never invent sources, quotes, dates or facts.
5. Do not treat two articles from the same publisher
   as independent corroboration.
6. A journalist reporting an interview is secondary
   evidence, even when quoting an official or expert through a secondary publisher.
7. Do not classify a news report as CONFIRMED.
8. Distinguish observation, interpretation, hypothesis, allegation, folklore, and established fact.
9. Do not present a scientific hypothesis or paranormal report as proven fact.
10. Use the supplied publication dates, not guessed dates.
11. If evidence is insufficient, use UNVERIFIED.
12. Clearly explain limitations.

RETURN VALID JSON ONLY.

Use this structure:

{{
  "claim_results": [
    {{
      "claim": "Original claim",
      "classification": "REPORTED",
      "confidence": "High",
      "supporting_evidence": [
        {{
          "publisher": "Publisher",
          "explanation": "Why it supports the claim",
          "url": "Source URL"
        }}
      ],
      "contradicting_evidence": [],
      "missing_evidence": "What is still needed",
      "safe_wording": "A safe statement for a video"
    }}
  ],
  "overall_assessment": "Summary",
  "important_warnings": [],
  "recommended_next_steps": []
}}

Return one result for every submitted claim.
"""


def generate_verification_report(topic, claims, evidence_by_claim):
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="GROQ_API_KEY is not configured."
        )

    client = Groq(api_key=api_key)

    prompt = build_verification_prompt(
        topic,
        claims,
        evidence_by_claim
    )

    try:
        completion = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a strict universal fact-and-evidence checker. "
                        "Return valid JSON only. "
                        "Never invent evidence."
                    )
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            temperature=0.1,
            max_tokens=2500
        )

        response_text = (
            completion.choices[0].message.content
        )

        data = json.loads(response_text)

        return data

    except RateLimitError:
        raise HTTPException(
            status_code=429,
            detail="Groq rate limit reached. Retry later."
        )

    except json.JSONDecodeError:
        raise HTTPException(
            status_code=502,
            detail="AI returned invalid JSON. Please retry."
        )

    except HTTPException:
        raise

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Verification failed: {str(error)}"
        )


def enforce_classification_rules(report, evidence_by_claim):
    results = report.get("claim_results", [])

    for index, result in enumerate(results):
        evidence = evidence_by_claim.get(index, [])

        has_primary_evidence = any(
            item["primary_source"]
            for item in evidence
        )

        classification = str(
            result.get("classification", "UNVERIFIED")
        ).upper()

        allowed = {
            "CONFIRMED",
            "REPORTED",
            "RUMOUR",
            "OPINION",
            "UNVERIFIED"
        }

        if classification not in allowed:
            classification = "UNVERIFIED"

        # Do not allow CONFIRMED without primary evidence.
        if (
            classification == "CONFIRMED"
            and not has_primary_evidence
        ):
            classification = "REPORTED"

        # No relevant evidence means the claim cannot
        # be classified as confirmed or reported.
        if not evidence and classification in {
            "CONFIRMED",
            "REPORTED"
        }:
            classification = "UNVERIFIED"

        result["classification"] = classification

        result["relevant_articles_found"] = len(evidence)

        result["distinct_publishers"] = len({
            item["domain"] for item in evidence
        })

    return report


@router.post("/verify-story")
def verify_story(request: VerificationRequest):

    evidence_by_claim, all_evidence = (
        prepare_claim_evidence(
            request.claims,
            request.source_urls
        )
    )

    report = generate_verification_report(
        request.topic,
        request.claims,
        evidence_by_claim
    )

    report = enforce_classification_rules(
        report,
        evidence_by_claim
    )

    publishers = sorted({
        item["domain"] for item in all_evidence
    })

    rejected_urls = [
        url for url in request.source_urls
        if not validate_source_url(url)
    ]

    claim_evidence_summary = []

    for index, claim in enumerate(request.claims):
        evidence = evidence_by_claim.get(index, [])

        claim_evidence_summary.append({
            "claim": claim,
            "articles_found": len(evidence),
            "publishers": sorted({
                item["domain"] for item in evidence
            }),
            "evidence": evidence
        })

    return {
        "brand": "KICKTALE",
        "agent": "Universal Fact and Evidence Verification Agent",
        "version": APP_VERSION,
        "status": "completed",
        "topic": request.topic,
        "claims_submitted": len(request.claims),
        "related_articles_found": len(all_evidence),
        "distinct_publishers": len(publishers),
        "publishers": publishers,
        "articles_extracted": len(all_evidence),
        "supplied_urls_rejected": rejected_urls,
        "verification_report": report,
        "claim_evidence": claim_evidence_summary,
        "evidence_sources": all_evidence
    }
