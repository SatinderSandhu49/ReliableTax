import json
import logging
from datetime import datetime, date, timedelta
from flask import render_template, request, jsonify, make_response, session
from app import app, db
from models import Accountant, Appointment, Conversation, ClientSession, AdminUser, ChatbotConfig
from claude_service import ClaudeService
from twilio_service import TwilioService
from scheduling_service import SchedulingService
from improved_message_handlers import MessageRouter
from sqlalchemy import func, and_

# Initialize services
claude_service = ClaudeService()
twilio_service = TwilioService()
scheduling_service = SchedulingService()
message_router = MessageRouter()

@app.route('/')
def index():
    """Main landing page - Professional dashboard"""
    return render_template('index.html')

@app.route('/test')
def test_api():
    """API testing page"""
    return render_template('test_api.html')

@app.route('/book-appointment')
def book_appointment_page():
    """Book appointment page"""
    return render_template('book_appointment.html')

@app.route('/api/accountants')
def get_accountants_api():
    """Get list of accountants for booking form"""
    try:
        accountants = Accountant.query.all()
        result = []
        for accountant in accountants:
            result.append({
                'id': accountant.id,
                'name': accountant.name
            })
        return jsonify(result)
    except Exception as e:
        logging.error(f"Error getting accountants: {str(e)}")
        return jsonify({'error': 'Failed to get accountants'}), 500

@app.route('/api/available-slots')
def get_available_slots_api():
    """Get available time slots for booking"""
    try:
        accountant_id = request.args.get('accountant_id')
        date_str = request.args.get('date')
        
        if not accountant_id or not date_str:
            return jsonify({'error': 'Missing required parameters'}), 400
        
        # Parse date with better validation
        try:
            target_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError as date_error:
            app.logger.error(f"Invalid date format: {date_str}, error: {date_error}")
            return jsonify({'error': 'Invalid date format. Use YYYY-MM-DD'}), 400
        
        # Get available slots
        scheduling_service = SchedulingService()
        slots = scheduling_service.get_available_slots(int(accountant_id), target_date)
        
        return jsonify({'slots': slots})
    
    except Exception as e:
        app.logger.error(f"Error getting available slots: {e}")
        return jsonify({'error': 'Failed to get available slots'}), 500



@app.route('/api/book-appointment', methods=['POST'])
def book_appointment_api():
    """Book appointment via web form"""
    try:
        data = request.get_json()
        
        client_name = data.get('client_name')
        client_phone = data.get('client_phone')
        accountant_id = data.get('accountant_id')
        appointment_date = data.get('appointment_date')
        selected_time = data.get('selected_time')
        
        if not all([client_name, client_phone, accountant_id, appointment_date, selected_time]):
            return jsonify({'error': 'All fields are required'}), 400
        
        # Format phone number
        if not client_phone.startswith('+'):
            client_phone = '+1' + client_phone.replace('-', '').replace('(', '').replace(')', '').replace(' ', '')
        
        # Parse date and time
        appointment_date_obj = datetime.strptime(appointment_date, '%Y-%m-%d').date()
        appointment_time_obj = datetime.strptime(selected_time, '%H:%M').time()
        
        # Use scheduling service to create appointment
        from scheduling_service import SchedulingService
        scheduling_service = SchedulingService()
        
        result = scheduling_service.create_appointment(
            client_name, client_phone, accountant_id, 
            appointment_date_obj, appointment_time_obj
        )
        
        # Handle tuple return (appointment, error_message)
        if isinstance(result, tuple):
            appointment, error_message = result
            if appointment is None:
                return jsonify({'error': error_message or 'Failed to create appointment'}), 400
        else:
            appointment = result
        
        if appointment:
            # Get accountant info
            accountant = Accountant.query.get(accountant_id)
            
            # Send notification to accountant
            from twilio_service import TwilioService
            twilio_service = TwilioService()
            
            notification_message = f"New appointment request:\nClient: {client_name}\nPhone: {client_phone}\nDate: {appointment_date_obj.strftime('%B %d, %Y')}\nTime: {appointment_time_obj.strftime('%I:%M %p')}\n\nReply 'YES' to confirm or 'NO' to decline."
            
            try:
                twilio_service.send_sms(accountant.phone_number, notification_message)
            except Exception as e:
                logging.error(f"Error sending SMS to accountant: {str(e)}")
            
            return jsonify({
                'message': f'Appointment request sent to {accountant.name}. You will receive confirmation via SMS.',
                'appointment_id': appointment.id
            })
        else:
            return jsonify({'error': 'Failed to create appointment'}), 500
            
    except Exception as e:
        logging.error(f"Error booking appointment: {str(e)}")
        return jsonify({'error': 'Failed to book appointment'}), 500

@app.route('/sms_webhook', methods=['POST'])
def handle_sms():
    """Handle incoming SMS from Twilio with improved architecture"""
    try:
        # Parse incoming SMS
        sms_data = twilio_service.parse_incoming_sms(request.form)
        if not sms_data:
            return make_response("Invalid SMS data", 400)
        
        client_phone = sms_data['from']
        message_body = sms_data['body'].strip()
        message_sid = sms_data['message_sid']
        
        # Log incoming message
        conversation = Conversation(
            client_phone=client_phone,
            message_text=message_body,
            direction='inbound',
            message_sid=message_sid
        )
        db.session.add(conversation)
        db.session.commit()
        
        # Route message through improved handler
        response_text = message_router.route_message(client_phone, message_body)
        
        # Log outgoing response
        outbound_conversation = Conversation(
            client_phone=client_phone,
            message_text=response_text,
            direction='outbound'
        )
        db.session.add(outbound_conversation)
        db.session.commit()
        
        # Periodic cleanup of expired sessions
        try:
            message_router.cleanup_expired_sessions()
        except Exception as cleanup_error:
            logging.warning(f"Error during session cleanup: {str(cleanup_error)}")
        
        # Return TwiML response
        return make_response(twilio_service.create_sms_response(response_text), 200, {'Content-Type': 'text/xml'})
        
    except Exception as e:
        logging.error(f"Error handling SMS: {str(e)}")
        error_response = "I'm sorry, there was an error processing your message. Please try again."
        return make_response(twilio_service.create_sms_response(error_response), 200, {'Content-Type': 'text/xml'})

@app.route('/voice_webhook', methods=['POST'])
def handle_voice():
    """Handle incoming voice calls from Twilio"""
    try:
        # Parse incoming call
        call_data = twilio_service.parse_incoming_call(request.form)
        if not call_data:
            return make_response("Invalid call data", 400)
        
        # Create voice response
        response_xml = twilio_service.create_voice_response(claude_service.knowledge_base['firm_name'])
        
        logging.info(f"Voice call from {call_data['from']} handled")
        
        return make_response(response_xml, 200, {'Content-Type': 'text/xml'})
        
    except Exception as e:
        logging.error(f"Error handling voice call: {str(e)}")
        # Return basic response even on error
        response_xml = twilio_service.create_voice_response()
        return make_response(response_xml, 200, {'Content-Type': 'text/xml'})

