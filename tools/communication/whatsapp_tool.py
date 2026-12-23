"""
BRUNO — WhatsApp Tool
WhatsApp messaging via Selenium (WhatsApp Web automation).
NOTE: Requires initial QR code scan. Experimental.
"""

import time
from typing import Optional, Dict, Any

from tools.base_tool import BaseTool


class WhatsAppTool(BaseTool):
    name = "whatsapp"
    description = "Send and read WhatsApp messages via WhatsApp Web."
    category = "communication"
    requires_auth = True
    requires_internet = True
    actions = {
        "send_message": "Send a WhatsApp message",
        "read_messages": "Read recent WhatsApp messages (experimental)",
    }

    def __init__(self):
        super().__init__()
        self._driver = None

    def _get_driver(self):
        """Get or create Selenium WebDriver for WhatsApp Web."""
        if self._driver:
            return self._driver

        try:
            from selenium import webdriver
            from selenium.webdriver.chrome.options import Options
            from selenium.webdriver.chrome.service import Service
            from webdriver_manager.chrome import ChromeDriverManager

            options = Options()
            options.add_argument("--user-data-dir=./data/whatsapp_session")
            options.add_argument("--no-sandbox")

            service = Service(ChromeDriverManager().install())
            self._driver = webdriver.Chrome(service=service, options=options)
            self._driver.get("https://web.whatsapp.com")

            self.logger.info(
                "WhatsApp Web opened. Scan QR code if first time."
            )
            time.sleep(10)  # Wait for QR scan / session load

            return self._driver

        except ImportError:
            self.logger.error("selenium not installed: pip install selenium webdriver-manager")
            return None
        except Exception as e:
            self.logger.error(f"WhatsApp driver error: {e}")
            return None

    def send_message(
        self,
        contact: str = "",
        message: str = "",
        phone: str = "",
        **kwargs,
    ) -> Dict[str, Any]:
        """
        Send a WhatsApp message.
        Can use contact name (searches in WhatsApp) or phone number.
        """
        driver = self._get_driver()
        if not driver:
            return {"error": "WhatsApp Web not available. Install selenium."}

        try:
            from selenium.webdriver.common.by import By
            from selenium.webdriver.common.keys import Keys
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC

            if phone:
                # Direct message via phone number
                url = f"https://web.whatsapp.com/send?phone={phone}&text={message}"
                driver.get(url)
                time.sleep(5)
            else:
                # Search for contact
                search_box = WebDriverWait(driver, 20).until(
                    EC.presence_of_element_located(
                        (By.XPATH, '//div[@contenteditable="true"][@data-tab="3"]')
                    )
                )
                search_box.clear()
                search_box.send_keys(contact)
                time.sleep(2)
                search_box.send_keys(Keys.ENTER)
                time.sleep(2)

            # Type and send message
            msg_box = WebDriverWait(driver, 20).until(
                EC.presence_of_element_located(
                    (By.XPATH, '//div[@contenteditable="true"][@data-tab="10"]')
                )
            )
            msg_box.send_keys(message)
            msg_box.send_keys(Keys.ENTER)

            return {
                "success": True,
                "contact": contact or phone,
                "formatted": f"WhatsApp message sent to {contact or phone}.",
            }

        except Exception as e:
            self.logger.error(f"WhatsApp send error: {e}")
            return {"error": str(e)}

    def read_messages(self, contact: str = "", **kwargs) -> Dict[str, Any]:
        """Read recent messages from a contact (experimental)."""
        return {
            "formatted": "Reading WhatsApp messages is experimental. "
                         "Please check WhatsApp Web directly.",
        }

    async def shutdown(self):
        if self._driver:
            try:
                self._driver.quit()
            except Exception:
                pass