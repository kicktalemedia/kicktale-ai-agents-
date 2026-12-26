from agents.research_agent import (
    _publisher_urls_from_google_page,
    resolve_article_url,
)


def test_google_wrapper_extracts_publisher_link():
    html = '''
    <html><head><link rel="canonical" href="https://news.google.com/example"></head>
    <body><a href="https://www.nature.com/articles/example">Original report</a></body></html>
    '''
    url, domain = _publisher_urls_from_google_page(
        "https://news.google.com/rss/articles/example", html
    )
    assert url == "https://www.nature.com/articles/example"
    assert domain == "nature.com"


def test_google_wrapper_does_not_return_google_destination():
    html = '<a href="https://news.google.com/articles/example">Google link</a>'
    url, domain = _publisher_urls_from_google_page(
        "https://news.google.com/rss/articles/example", html
    )
    assert url is None
    assert domain == "unknown"


def test_non_google_publisher_url_is_left_unchanged():
    original = "https://www.nasa.gov/news/example/"
    url, domain, resolved = resolve_article_url(original)
    assert url == original
    assert domain == "nasa.gov"
    assert resolved is False


def test_google_cdn_image_is_not_a_publisher_destination():
    html = '''
    <html><head>
      <meta property="og:image" content="https://lh3.googleusercontent.com/image=w16">
      <meta property="og:url" content="https://news.google.com/articles/example">
    </head><body></body></html>
    '''
    url, domain = _publisher_urls_from_google_page(
        "https://news.google.com/rss/articles/example", html
    )
    assert url is None
    assert domain == "unknown"


def test_google_cdn_host_is_not_a_publisher_domain():
    from agents.research_agent import get_domain
    assert get_domain("https://lh3.googleusercontent.com/image=w16") == "unknown"
    assert get_domain("https://fonts.gstatic.com/font.woff2") == "unknown"


def test_google_wrapper_prefers_canonical_publisher_url_over_image_metadata():
    html = '''
    <html><head>
      <meta property="og:image" content="https://lh3.googleusercontent.com/image=w16">
      <link rel="canonical" href="https://www.nature.com/articles/example">
    </head></html>
    '''
    url, domain = _publisher_urls_from_google_page(
        "https://news.google.com/rss/articles/example", html
    )
    assert url == "https://www.nature.com/articles/example"
    assert domain == "nature.com"