@app.route('/accountant_response', methods=['POST'])
def handle_accountant_response():
    """Handle SMS responses from accountants for appointment confirmation"""
    try:
        sms_data = twilio_service.parse_incoming_sms(request.form)
        if not sms_data:
            return make_response("Invalid SMS data", 400)
        
        accountant_phone = sms_data['from']
        response_body = sms_data['body'].strip().lower()
        
        # Find accountant
        accountant = Accountant.query.filter_by(phone_number=accountant_phone).first()
        if not accountant:
            return make_response("Accountant not found", 400)
        
        # Find pending appointment for this accountant
        pending_appointment = Appointment.query.filter_by(
            accountant_id=accountant.id,
            status='Pending'
        ).order_by(Appointment.created_at.desc()).first()
        
        if not pending_appointment:
            response_text = "No pending appointments found."
            return make_response(twilio_service.create_sms_response(response_text), 200, {'Content-Type': 'text/xml'})
        
        # Process response
        if 'confirm' in response_body:
            success, message = scheduling_service.confirm_appointment(pending_appointment.id)
            if success:
                # Notify client
                client_message = f"Your appointment with {accountant.name} on {pending_appointment.appointment_date} at {pending_appointment.appointment_time.strftime('%I:%M %p')} is confirmed."
                twilio_service.send_sms(pending_appointment.client_phone, client_message)
                
                # Clear client session
                scheduling_service.clear_client_session(pending_appointment.client_phone)
                
                response_text = "Appointment confirmed. Client has been notified."
            else:
                response_text = f"Error confirming appointment: {message}"
                
        elif 'decline' in response_body:
            success, message = scheduling_service.decline_appointment(pending_appointment.id)
            if success:
                # Notify client
                client_message = f"Sorry, your requested appointment time with {accountant.name} is no longer available. Please select another time or accountant."
                twilio_service.send_sms(pending_appointment.client_phone, client_message)
                
                # Reset client session to allow new booking
                scheduling_service.update_client_session(
                    pending_appointment.client_phone,
                    state='awaiting_accountant',
                    selected_accountant_id=None,
                    available_slots=None,
                    pending_appointment_id=None
                )
                
                response_text = "Appointment declined. Client has been notified."
            else:
                response_text = f"Error declining appointment: {message}"
        else:
            response_text = "Please reply with 'Confirm' to confirm the appointment or 'Decline' to decline it."
        
        return make_response(twilio_service.create_sms_response(response_text), 200, {'Content-Type': 'text/xml'})
        
    except Exception as e:
        logging.error(f"Error handling accountant response: {str(e)}")
        error_response = "Error processing your response. Please try again."
        return make_response(twilio_service.create_sms_response(error_response), 200, {'Content-Type': 'text/xml'})

def process_enhanced_message_legacy(client_phone, message_body):
    """Enhanced message processing with privacy protection - accountant vs client context"""
    try:
        # SECURITY: Verify phone number belongs to registered accountant
        # This prevents unauthorized access to appointment data
        accountant = Accountant.query.filter_by(phone_number=client_phone).first()
        
        # If sender is an accountant, check for appointment confirmations first
        if accountant:
            message_lower = message_body.strip().lower()
            
            # Handle appointment confirmations from accountants
            if any(keyword in message_lower for keyword in ['yes', 'confirm', 'approve', 'accept']):
                return handle_accountant_confirmation(accountant, message_body, True)
            elif any(keyword in message_lower for keyword in ['no', 'decline', 'reject', 'deny']):
                return handle_accountant_confirmation(accountant, message_body, False)
            
            # Handle appointment queries from accountants
            if any(keyword in message_lower for keyword in ['my appointments', 'my schedule', 'what appointments', 'appointments today', 'schedule today']):
                return handle_accountant_schedule_query(accountant)
            
            # For accountants, clear any stuck client sessions that might interfere
            session = scheduling_service.get_client_session(client_phone)
            if session and session.state != 'idle':
                # If accountant has a stuck booking session, clear it
                scheduling_service.clear_client_session(client_phone)
                logging.info(f"Cleared stuck session for accountant {accountant.name}")
        
        # Now process as normal client message or accountant conversation
        return process_client_message(client_phone, message_body)
        
    except Exception as e:
        logging.error(f"Error in enhanced message processing: {str(e)}")
        return "I'm sorry, there was an error processing your message. Please try again."

def handle_accountant_schedule_query(accountant):
    """Handle accountant queries about their appointments - SECURE: Only shows OWN appointments"""
    try:
        from datetime import date, datetime
        
        # SECURITY: Only return appointments for THIS specific accountant
        # Verified by phone number authentication in process_enhanced_message
        today = date.today()
        today_appointments = Appointment.query.filter_by(
            accountant_id=accountant.id,
            appointment_date=today
        ).order_by(Appointment.appointment_time).all()
        
        # Get upcoming appointments (next 7 days)
        from datetime import timedelta
        next_week = today + timedelta(days=7)
        upcoming_appointments = Appointment.query.filter(
            Appointment.accountant_id == accountant.id,
            Appointment.appointment_date > today,
            Appointment.appointment_date <= next_week
        ).order_by(Appointment.appointment_date, Appointment.appointment_time).all()
        
        # Format response
        response = f"Hi {accountant.name}! Here's your schedule:\n\n"
        
        # Today's appointments
        if today_appointments:
            response += f"📅 TODAY ({today.strftime('%B %d, %Y')}):\n"
            for apt in today_appointments:
                status_emoji = "✅" if apt.status == "Confirmed" else "⏳" if apt.status == "Pending" else "❌"
                response += f"{status_emoji} {apt.appointment_time.strftime('%I:%M %p')} - {apt.client_name} ({apt.status})\n"
        else:
            response += f"📅 TODAY: No appointments scheduled\n"
        
        # Upcoming appointments
        if upcoming_appointments:
            response += f"\n📆 UPCOMING:\n"
            for apt in upcoming_appointments:
                status_emoji = "✅" if apt.status == "Confirmed" else "⏳" if apt.status == "Pending" else "❌"
                response += f"{status_emoji} {apt.appointment_date.strftime('%m/%d')} at {apt.appointment_time.strftime('%I:%M %p')} - {apt.client_name} ({apt.status})\n"
        else:
            response += f"\n📆 UPCOMING: No appointments in the next 7 days\n"
        
        return response.strip()
        
    except Exception as e:
        logging.error(f"Error handling accountant schedule query: {str(e)}")
        return f"Hi {accountant.name}! Sorry, I had trouble retrieving your schedule. Please try again or check your team dashboard."

