import os
import time
from html import unescape

import psycopg2
import requests
from bs4 import BeautifulSoup


BLOG_URL = os.getenv(
    "BLOG_URL",
    "https://planetpython.org/"
)

DB_HOST = os.getenv("DB_HOST", "db")
DB_NAME = os.getenv("POSTGRES_DB", "blogdb")
DB_USER = os.getenv("POSTGRES_USER", "postgres")
DB_PASSWORD = os.getenv("POSTGRES_PASSWORD", "postgres")
DB_PORT = os.getenv("DB_PORT", "5432")


def get_db_connection():
    """Connect to PostgreSQL."""
    return psycopg2.connect(
        host=DB_HOST,
        database=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
        port=DB_PORT,
    )


def wait_for_database():
    """Wait until PostgreSQL is ready."""
    print("Waiting for PostgreSQL...")

    for attempt in range(10):
        try:
            connection = get_db_connection()
            print("Connected to PostgreSQL.")
            return connection

        except psycopg2.OperationalError:
            print(
                f"PostgreSQL is not ready. "
                f"Retrying ({attempt + 1}/10)..."
            )
            time.sleep(3)

    raise RuntimeError(
        "Could not connect to PostgreSQL."
    )


def create_table(connection):
    """Create blogs table if it does not exist."""
    query = """
        CREATE TABLE IF NOT EXISTS blogs (
            id SERIAL PRIMARY KEY,
            title TEXT NOT NULL,
            url TEXT UNIQUE NOT NULL,
            author TEXT,
            published_date TEXT,
            content TEXT,
            scraped_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """

    with connection.cursor() as cursor:
        cursor.execute(query)

    connection.commit()


def scrape_page(url):
    """Scrape blog posts from Planet Python."""

    headers = {
        "User-Agent": "Mozilla/5.0"
    }

    print(f"Scraping: {url}")

    response = requests.get(
        url,
        headers=headers,
        timeout=20
    )

    response.raise_for_status()

    # Planet Python uses UTF-8.
    response.encoding = "utf-8"

    soup = BeautifulSoup(
        response.text,
        "html.parser"
    )

    blogs = []

    # Each blog post is represented by h3.post.
    for post in soup.select("h3.post"):

        # Get blog/author name.
        author_link = post.find("a")

        if not author_link:
            continue

        author = unescape(
            author_link.get_text(
                " ",
                strip=True
            )
        )

        # The title is inside the following h4.
        title_element = post.find_next_sibling("h4")

        if not title_element:
            continue

        title_link = title_element.find("a")

        if not title_link:
            continue

        title = unescape(
            title_link.get_text(
                " ",
                strip=True
            )
        )

        article_url = title_link.get("href")

        if not title or not article_url:
            continue

        # Find publication date.
        published_date = None

        date_element = title_element.find_next_sibling("p")

        if date_element:
            em = date_element.find("em")

            if em:
                published_date = unescape(
                    em.get_text(
                        " ",
                        strip=True
                    )
                )

        # Collect text from the post.
        content_parts = []

        for element in post.find_all_next():

            # Stop at the next blog post.
            if (
                element.name == "h3"
                and "post" in element.get("class", [])
            ):
                break

            if element.name == "p":
                text = unescape(
                    element.get_text(
                        " ",
                        strip=True
                    )
                )

                if text:
                    content_parts.append(text)

        content = " ".join(content_parts)

        blogs.append(
            {
                "title": title,
                "url": article_url,
                "author": author,
                "published_date": published_date,
                "content": content,
            }
        )

    return blogs


def save_blogs(connection, blogs):
    """Save blog posts into PostgreSQL."""

    query = """
        INSERT INTO blogs (
            title,
            url,
            author,
            published_date,
            content
        )
        VALUES (
            %s,
            %s,
            %s,
            %s,
            %s
        )
        ON CONFLICT (url)
        DO UPDATE SET
            title = EXCLUDED.title,
            author = EXCLUDED.author,
            published_date = EXCLUDED.published_date,
            content = EXCLUDED.content;
    """

    saved_count = 0

    with connection.cursor() as cursor:

        for blog in blogs:

            cursor.execute(
                query,
                (
                    blog["title"],
                    blog["url"],
                    blog["author"],
                    blog["published_date"],
                    blog["content"],
                )
            )

            saved_count += 1

    connection.commit()

    print(
        f"Saved {saved_count} blog posts to PostgreSQL."
    )


def main():
    connection = None

    try:
        # Connect to PostgreSQL.
        connection = wait_for_database()

        # Create table.
        create_table(connection)

        # Scrape website.
        blogs = scrape_page(BLOG_URL)

        print(
            f"Found {len(blogs)} blog posts."
        )

        # Save data.
        if blogs:
            save_blogs(connection, blogs)
        else:
            print("No blog posts found.")

    except Exception as error:
        print(f"ERROR: {error}")
        raise

    finally:
        if connection:
            connection.close()
            print("PostgreSQL connection closed.")


if __name__ == "__main__":
    main()
