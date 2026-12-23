"""
BRUNO — Gmail Tool
Full Gmail integration: read, send, search, reply, draft, delete.
Uses Google API with OAuth2.
"""

import re
import base64
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional, List, Dict, Any

from config import settings
from tools.base_tool import BaseTool


class GmailTool(BaseTool):
    name = "gmail"
    description = "Read, send, search, reply, draft, and delete emails via Gmail."
    category = "communication"
    requires_auth = True
    requires_internet = True
    actions = {
        "read_emails": "Read recent emails from inbox",
        "read_email_full": "Read a single email with full body content",
        "send_email": "Send a new email",
        "search_emails": "Search emails by keyword",
        "reply_email": "Send a reply to an email",
        "draft_email": "Create an email draft",
        "delete_email": "Delete an email",
        "summarize_emails": "Summarize recent unread emails",
    }

    def __init__(self):
        super().__init__()
        self._service = None
        self._last_emails = []

    async def initialize(self):
        self._initialized = True

    def _get_service(self):
        """Get or create Gmail API service."""
        if self._service:
            return self._service

        try:
            from google.oauth2.credentials import Credentials
            from google_auth_oauthlib.flow import InstalledAppFlow
            from google.auth.transport.requests import Request
            from googleapiclient.discovery import build
            import os

            creds = None
            token_path = settings.google.token_path
            creds_path = settings.google.credentials_path

            if not creds_path or not os.path.exists(creds_path):
                self.logger.error(
                    "Google credentials not found. "
                    "Download credentials.json from Google Cloud Console "
                    f"and place at: {creds_path}"
                )
                return None

            if os.path.exists(token_path):
                creds = Credentials.from_authorized_user_file(
                    token_path, settings.google.scopes
                )

            if not creds or not creds.valid:
                if creds and creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                else:
                    flow = InstalledAppFlow.from_client_secrets_file(
                        creds_path, settings.google.scopes
                    )
                    creds = flow.run_local_server(port=0)

                with open(token_path, "w") as f:
                    f.write(creds.to_json())

            self._service = build("gmail", "v1", credentials=creds)
            return self._service

        except Exception as e:
            self.logger.error(f"Gmail auth error: {e}")
            return None

    def is_available(self) -> bool:
        return self._enabled

    # ════════════════════════════════════════════════════════
    # READ EMAILS (list)
    # ════════════════════════════════════════════════════════

    def read_emails(
        self,
        count: int = 5,
        label: str = "INBOX",
        unread_only: bool = False,
        **kwargs,
    ) -> Dict[str, Any]:
        """Read recent emails."""
        service = self._get_service()
        if not service:
            return {"error": "Gmail not authenticated. Set up Google OAuth first."}

        try:
            query = "is:unread" if unread_only else ""
            results = service.users().messages().list(
                userId="me",
                labelIds=[label],
                q=query,
                maxResults=count,
            ).execute()

            messages = results.get("messages", [])
            emails = []

            for msg in messages:
                msg_data = service.users().messages().get(
                    userId="me", id=msg["id"], format="metadata",
                    metadataHeaders=["From", "Subject", "Date"],
                ).execute()

                headers = {
                    h["name"]: h["value"]
                    for h in msg_data.get("payload", {}).get("headers", [])
                }

                emails.append({
                    "id": msg["id"],
                    "from": headers.get("From", "Unknown"),
                    "subject": headers.get("Subject", "No Subject"),
                    "date": headers.get("Date", ""),
                    "snippet": msg_data.get("snippet", ""),
                    "unread": "UNREAD" in msg_data.get("labelIds", []),
                })

            self._last_emails = emails

            summary_parts = [f"You have {len(emails)} emails:"]
            for i, e in enumerate(emails, 1):
                marker = "📩" if e["unread"] else "📧"
                summary_parts.append(
                    f"  {marker} {i}. From: {e['from']}\n"
                    f"     Subject: {e['subject']}\n"
                    f"     Preview: {e['snippet'][:80]}..."
                )

            return {
                "emails": emails,
                "count": len(emails),
                "formatted": "\n".join(summary_parts),
            }

        except Exception as e:
            self.logger.error(f"Read emails error: {e}")
            return {"error": str(e)}

    # ════════════════════════════════════════════════════════
    # READ SINGLE EMAIL (full body)
    # ════════════════════════════════════════════════════════

    def read_email_full(
        self,
        message_id: str = "",
        from_sender: str = "",
        subject: str = "",
        previous_result: dict = None,
        **kwargs,
    ) -> Dict[str, Any]:
        """Read a single email with full body content."""
        service = self._get_service()
        if not service:
            return {"error": "Gmail not authenticated"}

        # Find message ID if not provided
        if not message_id:
            message_id = self._find_email_id(
                from_sender=from_sender,
                subject=subject,
                previous_result=previous_result,
            )

        if not message_id:
            return {"error": "Could not find the email. Please specify which one."}

        try:
            msg = service.users().messages().get(
                userId="me", id=message_id, format="full",
            ).execute()

            headers = {
                h["name"]: h["value"]
                for h in msg.get("payload", {}).get("headers", [])
            }

            body = self._extract_body(msg.get("payload", {}))

            return {
                "id": message_id,
                "from": headers.get("From", "Unknown"),
                "to": headers.get("To", ""),
                "subject": headers.get("Subject", "No Subject"),
                "date": headers.get("Date", ""),
                "body": body,
                "snippet": msg.get("snippet", ""),
                "thread_id": msg.get("threadId", ""),
                "message_id_header": headers.get("Message-ID", ""),
                "formatted": (
                    f"From: {headers.get('From', 'Unknown')}\n"
                    f"Subject: {headers.get('Subject', 'No Subject')}\n"
                    f"Date: {headers.get('Date', '')}\n\n"
                    f"{body[:500]}{'...' if len(body) > 500 else ''}"
                ),
            }

        except Exception as e:
            self.logger.error(f"Read email full error: {e}")
            return {"error": str(e)}

    def _extract_body(self, payload: dict) -> str:
        """Extract text body from Gmail message payload."""
        # Direct body
        body_data = payload.get("body", {}).get("data", "")
        if body_data:
            try:
                return base64.urlsafe_b64decode(body_data).decode("utf-8", errors="replace")
            except Exception:
                pass

        parts = payload.get("parts", [])

        # Try plain text first
        for part in parts:
            if part.get("mimeType") == "text/plain":
                data = part.get("body", {}).get("data", "")
                if data:
                    try:
                        return base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")
                    except Exception:
                        pass

        # Try HTML (strip tags)
        for part in parts:
            if part.get("mimeType") == "text/html":
                data = part.get("body", {}).get("data", "")
                if data:
                    try:
                        html = base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")
                        text = re.sub(r'<style[^>]*>.*?</style>', '', html, flags=re.DOTALL)
                        text = re.sub(r'<script[^>]*>.*?</script>', '', text, flags=re.DOTALL)
                        text = re.sub(r'<[^>]+>', ' ', text)
                        text = re.sub(r'\s+', ' ', text).strip()
                        return text
                    except Exception:
                        pass

        # Nested parts (multipart messages)
        for part in parts:
            if part.get("parts"):
                result = self._extract_body(part)
                if result:
                    return result

        return payload.get("snippet", "")

    # ════════════════════════════════════════════════════════
    # SEND EMAIL
    # ════════════════════════════════════════════════════════

    def send_email(
        self,
        to: str = "",
        subject: str = "",
        body: str = "",
        **kwargs,
    ) -> Dict[str, Any]:
        """Send an email."""
        service = self._get_service()
        if not service:
            return {"error": "Gmail not authenticated"}

        if not to:
            return {"error": "No recipient specified"}

        try:
            message = MIMEText(body)
            message["to"] = to
            message["subject"] = subject or "(No Subject)"

            raw = base64.urlsafe_b64encode(
                message.as_bytes()
            ).decode("utf-8")

            result = service.users().messages().send(
                userId="me", body={"raw": raw}
            ).execute()

            return {
                "success": True,
                "message_id": result.get("id"),
                "to": to,
                "subject": subject,
                "body": body,
                "formatted": (
                    f"Email sent to {to}.\n"
                    f"Subject: {subject}\n"
                    f"Message: \"{body[:200]}{'...' if len(body) > 200 else ''}\""
                ),
            }

        except Exception as e:
            self.logger.error(f"Send email error: {e}")
            return {"error": str(e)}

    # ════════════════════════════════════════════════════════
    # SEARCH EMAILS
    # ════════════════════════════════════════════════════════

    def search_emails(
        self,
        query: str = "",
        count: int = 5,
        **kwargs,
    ) -> Dict[str, Any]:
        """Search emails by keyword."""
        service = self._get_service()
        if not service:
            return {"error": "Gmail not authenticated"}

        try:
            results = service.users().messages().list(
                userId="me", q=query, maxResults=count
            ).execute()

            messages = results.get("messages", [])
            emails = []

            for msg in messages:
                msg_data = service.users().messages().get(
                    userId="me", id=msg["id"], format="metadata",
                    metadataHeaders=["From", "Subject", "Date"],
                ).execute()

                headers = {
                    h["name"]: h["value"]
                    for h in msg_data.get("payload", {}).get("headers", [])
                }

                emails.append({
                    "id": msg["id"],
                    "from": headers.get("From", "Unknown"),
                    "subject": headers.get("Subject", "No Subject"),
                    "snippet": msg_data.get("snippet", ""),
                })

            self._last_emails = emails

            return {
                "emails": emails,
                "query": query,
                "count": len(emails),
                "formatted": f"Found {len(emails)} emails matching '{query}'.",
            }

        except Exception as e:
            return {"error": str(e)}

    # ════════════════════════════════════════════════════════
    # REPLY EMAIL (just sends — body provided by agent)
    # ════════════════════════════════════════════════════════

    def reply_email(
        self,
        message_id: str = "",
        body: str = "",
        from_sender: str = "",
        subject: str = "",
        previous_result: dict = None,
        **kwargs,
    ) -> Dict[str, Any]:
        """Send a reply to an email. Body must be provided."""
        service = self._get_service()
        if not service:
            return {"error": "Gmail not authenticated"}

        # Find message ID if not provided
        if not message_id:
            message_id = self._find_email_id(
                from_sender=from_sender,
                subject=subject,
                previous_result=previous_result,
            )

        if not message_id:
            return {"error": "Could not find email to reply to."}

        if not body:
            return {"error": "No reply body provided."}

        try:
            original = service.users().messages().get(
                userId="me", id=message_id, format="metadata",
                metadataHeaders=["From", "Subject", "Message-ID"],
            ).execute()

            headers = {
                h["name"]: h["value"]
                for h in original.get("payload", {}).get("headers", [])
            }

            reply = MIMEText(body)
            reply["to"] = headers.get("From", "")
            reply["subject"] = "Re: " + headers.get("Subject", "")
            reply["In-Reply-To"] = headers.get("Message-ID", "")
            reply["References"] = headers.get("Message-ID", "")

            raw = base64.urlsafe_b64encode(reply.as_bytes()).decode("utf-8")

            result = service.users().messages().send(
                userId="me",
                body={"raw": raw, "threadId": original.get("threadId")},
            ).execute()

            return {
                "success": True,
                "message_id": result.get("id"),
                "to": headers.get("From", ""),
                "subject": "Re: " + headers.get("Subject", ""),
                "reply_body": body,
                "formatted": (
                    f"Reply sent to {headers.get('From', 'sender')} "
                    f"regarding '{headers.get('Subject', '')}'.\n"
                    f"Your reply:\n\"{body}\""
                ),
            }

        except Exception as e:
            self.logger.error(f"Reply email error: {e}")
            return {"error": str(e)}

    # ════════════════════════════════════════════════════════
    # DRAFT EMAIL
    # ════════════════════════════════════════════════════════

    def draft_email(
        self, to: str = "", subject: str = "", body: str = "", **kwargs
    ) -> Dict[str, Any]:
        """Create a draft email."""
        service = self._get_service()
        if not service:
            return {"error": "Gmail not authenticated"}

        try:
            message = MIMEText(body)
            message["to"] = to
            message["subject"] = subject or "(Draft)"

            raw = base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8")
            draft = service.users().drafts().create(
                userId="me", body={"message": {"raw": raw}}
            ).execute()

            return {
                "success": True,
                "draft_id": draft.get("id"),
                "to": to,
                "subject": subject,
                "body": body,
                "formatted": (
                    f"Draft created for {to}.\n"
                    f"Subject: {subject}\n"
                    f"Body: \"{body[:200]}{'...' if len(body) > 200 else ''}\""
                ),
            }
        except Exception as e:
            return {"error": str(e)}

    # ════════════════════════════════════════════════════════
    # DELETE EMAIL
    # ════════════════════════════════════════════════════════

    def delete_email(
        self, message_id: str = "", previous_result: dict = None, **kwargs
    ) -> Dict[str, Any]:
        """Move email to trash."""
        service = self._get_service()
        if not service:
            return {"error": "Gmail not authenticated"}

        if not message_id:
            message_id = self._find_email_id(
                previous_result=previous_result,
                from_sender=kwargs.get("from_sender", ""),
                subject=kwargs.get("subject", ""),
            )

        if not message_id:
            return {"error": "No email specified to delete."}

        try:
            service.users().messages().trash(
                userId="me", id=message_id
            ).execute()
            return {"success": True, "formatted": "Email moved to trash."}
        except Exception as e:
            return {"error": str(e)}

    # ════════════════════════════════════════════════════════
    # SUMMARIZE EMAILS
    # ════════════════════════════════════════════════════════

    def summarize_emails(self, count: int = 5, **kwargs) -> Dict[str, Any]:
        """Summarize recent unread emails."""
        result = self.read_emails(count=count, unread_only=True)
        if "error" in result:
            return result

        if not result["emails"]:
            return {"formatted": "No unread emails."}

        summary = f"You have {len(result['emails'])} unread emails:\n"
        for i, e in enumerate(result["emails"], 1):
            summary += f"  {i}. {e['subject']} from {e['from']}\n"

        return {"count": len(result["emails"]), "formatted": summary}

    # ════════════════════════════════════════════════════════
    # HELPERS
    # ════════════════════════════════════════════════════════

    def _find_email_id(
        self,
        from_sender: str = "",
        subject: str = "",
        search_query: str = "",
        previous_result: dict = None,
    ) -> str:
        """Find an email ID from various sources."""
        # Source 1: Previous results
        if previous_result and isinstance(previous_result, dict):
            emails = previous_result.get("emails", [])
            if emails:
                found = self._match_email(emails, from_sender, subject)
                if found:
                    return found

        # Source 2: Stored last emails
        if self._last_emails:
            found = self._match_email(self._last_emails, from_sender, subject)
            if found:
                return found

        # Source 3: Search
        query = search_query or from_sender or subject or ""
        if query:
            search_result = self.search_emails(query=query, count=1)
            if search_result.get("emails"):
                return search_result["emails"][0]["id"]

        # Source 4: Most recent
        recent = self.read_emails(count=1)
        if recent.get("emails"):
            return recent["emails"][0]["id"]

        return ""

    def _match_email(
        self, emails: list, from_sender: str = "", subject: str = ""
    ) -> str:
        """Match an email from a list by sender or subject."""
        if from_sender:
            for email in emails:
                if from_sender.lower() in email.get("from", "").lower():
                    return email.get("id", "")

        if subject:
            for email in emails:
                if subject.lower() in email.get("subject", "").lower():
                    return email.get("id", "")

        if emails:
            return emails[0].get("id", "")

        return ""