import os
import logging
from twilio.rest import Client
from twilio.twiml.messaging_response import MessagingResponse
from twilio.twiml.voice_response import VoiceResponse

class TwilioService:
    def __init__(self):
        self.account_sid = os.environ.get("TWILIO_ACCOUNT_SID", "default_sid")
        self.auth_token = os.environ.get("TWILIO_AUTH_TOKEN", "default_token")
        self.phone_number = os.environ.get("TWILIO_PHONE_NUMBER", "+1234567890")
        
        try:
            self.client = Client(self.account_sid, self.auth_token)
        except Exception as e:
            logging.error(f"Error initializing Twilio client: {str(e)}")
            self.client = None
    
    def send_sms(self, to_phone, message):
        """Send SMS message"""
        try:
            if not self.client:
                logging.error("Twilio client not initialized")
                return False
                
            message = self.client.messages.create(
                body=message,
                from_=self.phone_number,
                to=to_phone
            )
            
            logging.info(f"SMS sent to {to_phone} with SID: {message.sid}")
            return message.sid
            
        except Exception as e:
            logging.error(f"Error sending SMS to {to_phone}: {str(e)}")
            return False
    
    def create_sms_response(self, message_text):
        """Create TwiML response for SMS"""
        response = MessagingResponse()
        response.message(message_text)
        return str(response)
    
    def create_voice_response(self, firm_name="Professional Accounting Services"):
        """Create TwiML response for voice calls"""
        response = VoiceResponse()
        message = f"Thank you for calling {firm_name}. Please send a text to this number to interact with our AI assistant or book an appointment. Goodbye."
        response.say(message, voice='alice')
        response.hangup()
        return str(response)
    
    def parse_incoming_sms(self, request_form):
        """Parse incoming SMS from Twilio webhook"""
        try:
            return {
                'from': request_form.get('From'),
                'to': request_form.get('To'),
                'body': request_form.get('Body'),
                'message_sid': request_form.get('MessageSid')
            }
        except Exception as e:
            logging.error(f"Error parsing incoming SMS: {str(e)}")
            return None
    
    def parse_incoming_call(self, request_form):
        """Parse incoming call from Twilio webhook"""
        try:
            return {
                'from': request_form.get('From'),
                'to': request_form.get('To'),
                'call_sid': request_form.get('CallSid')
            }
        except Exception as e:
            logging.error(f"Error parsing incoming call: {str(e)}")
            return None
