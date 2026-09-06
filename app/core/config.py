import os
from dotenv import load_dotenv

# Load environment variables from the .env file in the root directory
load_dotenv()

class Settings:
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    FMP_API_KEY: str = os.getenv("FMP_API_KEY", "")  # Add this new line
    APP_NAME: str = "Finance AI Intelligence Terminal"
    DEBUG: bool = True

    @classmethod
    def validate(cls):
        """Ensures critical configurations are present before the app starts."""
        if not cls.GEMINI_API_KEY:
            raise ValueError(
                "GEMINI_API_KEY is not set. Please add it to your .env file."
            )

settings = Settings()