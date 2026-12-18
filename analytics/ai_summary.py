import logging

import httpx
from decouple import config
from groq import Groq

logger = logging.getLogger(__name__)

# Default model (env se override kar sakte ho)
GROQ_MODEL = config('GROQ_MODEL', default='openai/gpt-oss-20b')
GROQ_TIMEOUT = config('GROQ_TIMEOUT', default=15.0, cast=float)


def generate_ai_summary(analyzer):
    """Generate a short professional dataset summary using Groq API."""
    api_key = config('GROQ_API_KEY', default='')
    if not api_key:
        return "AI summary unavailable: API Key missing in .env file."

    # SSL verification ON rakho (verify=False MITM risk hai)
    # Local Mac par SSL error aaye to:
    # /Applications/Python 3.x/Install Certificates.command chalao
    http_client = httpx.Client(timeout=GROQ_TIMEOUT, verify=True)

    try:
        client = Groq(api_key=api_key, http_client=http_client)

        num_rows = len(analyzer.df)
        cols = [str(c)[:80] for c in list(analyzer.df.columns)[:10]]
        data_info = (
            f"Dataset has {num_rows} rows and columns: "
            f"{', '.join(cols)}"
        )
        prompt = (
            "Analyze this dataset and give a short professional summary "
            f"in 3-4 lines: {data_info}"
        )

        response = client.chat.completions.create(
            messages=[{"role": "user", "content": prompt}],
            model=GROQ_MODEL,
        )
        content = response.choices[0].message.content
        return content.strip() if content else "AI summary unavailable."

    except Exception:
        logger.exception("Groq AI summary generation failed")
        return "AI summary temporarily unavailable. Please try again later."
    finally:
        http_client.close()