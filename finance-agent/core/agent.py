import os

from google import genai


def ask_gemini(text):
    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=text,
    )
    return response.text
