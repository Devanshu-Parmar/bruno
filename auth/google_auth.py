"""
BRUNO — Google OAuth2 Authentication
Handles authentication for Gmail + Google Calendar.
"""

import os
from pathlib import Path
from typing import Optional, Any

from config import settings
from config.logging_config import get_logger

logger = get_logger("auth.google")


def get_google_credentials():
    """
    Get Google OAuth2 credentials.
    Will prompt for browser login if no token exists.
    
    Returns:
        google.oauth2.credentials.Credentials or None
    """
    try:
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from google.auth.transport.requests import Request

        creds = None
        token_path = settings.google.token_path
        creds_path = settings.google.credentials_path
        scopes = settings.google.scopes

        if not creds_path or not os.path.exists(creds_path):
            logger.error(
                "Google credentials file not found!\n"
                "Steps to set up:\n"
                "1. Go to https://console.cloud.google.com\n"
                "2. Create a project\n"
                "3. Enable Gmail API and Calendar API\n"
                "4. Create OAuth 2.0 credentials (Desktop app)\n"
                "5. Download the JSON and save as:\n"
                f"   {creds_path}"
            )
            return None

        # Check for existing token
        if os.path.exists(token_path):
            creds = Credentials.from_authorized_user_file(token_path, scopes)

        # Refresh or get new credentials
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                logger.info("Refreshing Google token...")
                creds.refresh(Request())
            else:
                logger.info("Starting Google OAuth flow...")
                flow = InstalledAppFlow.from_client_secrets_file(
                    creds_path, scopes
                )
                creds = flow.run_local_server(port=0)

            # Save token
            Path(token_path).parent.mkdir(parents=True, exist_ok=True)
            with open(token_path, "w") as f:
                f.write(creds.to_json())
            logger.info(f"Google token saved to {token_path}")

        logger.info("Google authentication successful")
        return creds

    except ImportError:
        logger.error(
            "Google API packages not installed. Run:\n"
            "pip install google-auth google-auth-oauthlib google-api-python-client"
        )
        return None
    except Exception as e:
        logger.error(f"Google auth error: {e}")
        return None


def get_gmail_service():
    """Get Gmail API service."""
    creds = get_google_credentials()
    if not creds:
        return None
    try:
        from googleapiclient.discovery import build
        return build("gmail", "v1", credentials=creds)
    except Exception as e:
        logger.error(f"Gmail service error: {e}")
        return None


def get_calendar_service():
    """Get Google Calendar API service."""
    creds = get_google_credentials()
    if not creds:
        return None
    try:
        from googleapiclient.discovery import build
        return build("calendar", "v3", credentials=creds)
    except Exception as e:
        logger.error(f"Calendar service error: {e}")
        return None