def handle_accountant_confirmation(accountant, message_body, is_confirmation):
    """Handle appointment confirmations from accountants"""
    try:
        # Find the most recent pending appointment for this accountant
        pending_appointment = Appointment.query.filter_by(
            accountant_id=accountant.id,
            status='Pending'
        ).order_by(Appointment.created_at.desc()).first()
        
        if not pending_appointment:
            # No pending appointments, treat as normal conversation
            return f"Hi {accountant.name}! You don't have any pending appointments to confirm. How can I help you today?"
        
        # Process the confirmation
        if is_confirmation:
            # Confirm the appointment
            pending_appointment.status = 'Confirmed'
            db.session.commit()
            
            # Notify the client
            client_message = f"Great news! Your appointment with {accountant.name} on {pending_appointment.appointment_date.strftime('%B %d, %Y')} at {pending_appointment.appointment_time.strftime('%I:%M %p')} has been confirmed. See you then!"
            twilio_service.send_sms(pending_appointment.client_phone, client_message)
            
            # Clear the client's session
            scheduling_service.clear_client_session(pending_appointment.client_phone)
            
            return f"Perfect! I've confirmed the appointment with {pending_appointment.client_name} and notified them. The appointment is scheduled for {pending_appointment.appointment_date.strftime('%B %d, %Y')} at {pending_appointment.appointment_time.strftime('%I:%M %p')}."
        
        else:
            # Decline the appointment
            pending_appointment.status = 'Declined'
            db.session.commit()
            
            # Notify the client
            client_message = f"Unfortunately, {accountant.name} is not available for your requested appointment time on {pending_appointment.appointment_date.strftime('%B %d, %Y')} at {pending_appointment.appointment_time.strftime('%I:%M %p')}. Please feel free to request a different time or accountant."
            twilio_service.send_sms(pending_appointment.client_phone, client_message)
            
            # Reset client session to allow new booking
            scheduling_service.clear_client_session(pending_appointment.client_phone)
            
            return f"I've declined the appointment with {pending_appointment.client_name} and notified them that you're not available for that time slot."
            
    except Exception as e:
        logging.error(f"Error handling accountant confirmation: {str(e)}")
        return "There was an error processing your confirmation. Please try again."

def process_client_message_legacy(client_phone, message_body):
    """Process client message based on current session state"""
    try:
        # Get client session
        session = scheduling_service.get_client_session(client_phone)
        if not session:
            return "Sorry, there was an error processing your request. Please try again."
        
        current_state = session.state
        
        if current_state == 'idle':
            # Always process with Claude first for natural conversation
            claude_response = claude_service.process_message(message_body, client_phone, 'idle')
            
            # Only check for booking intent if Claude indicates it OR if very explicit booking language
            if (claude_response.get('intent') == 'booking' or 
                scheduling_service.detect_booking_intent(message_body)):
                # Start booking flow
                scheduling_service.update_client_session(client_phone, state='awaiting_name_and_accountant')
                accountants = scheduling_service.get_available_accountants()
                accountant_list = ', '.join([acc['name'] for acc in accountants])
                return f"I'd be happy to help you schedule an appointment! Please provide your full name and let me know which accountant you'd like to book with. Available accountants: {accountant_list}"
            else:
                # Return Claude's natural response
                return claude_response['response']
        
        elif current_state == 'awaiting_name_and_accountant':
            # IMPORTANT: We're already in booking mode - don't send fragmentary responses to Claude
            # Enhanced parsing with better error handling and robustness
            try:
                # Get current session to check what info we already have
                current_session = scheduling_service.get_client_session(client_phone)
                existing_name = current_session.client_name if current_session else None
                existing_accountant_id = current_session.selected_accountant_id if current_session else None
                
                # If we already have an accountant ID, get that accountant
                existing_accountant = None
                if existing_accountant_id:
                    existing_accountant = Accountant.query.get(existing_accountant_id)
                
                # Parse the message more intelligently
                message_lower = message_body.lower()
                potential_name = existing_name  # Keep existing name if we have it
                selected_accountant = existing_accountant.name if existing_accountant else None
                
                # Get all available accountants dynamically
                all_accountants = scheduling_service.get_available_accountants()
                
                # Look for accountant mentions - but only if we don't already have one
                if not selected_accountant:
                    for accountant_info in all_accountants:
                        accountant_name = accountant_info['name'].lower()
                        # Check for full name match
                        if accountant_name in message_lower:
                            selected_accountant = accountant_info['name']
                            break
                        # Check for partial matches (first name only)
                        first_name = accountant_name.split()[0]
                        if first_name in message_lower and len(first_name) > 2:  # Avoid matching single letters
                            selected_accountant = accountant_info['name']
                            break
                
                # Extract name - look for patterns like "my name is X" or "I'm X"
                # Only try to extract name if we don't already have one
                import re
                
                if not potential_name:
                    # Pattern 1: "my name is X"
                    name_match = re.search(r'my name is ([a-zA-Z\s]+)', message_lower)
                    if name_match:
                        potential_name = name_match.group(1).strip().title()
                    
                    # Pattern 2: "I'm X" or "I am X"  
                    if not potential_name:
                        name_match = re.search(r"i'?m ([a-zA-Z\s]+)", message_lower)
                        if name_match:
                            potential_name = name_match.group(1).strip().title()
                    
                    # Pattern 3: Look for capitalized words that aren't accountant names
                    if not potential_name:
                        words = message_body.split()
                        name_words = []
                        accountant_words = set()
                        for acc in all_accountants:
                            accountant_words.update(acc['name'].lower().split())
                        
                        for word in words:
                            # Skip common words and accountant names
                            if (word.isalpha() and word.istitle() and 
                                word.lower() not in accountant_words and
                                word.lower() not in ['i', 'want', 'to', 'book', 'with', 'my', 'name', 'is', 'too', 'appointment', 'schedule']):
                                name_words.append(word)
                        
                        if name_words:
                            potential_name = ' '.join(name_words[:2])  # Take first 2 potential name words
                
                # Check if user is trying to book with themselves (accountant phone number)
                sender_accountant = Accountant.query.filter_by(phone_number=client_phone).first()
                if sender_accountant and selected_accountant and sender_accountant.name == selected_accountant:
                    return f"I notice you're trying to book an appointment with yourself ({sender_accountant.name}). You can't book appointments with yourself. Please choose a different accountant: {', '.join([acc['name'] for acc in all_accountants if acc['name'] != sender_accountant.name])}"
                
                # Find the accountant
                if selected_accountant:
                    accountant = scheduling_service.find_accountant_by_name(selected_accountant)
                    if accountant and potential_name:
                        # Both name and accountant found - proceed with booking
                        today = date.today()
                        available_slots = scheduling_service.get_available_slots(accountant.id, today)
                        
                        if available_slots:
                            # Handle both dict and time object formats
                            if available_slots and isinstance(available_slots[0], dict):
                                slots_json = json.dumps([slot['time'] for slot in available_slots])
                            else:
                                slots_json = json.dumps([slot.strftime('%H:%M') for slot in available_slots])
                            
                            scheduling_service.update_client_session(
                                client_phone,
                                state='awaiting_time_selection',
                                client_name=potential_name,
                                selected_accountant_id=accountant.id,
                                available_slots=slots_json
                            )
                            
                            return scheduling_service.format_available_slots(available_slots, accountant.name, today)
                        else:
                            return f"No available slots for {accountant.name} today. Please try another accountant or date."
                    elif accountant and not potential_name:
                        # Accountant found but no name - save accountant info and ask for name
                        scheduling_service.update_client_session(
                            client_phone,
                            selected_accountant_id=accountant.id
                        )
                        return f"Great! I found {accountant.name}. Please provide your full name to continue with the booking."
                    elif not accountant:
                        # Invalid accountant
                        accountant_list = ', '.join([acc['name'] for acc in all_accountants])
                        return f"Sorry, I couldn't find that accountant. Available accountants: {accountant_list}. Please provide your name and preferred accountant."
                
                # If we get here, we need more information
                if potential_name and not selected_accountant:
                    # We have name but no accountant - save name and ask for accountant
                    scheduling_service.update_client_session(
                        client_phone,
                        client_name=potential_name
                    )
                    accountant_list = ', '.join([acc['name'] for acc in all_accountants])
                    return f"Thank you {potential_name}! Which accountant would you like to book with? Available: {accountant_list}"
                
                # Need both name and accountant
                accountant_list = ', '.join([acc['name'] for acc in all_accountants])
                return f"Please provide your full name and which accountant you'd like to book with. Available accountants: {accountant_list}"
                
            except Exception as e:
                logging.error(f"Error parsing name and accountant: {str(e)}")
                accountants = scheduling_service.get_available_accountants()
                accountant_list = ', '.join([acc['name'] for acc in accountants])
                return f"Please provide your full name and preferred accountant. Available accountants: {accountant_list}"
        
        elif current_state == 'awaiting_time_selection':
            # Parse time selection
            if session.available_slots:
                available_slots_list = [datetime.strptime(slot, '%H:%M').time() for slot in json.loads(session.available_slots)]
                selected_time = scheduling_service.parse_time_selection(message_body, available_slots_list)
                
                if selected_time:
                    # Create appointment
                    appointment, error = scheduling_service.create_appointment(
                        client_name=session.client_name,
                        client_phone=client_phone,
                        accountant_id=session.selected_accountant_id,
                        appointment_date=date.today(),
                        appointment_time=selected_time
                    )
                    
                    if appointment:
                        # Update session
                        scheduling_service.update_client_session(
                            client_phone,
                            state='awaiting_confirmation',
                            pending_appointment_id=appointment.id
                        )
                        
                        # Send confirmation request to accountant
                        accountant = Accountant.query.get(session.selected_accountant_id)
                        confirmation_message = f"{session.client_name} requested an appointment on {appointment.appointment_date} at {selected_time.strftime('%I:%M %p')}. Reply 'Confirm' or 'Decline'."
                        
                        twilio_service.send_sms(accountant.phone_number, confirmation_message)
                        
                        return f"Thank you! I've sent your appointment request to {accountant.name}. You'll receive a confirmation shortly."
                    else:
                        return f"Sorry, there was an error booking your appointment: {error}. Please try again."
                else:
                    return "Please select a valid time by replying with the number (1, 2, 3, etc.) or the time format (e.g., '2:00 PM')."
            else:
                return "Sorry, there was an error with your booking. Please start over by telling me you'd like to schedule an appointment."
        
        elif current_state == 'awaiting_confirmation':
            return "Your appointment request is pending confirmation. Please wait for the accountant's response."
        
        else:
            # Unknown state, reset to idle
            scheduling_service.clear_client_session(client_phone)
            return "Let's start over. How can I help you today?"
            
    except Exception as e:
        logging.error(f"Error processing client message: {str(e)}")
        # Reset session on error
        scheduling_service.clear_client_session(client_phone)
        return "Sorry, there was an error processing your request. Please try again."

# API Endpoints for testing
@app.route('/api/sms', methods=['POST'])
def test_sms():
    """Test SMS endpoint - ADMIN ACCESS ONLY"""
    try:
        # Check if user is authenticated as admin
        if 'admin_id' not in session:
            return jsonify({'error': 'Unauthorized access'}), 401
            
        data = request.get_json()
        phone_number = data.get('phone_number')
        message = data.get('message')
        
        if not phone_number or not message:
            return jsonify({'error': 'phone_number and message are required'}), 400
        
        # Process message through improved router
        response_text = message_router.route_message(phone_number, message)
        
        # Log conversation
        inbound_conv = Conversation(
            client_phone=phone_number,
            message_text=message,
            direction='inbound'
        )
        outbound_conv = Conversation(
            client_phone=phone_number,
            message_text=response_text,
            direction='outbound'
        )
        
        db.session.add(inbound_conv)
        db.session.add(outbound_conv)
        db.session.commit()
        
        return jsonify({
            'response': response_text,
            'phone_number': phone_number
        })
        
    except Exception as e:
        logging.error(f"Error in test SMS endpoint: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/call', methods=['POST'])
def test_call():
    """Test call endpoint"""
    try:
        data = request.get_json()
        phone_number = data.get('phone_number')
        
        if not phone_number:
            return jsonify({'error': 'phone_number is required'}), 400
        
        firm_name = claude_service.knowledge_base.get('firm_name', 'Professional Accounting Services')
        message = f"Thank you for calling {firm_name}. Please send a text to this number to interact with our AI assistant or book an appointment."
        
        return jsonify({
            'message': message,
            'phone_number': phone_number,
            'action': 'voice_message_played'
        })
        
    except Exception as e:
        logging.error(f"Error in test call endpoint: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/appointments', methods=['GET'])
def get_appointments():
    """Get all appointments - ADMIN ACCESS ONLY"""
    try:
        # Check if user is authenticated as admin
        if 'admin_id' not in session:
            return jsonify({'error': 'Unauthorized access'}), 401
            
        appointments = Appointment.query.all()
        appointments_data = []
        
        for appointment in appointments:
            appointments_data.append({
                'id': appointment.id,
                'client_name': appointment.client_name,
                'client_phone': appointment.client_phone,
                'accountant_name': appointment.accountant_ref.name,
                'appointment_date': appointment.appointment_date.isoformat(),
                'appointment_time': appointment.appointment_time.strftime('%H:%M'),
                'status': appointment.status,
                'created_at': appointment.created_at.isoformat()
            })
        
        return jsonify({'appointments': appointments_data})
        
    except Exception as e:
        logging.error(f"Error getting appointments: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/accountants', methods=['GET'])
def get_accountants():
    """Get all accountants - ADMIN ACCESS ONLY"""
    try:
        # Check if user is authenticated as admin
        if 'admin_id' not in session:
            return jsonify({'error': 'Unauthorized access'}), 401
            
        accountants = Accountant.query.all()
        accountants_data = []
        
        for accountant in accountants:
            accountants_data.append({
                'id': accountant.id,
                'name': accountant.name,
                'phone_number': accountant.phone_number,
                'start_time': accountant.start_time.strftime('%H:%M'),
                'end_time': accountant.end_time.strftime('%H:%M')
            })
        
        return jsonify({'accountants': accountants_data})
        
    except Exception as e:
        logging.error(f"Error getting accountants: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/conversations', methods=['GET'])
def get_conversations():
    """Get conversation history grouped by phone number - ADMIN ACCESS ONLY"""
    try:
        # Check if user is authenticated as admin
        if 'admin_id' not in session:
            return jsonify({'error': 'Unauthorized access'}), 401
            
        # Get all conversations ordered by timestamp
        conversations = Conversation.query.order_by(Conversation.timestamp.desc()).all()
        
        # Group conversations by phone number
        grouped_conversations = {}
        for conv in conversations:
            phone = conv.client_phone
            if phone not in grouped_conversations:
                grouped_conversations[phone] = {
                    'client_phone': phone,
                    'message_count': 0,
                    'last_message': None,
                    'last_timestamp': None,
                    'messages': []
                }
            
            message_data = {
                'id': conv.id,
                'message_text': conv.message_text,
                'direction': conv.direction,
                'timestamp': conv.timestamp.isoformat(),
                'message_sid': conv.message_sid
            }
            
            grouped_conversations[phone]['messages'].append(message_data)
            grouped_conversations[phone]['message_count'] += 1
            
            # Update last message info
            if (not grouped_conversations[phone]['last_timestamp'] or 
                conv.timestamp > grouped_conversations[phone]['last_timestamp']):
                grouped_conversations[phone]['last_message'] = conv.message_text
                grouped_conversations[phone]['last_timestamp'] = conv.timestamp
        
        # Sort messages within each conversation by timestamp
        for phone in grouped_conversations:
            grouped_conversations[phone]['messages'].sort(
                key=lambda x: x['timestamp'], reverse=False
            )
            grouped_conversations[phone]['last_timestamp'] = grouped_conversations[phone]['last_timestamp'].isoformat()
        
        # Convert to list and sort by last message timestamp
        conversations_list = list(grouped_conversations.values())
        conversations_list.sort(key=lambda x: x['last_timestamp'], reverse=True)
        
        return jsonify(conversations_list)
    except Exception as e:
        logging.error(f"Error getting conversations: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/conversations/<phone_number>')
def get_conversation_by_phone(phone_number):
    """Get conversation history for a specific phone number - ADMIN ACCESS ONLY"""
    try:
        # Check if user is authenticated as admin
        if 'admin_id' not in session:
            return jsonify({'error': 'Unauthorized access'}), 401
            
        conversations = Conversation.query.filter_by(
            client_phone=phone_number
        ).order_by(Conversation.timestamp.asc()).all()
        
        conversations_data = []
        for conv in conversations:
            conversations_data.append({
                'id': conv.id,
                'client_phone': conv.client_phone,
                'message_text': conv.message_text,
                'direction': conv.direction,
                'timestamp': conv.timestamp.isoformat(),
                'message_sid': conv.message_sid
            })
        return jsonify(conversations_data)
    except Exception as e:
        logging.error(f"Error getting conversation: {str(e)}")
        return jsonify({'error': str(e)}), 500

# Admin Dashboard Routes
@app.route('/admin')
def admin_dashboard():
    """Admin dashboard page"""
    return render_template('admin_dashboard.html')

@app.route('/api/admin/login', methods=['POST'])
def admin_login():
    """Admin login endpoint"""
    try:
        data = request.get_json()
        username = data.get('username')
        password = data.get('password')
        
        if not username or not password:
            return jsonify({'error': 'Username and password required'}), 400
        
        admin = AdminUser.query.filter_by(username=username).first()
        if admin and admin.check_password(password):
            # Update last login
            admin.last_login = datetime.utcnow()
            db.session.commit()
            
            # Store in session
            session['admin_id'] = admin.id
            session['admin_username'] = admin.username
            
            return jsonify({
                'success': True,
                'message': 'Login successful',
                'username': admin.username
            })
        else:
            return jsonify({'error': 'Invalid credentials'}), 401
            
    except Exception as e:
        logging.error(f"Error in admin login: {str(e)}")
        return jsonify({'error': 'Login failed'}), 500

@app.route('/api/admin/logout', methods=['POST'])
def admin_logout():
    """Admin logout endpoint"""
    session.clear()
    return jsonify({'success': True, 'message': 'Logged out successfully'})

@app.route('/api/admin/analytics', methods=['GET'])
def get_analytics():
    """Get analytics data for dashboard"""
    try:
        if 'admin_id' not in session:
            return jsonify({'error': 'Unauthorized'}), 401
        
        # Get total appointments
        total_appointments = Appointment.query.count()
        
        # Get total unique conversations (unique phone numbers)
        total_conversations = db.session.query(Conversation.client_phone).distinct().count()
        
        # Get appointments by status
        pending_appointments = Appointment.query.filter_by(status='Pending').count()
        confirmed_appointments = Appointment.query.filter_by(status='Confirmed').count()
        declined_appointments = Appointment.query.filter_by(status='Declined').count()
        
        # Get appointments per accountant
        appointments_per_accountant = db.session.query(
            Accountant.name,
            func.count(Appointment.id).label('count')
        ).outerjoin(Appointment).group_by(Accountant.name).all()
        
        # Get weekly appointment trend (past 4 weeks)
        from datetime import date, timedelta
        four_weeks_ago = date.today() - timedelta(weeks=4)
        weekly_appointments = []
        
        # Generate weekly data points
        for i in range(4):
            week_start = four_weeks_ago + timedelta(weeks=i)
            week_end = week_start + timedelta(days=6)
            
            count = Appointment.query.filter(
                Appointment.created_at >= week_start,
                Appointment.created_at <= week_end
            ).count()
            
            weekly_appointments.append({
                'week': week_start.strftime('%m/%d'),
                'count': count
            })
        
        # Format data for charts
        accountant_chart_data = {
            'labels': [row[0] for row in appointments_per_accountant],
            'data': [row[1] for row in appointments_per_accountant]
        }
        
        weekly_chart_data = {
            'labels': [item['week'] for item in weekly_appointments],
            'data': [item['count'] for item in weekly_appointments]
        }
        
        return jsonify({
            'total_appointments': total_appointments,
            'total_conversations': total_conversations,
            'pending_appointments': pending_appointments,
            'confirmed_appointments': confirmed_appointments,
            'declined_appointments': declined_appointments,
            'appointments_per_accountant': accountant_chart_data,
            'weekly_appointments': weekly_chart_data
        })
        
    except Exception as e:
        logging.error(f"Error getting analytics: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/appointments', methods=['GET'])
def get_admin_appointments():
    """Get appointments with filters for admin dashboard"""
    try:
        if 'admin_id' not in session:
            return jsonify({'error': 'Unauthorized'}), 401
        
        page = int(request.args.get('page', 1))
        per_page = 10
        accountant_filter = request.args.get('accountant')
        status_filter = request.args.get('status')
        date_from = request.args.get('date_from')
        date_to = request.args.get('date_to')
        
        query = Appointment.query.join(Accountant)
        
        if accountant_filter:
            query = query.filter(Accountant.name.ilike(f'%{accountant_filter}%'))
        if status_filter:
            query = query.filter(Appointment.status == status_filter)
        if date_from:
            query = query.filter(Appointment.appointment_date >= datetime.strptime(date_from, '%Y-%m-%d').date())
        if date_to:
            query = query.filter(Appointment.appointment_date <= datetime.strptime(date_to, '%Y-%m-%d').date())
        
        paginated = query.order_by(Appointment.appointment_date.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )
        
        appointments_data = []
        for appointment in paginated.items:
            appointments_data.append({
                'id': appointment.id,
                'client_name': appointment.client_name,
                'client_phone': appointment.client_phone,
                'accountant_id': appointment.accountant_id,
                'accountant_name': appointment.accountant_ref.name,
                'appointment_date': appointment.appointment_date.isoformat(),
                'appointment_time': appointment.appointment_time.strftime('%H:%M'),
                'status': appointment.status,
                'created_at': appointment.created_at.isoformat()
            })
        
        return jsonify({
            'appointments': appointments_data,
            'pagination': {
                'page': page,
                'pages': paginated.pages,
                'per_page': per_page,
                'total': paginated.total
            }
        })
        
    except Exception as e:
        logging.error(f"Error getting admin appointments: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/appointments/<int:appointment_id>', methods=['PUT', 'DELETE'])
def manage_appointment(appointment_id):
    """Update or delete an appointment"""
    try:
        if 'admin_id' not in session:
            return jsonify({'error': 'Unauthorized'}), 401
        
        appointment = Appointment.query.get_or_404(appointment_id)
        
        if request.method == 'PUT':
            data = request.get_json()
            action = data.get('action')
            
            if action == 'reassign':
                new_accountant_id = data.get('new_accountant_id')
                if not new_accountant_id:
                    return jsonify({'error': 'New accountant ID required'}), 400
                
                # Verify new accountant exists
                new_accountant = Accountant.query.get(new_accountant_id)
                if not new_accountant:
                    return jsonify({'error': 'New accountant not found'}), 404
                
                old_accountant_name = appointment.accountant_ref.name
                appointment.accountant_id = new_accountant_id
                appointment.updated_at = datetime.utcnow()
                
                # Update status to pending for new accountant confirmation
                appointment.status = 'Pending'
                
                db.session.commit()
                
                # Send notification to new accountant
                message = f"New appointment assigned to you:\nClient: {appointment.client_name}\nDate: {appointment.appointment_date}\nTime: {appointment.appointment_time.strftime('%I:%M %p')}\n\nReply 'CONFIRM' to accept or 'DECLINE' to reject."
                twilio_service.send_sms(new_accountant.phone_number, message)
                
                # Notify client of reassignment
                client_message = f"Your appointment has been reassigned from {old_accountant_name} to {new_accountant.name}. Date and time remain the same: {appointment.appointment_date} at {appointment.appointment_time.strftime('%I:%M %p')}. You will receive confirmation shortly."
                twilio_service.send_sms(appointment.client_phone, client_message)
                
                return jsonify({
                    'success': True,
                    'message': f'Appointment reassigned from {old_accountant_name} to {new_accountant.name}'
                })
            
            elif action == 'update_status':
                new_status = data.get('status')
                if new_status not in ['Pending', 'Confirmed', 'Declined', 'Cancelled']:
                    return jsonify({'error': 'Invalid status'}), 400
                
                old_status = appointment.status
                appointment.status = new_status
                appointment.updated_at = datetime.utcnow()
                db.session.commit()
                
                # Notify client of status change
                if new_status == 'Cancelled':
                    client_message = f"Your appointment with {appointment.accountant_ref.name} on {appointment.appointment_date} at {appointment.appointment_time.strftime('%I:%M %p')} has been cancelled."
                    twilio_service.send_sms(appointment.client_phone, client_message)
                
                return jsonify({
                    'success': True,
                    'message': f'Appointment status updated from {old_status} to {new_status}'
                })
            
            else:
                return jsonify({'error': 'Invalid action'}), 400
        
        elif request.method == 'DELETE':
            client_name = appointment.client_name
            accountant_name = appointment.accountant_ref.name
            
            # Clear any client session references
            ClientSession.query.filter_by(pending_appointment_id=appointment_id).update({'pending_appointment_id': None})
            
            # Delete the appointment
            db.session.delete(appointment)
            db.session.commit()
            
            # Notify client of deletion
            client_message = f"Your appointment with {accountant_name} on {appointment.appointment_date} at {appointment.appointment_time.strftime('%I:%M %p')} has been cancelled. Please contact us to reschedule."
            twilio_service.send_sms(appointment.client_phone, client_message)
            
            return jsonify({
                'success': True,
                'message': f'Appointment for {client_name} with {accountant_name} deleted successfully'
            })
            
    except Exception as e:
        logging.error(f"Error managing appointment: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/behavior', methods=['GET', 'POST'])
def chatbot_behavior():
    """Get or update chatbot behavior configuration"""
    try:
        if 'admin_id' not in session:
            return jsonify({'error': 'Unauthorized'}), 401
        
        if request.method == 'GET':
            config = ChatbotConfig.query.first()
            if not config:
                config = ChatbotConfig(
                    tone='Professional',
                    custom_responses='{}',
                    knowledge_base_content='{}',
                    updated_by=session['admin_username']
                )
                db.session.add(config)
                db.session.commit()
            
            return jsonify({
                'tone': config.tone,
                'custom_responses': json.loads(config.custom_responses or '{}'),
                'knowledge_base_content': json.loads(config.knowledge_base_content or '{}'),
                'updated_at': config.updated_at.isoformat(),
                'updated_by': config.updated_by
            })
        
        elif request.method == 'POST':
            data = request.get_json()
            config = ChatbotConfig.query.first()
            
            if not config:
                config = ChatbotConfig()
                db.session.add(config)
            
            config.tone = data.get('tone', 'Professional')
            config.custom_responses = json.dumps(data.get('custom_responses', {}))
            config.knowledge_base_content = json.dumps(data.get('knowledge_base_content', {}))
            config.updated_by = session['admin_username']
            config.updated_at = datetime.utcnow()
            
            db.session.commit()
            
            return jsonify({
                'success': True,
                'message': 'Chatbot configuration updated successfully'
            })
            
    except Exception as e:
        logging.error(f"Error managing chatbot behavior: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/team', methods=['GET', 'POST'])
def manage_team():
    """Get or add team members (accountants)"""
    try:
        if 'admin_id' not in session:
            return jsonify({'error': 'Unauthorized'}), 401
        
        if request.method == 'GET':
            accountants = Accountant.query.all()
            team_data = []
            
            for accountant in accountants:
                team_data.append({
                    'id': accountant.id,
                    'name': accountant.name,
                    'phone_number': accountant.phone_number,
                    'start_time': accountant.start_time.strftime('%H:%M'),
                    'end_time': accountant.end_time.strftime('%H:%M'),
                    'created_at': accountant.created_at.isoformat()
                })
            
            return jsonify({'team_members': team_data})
        
        elif request.method == 'POST':
            data = request.get_json()
            name = data.get('name')
            phone_number = data.get('phone_number')
            
            if not name or not phone_number:
                return jsonify({'error': 'Name and phone number are required'}), 400
            
            # Check if phone number already exists
            existing = Accountant.query.filter_by(phone_number=phone_number).first()
            if existing:
                return jsonify({'error': 'Phone number already exists'}), 400
            
            # Set default password as "password123" for new accountants
            accountant = Accountant(
                name=name,
                phone_number=phone_number
            )
            accountant.set_password("password123")
            
            db.session.add(accountant)
            db.session.commit()
            
            # Send comprehensive welcome SMS to accountant
            app_url = request.host_url.rstrip('/')
            welcome_message = f"""Welcome to RTS (Reliable Tax Services), {name}! 

You're now part of our AI-powered booking system. 

🔗 Team Dashboard: {app_url}/team
👤 Username: {name}
🔑 Password: password123

Features:
• View & manage your appointments
• Approve/decline booking requests via SMS
• Update your availability & profile
• Change your password anytime

The system will text you when clients request appointments for confirmation. Login to get started!

- RTS Team"""
            twilio_service.send_sms(phone_number, welcome_message)
            
            return jsonify({
                'success': True,
                'message': f'Accountant {name} added successfully',
                'id': accountant.id
            })
            
    except Exception as e:
        logging.error(f"Error managing team: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/team/<int:team_id>', methods=['PUT', 'DELETE'])
def manage_team_member(team_id):
    """Update or delete a team member"""
    try:
        if 'admin_id' not in session:
            return jsonify({'error': 'Unauthorized'}), 401
        
        accountant = Accountant.query.get_or_404(team_id)
        
        if request.method == 'PUT':
            data = request.get_json()
            
            # Update name if provided
            if 'name' in data:
                accountant.name = data['name'].strip()
            
            # Update phone number if provided with validation
            if 'phone_number' in data:
                new_phone = data['phone_number'].strip()
                if not new_phone.startswith('+'):
                    new_phone = '+1' + new_phone.replace('-', '').replace('(', '').replace(')', '').replace(' ', '')
                
                # Check if phone number already exists for another accountant
                existing = Accountant.query.filter(
                    Accountant.phone_number == new_phone,
                    Accountant.id != team_id
                ).first()
                
                if existing:
                    return jsonify({'error': 'Phone number already exists for another accountant'}), 400
                
                accountant.phone_number = new_phone
            
            db.session.commit()
            
            return jsonify({
                'success': True,
                'message': f'Accountant {accountant.name} updated successfully'
            })
        
        elif request.method == 'DELETE':
            name = accountant.name
            
            # Check if accountant has active appointments
            active_appointments_query = Appointment.query.filter(
                Appointment.accountant_id == team_id,
                Appointment.status.in_(['Pending', 'Confirmed'])
            )
            active_appointments = active_appointments_query.count()
            
            if active_appointments > 0:
                # Get details of active appointments for better error message
                appointments = active_appointments_query.all()
                appointment_details = [f"{app.client_name} ({app.status})" for app in appointments]
                return jsonify({
                    'error': f'Cannot delete {name}. They have {active_appointments} active appointments: {", ".join(appointment_details)}. Please cancel or reassign these appointments first.'
                }), 400
            
            # Check for any appointments at all (including past ones)
            total_appointments = Appointment.query.filter_by(accountant_id=team_id).count()
            
            if total_appointments > 0:
                # For safety, update all appointments to reference a "deleted accountant" or handle differently
                # But for now, we'll delete the accountant if no active appointments
                logging.info(f"Deleting accountant {name} who has {total_appointments} total appointments (all inactive)")
            
            # Delete the accountant
            db.session.delete(accountant)
            db.session.commit()
            
            return jsonify({
                'success': True,
                'message': f'Accountant {name} deleted successfully'
            })
            
    except Exception as e:
        logging.error(f"Error managing team member: {str(e)}")
        return jsonify({'error': str(e)}), 500

# Team Dashboard Routes
@app.route('/team')
def team_dashboard():
    """Team dashboard page for accountants"""
    return render_template('team_dashboard.html')

@app.route('/api/team/login', methods=['POST'])
def team_login():
    """Team login endpoint for accountants"""
    try:
        data = request.get_json()
        username = data.get('username')
        password = data.get('password')
        
        if not username or not password:
            return jsonify({'error': 'Username and password required'}), 400
        
        # Find accountant by name (username)
        accountant = Accountant.query.filter_by(name=username).first()
        
        if accountant and accountant.check_password(password):
            session['team_logged_in'] = True
            session['accountant_id'] = accountant.id
            session['accountant_name'] = accountant.name
            return jsonify({
                'success': True,
                'message': 'Login successful', 
                'name': accountant.name,
                'redirect': '/team'
            })
        else:
            return jsonify({'success': False, 'error': 'Invalid credentials'}), 401
    except Exception as e:
        logging.error(f"Error in team login: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/team/logout', methods=['POST'])
def team_logout():
    """Team logout endpoint"""
    session.pop('team_logged_in', None)
    session.pop('accountant_id', None)
    session.pop('accountant_name', None)
    return jsonify({'message': 'Logged out successfully'})

@app.route('/api/team/appointments', methods=['GET', 'POST'])
def get_team_appointments():
    """Get appointments for logged-in accountant or update appointment status"""
    try:
        if 'team_logged_in' not in session:
            return jsonify({'error': 'Unauthorized'}), 401
        
        accountant_id = session.get('accountant_id')
        if not accountant_id:
            return jsonify({'error': 'Invalid session'}), 401
        
        if request.method == 'POST':
            # Handle appointment approval/rejection
            data = request.get_json()
            appointment_id = data.get('appointment_id')
            new_status = data.get('status')
            
            if not appointment_id or new_status not in ['Confirmed', 'Declined']:
                return jsonify({'error': 'Invalid request data'}), 400
            
            appointment = Appointment.query.filter_by(
                id=appointment_id, 
                accountant_id=accountant_id
            ).first()
            
            if not appointment:
                return jsonify({'error': 'Appointment not found'}), 404
            
            appointment.status = new_status
            appointment.updated_at = datetime.utcnow()
            db.session.commit()
            
            # Send SMS notification to client
            try:
                from twilio_service import TwilioService
                twilio_service = TwilioService()
                
                accountant = Accountant.query.get(accountant_id)
                status_text = "confirmed" if new_status == "Confirmed" else "declined"
                
                message = f"Your appointment with {accountant.name} on {appointment.appointment_date.strftime('%B %d, %Y')} at {appointment.appointment_time.strftime('%I:%M %p')} has been {status_text}."
                
                if new_status == "Declined":
                    message += " Please contact us to reschedule."
                
                twilio_service.send_sms(appointment.client_phone, message)
            except Exception as e:
                logging.error(f"Error sending SMS notification: {str(e)}")
            
            return jsonify({'message': f'Appointment {status_text} successfully'})
        
        # GET request - fetch appointments
        # Get filter parameters
        status_filter = request.args.get('status', 'all')
        date_from = request.args.get('date_from')
        date_to = request.args.get('date_to')
        page = int(request.args.get('page', 1))
        per_page = int(request.args.get('per_page', 10))
        
        # Build query
        query = Appointment.query.filter_by(accountant_id=accountant_id)
        
        if status_filter != 'all':
            query = query.filter_by(status=status_filter)
        
        if date_from:
            query = query.filter(Appointment.appointment_date >= datetime.strptime(date_from, '%Y-%m-%d').date())
        
        if date_to:
            query = query.filter(Appointment.appointment_date <= datetime.strptime(date_to, '%Y-%m-%d').date())
        
        # Order by date and time
        query = query.order_by(Appointment.appointment_date.desc(), Appointment.appointment_time.desc())
        
        # Paginate
        paginated_appointments = query.paginate(
            page=page, per_page=per_page, error_out=False
        )
        
        appointments_list = []
        for appointment in paginated_appointments.items:
            appointments_list.append({
                'id': appointment.id,
                'client_name': appointment.client_name,
                'client_phone': appointment.client_phone,
                'appointment_date': appointment.appointment_date.strftime('%Y-%m-%d'),
                'appointment_time': appointment.appointment_time.strftime('%H:%M'),
                'status': appointment.status,
                'created_at': appointment.created_at.strftime('%Y-%m-%d %H:%M:%S')
            })
        
        return jsonify({
            'appointments': appointments_list,
            'pagination': {
                'page': page,
                'pages': paginated_appointments.pages,
                'per_page': per_page,
                'total': paginated_appointments.total
            }
        })
    
    except Exception as e:
        logging.error(f"Error fetching team appointments: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/team/availability', methods=['GET', 'PUT'])
def manage_team_availability():
    """Get or update accountant availability"""
    try:
        if 'team_logged_in' not in session:
            return jsonify({'error': 'Unauthorized'}), 401
        
        accountant_id = session.get('accountant_id')
        if not accountant_id:
            return jsonify({'error': 'Invalid session'}), 401
        
        accountant = Accountant.query.get_or_404(accountant_id)
        
        if request.method == 'GET':
            blocked_times = []
            if accountant.blocked_times:
                try:
                    blocked_times = json.loads(accountant.blocked_times)
                except json.JSONDecodeError:
                    blocked_times = []
            
            return jsonify({
                'start_time': accountant.start_time.strftime('%H:%M'),
                'end_time': accountant.end_time.strftime('%H:%M'),
                'blocked_times': blocked_times
            })
        
        elif request.method == 'PUT':
            data = request.get_json()
            
            if data.get('start_time'):
                accountant.start_time = datetime.strptime(data['start_time'], '%H:%M').time()
            if data.get('end_time'):
                accountant.end_time = datetime.strptime(data['end_time'], '%H:%M').time()
            if 'blocked_times' in data:
                accountant.blocked_times = json.dumps(data['blocked_times'])
            
            db.session.commit()
            return jsonify({'message': 'Availability updated successfully'})
    
    except Exception as e:
        logging.error(f"Error managing team availability: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/team/password', methods=['POST'])
def change_team_password():
    """Change accountant password"""
    try:
        if 'team_logged_in' not in session:
            return jsonify({'error': 'Unauthorized'}), 401
        
        accountant_id = session.get('accountant_id')
        if not accountant_id:
            return jsonify({'error': 'Invalid session'}), 401
        
        data = request.get_json()
        current_password = data.get('current_password')
        new_password = data.get('new_password')
        
        if not current_password or not new_password:
            return jsonify({'error': 'Current and new passwords required'}), 400
        
        accountant = Accountant.query.get_or_404(accountant_id)
        
        if not accountant.check_password(current_password):
            return jsonify({'error': 'Current password is incorrect'}), 400
        
        accountant.set_password(new_password)
        db.session.commit()
        
        return jsonify({'message': 'Password changed successfully'})
    
    except Exception as e:
        logging.error(f"Error changing team password: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/team/profile', methods=['GET', 'PUT'])
def manage_team_profile():
    """Get or update accountant profile"""
    try:
        if 'team_logged_in' not in session:
            return jsonify({'error': 'Unauthorized'}), 401
        
        accountant_id = session.get('accountant_id')
        if not accountant_id:
            return jsonify({'error': 'Invalid session'}), 401
        
        accountant = Accountant.query.get_or_404(accountant_id)
        
        if request.method == 'GET':
            return jsonify({
                'id': accountant.id,
                'name': accountant.name,
                'phone_number': accountant.phone_number,
                'start_time': accountant.start_time.strftime('%H:%M'),
                'end_time': accountant.end_time.strftime('%H:%M')
            })
        
        elif request.method == 'PUT':
            data = request.get_json()
            
            if 'phone_number' in data:
                new_phone = data['phone_number'].strip()
                if not new_phone.startswith('+'):
                    new_phone = '+1' + new_phone.replace('-', '').replace('(', '').replace(')', '').replace(' ', '')
                
                # Check if phone number already exists for another accountant
                existing = Accountant.query.filter(
                    Accountant.phone_number == new_phone,
                    Accountant.id != accountant_id
                ).first()
                
                if existing:
                    return jsonify({'error': 'Phone number already exists'}), 400
                
                accountant.phone_number = new_phone
            
            if 'name' in data:
                accountant.name = data['name'].strip()
            
            db.session.commit()
            return jsonify({'message': 'Profile updated successfully'})
    
    except Exception as e:
        logging.error(f"Error managing team profile: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/team/profile')
def get_team_profile():
    """Get logged-in accountant profile"""
    try:
        if 'team_logged_in' not in session:
            return jsonify({'error': 'Unauthorized'}), 401
        
        accountant_id = session.get('accountant_id')
        accountant_name = session.get('accountant_name')
        
        if not accountant_id:
            return jsonify({'error': 'Invalid session'}), 401
        
        return jsonify({
            'id': accountant_id,
            'name': accountant_name,
            'logged_in': True
        })
    except Exception as e:
        logging.error(f"Error getting team profile: {str(e)}")
        return jsonify({'error': str(e)}), 500

# Notification Routes
@app.route('/api/notifications/daily', methods=['GET', 'POST'])
def handle_daily_notifications():
    """Send daily SMS notifications to accountants (manual trigger for testing)"""
    try:
        from notification_service import NotificationService
        notification_service = NotificationService()
        
        if request.method == 'POST':
            result = notification_service.send_daily_notifications()
            return jsonify({'message': result})
        else:
            summary = notification_service.get_daily_summary()
            return jsonify({'summary': summary})
    
    except Exception as e:
        logging.error(f"Error handling daily notifications: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/notifications/test')
def test_notifications():
    """Test endpoint to verify notification system"""
    try:
        from notification_service import NotificationService
        notification_service = NotificationService()
        
        # Get summary without sending
        summary = notification_service.get_daily_summary()
        return jsonify({
            'message': 'Notification system is ready',
            'summary': summary,
            'test_mode': True
        })
    
    except Exception as e:
        logging.error(f"Error testing notifications: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/status')
def system_status():
    """System status and testing page"""
    return render_template('test_status.html')

# Session Maintenance Routes
@app.route('/api/maintenance/sessions', methods=['GET', 'POST'])
def session_maintenance():
    \"\"\"Session maintenance endpoint for admin\"\"\"
    try:
        # Check admin authentication
        if 'admin_id' not in session:
            return jsonify({'error': 'Unauthorized access'}), 401
        
        from session_cleanup_service import cleanup_service
        
        if request.method == 'GET':
            # Get current session statistics
            stats = cleanup_service.get_session_statistics()
            return jsonify({
                'statistics': stats,
                'timestamp': datetime.utcnow().isoformat()
            })
        
        elif request.method == 'POST':
            # Run maintenance tasks
            maintenance_results = cleanup_service.run_full_maintenance()
            return jsonify({
                'maintenance_results': maintenance_results,
                'success': True
            })
            
    except Exception as e:
        logging.error(f\"Error in session maintenance: {str(e)}\")
        return jsonify({'error': str(e)}), 500

@app.route('/api/maintenance/reset-session', methods=['POST'])
def reset_user_session():
    \"\"\"Force reset a user's session (admin only)\"\"\"
    try:
        # Check admin authentication
        if 'admin_id' not in session:
            return jsonify({'error': 'Unauthorized access'}), 401
        
        data = request.get_json()
        phone_number = data.get('phone_number')
        
        if not phone_number:
            return jsonify({'error': 'Phone number is required'}), 400
        
        from session_cleanup_service import cleanup_service
        
        success = cleanup_service.force_reset_session(phone_number)
        
        if success:
            return jsonify({
                'success': True,
                'message': f'Session reset successfully for {phone_number}'
            })
        else:
            return jsonify({
                'success': False,
                'message': f'No session found for {phone_number}'
            })
            
    except Exception as e:
        logging.error(f\"Error resetting user session: {str(e)}\")
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
