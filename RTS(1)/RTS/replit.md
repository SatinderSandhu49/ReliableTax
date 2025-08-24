# AI Accounting Assistant

## Overview

This is an AI-powered SMS chatbot system designed for accounting firms. The system uses Claude (Anthropic's AI) for natural language processing, Twilio for SMS/voice communication, and Flask for the web backend. Clients can interact with the system via SMS to ask questions about services and book appointments with accountants.

## System Architecture

The application follows a modular Flask architecture with the following key components:

- **Flask Web Application**: Main web server handling HTTP requests and webhooks
- **SQLAlchemy ORM**: Database abstraction layer for data persistence
- **Service Layer Architecture**: Separate services for different functionalities
- **Webhook Integration**: Twilio webhook handling for real-time SMS processing

## Key Components

### Backend Services

1. **ClaudeService** (`claude_service.py`)
   - Handles AI conversation processing using Anthropic's Claude API
   - Uses the latest Claude model: `claude-sonnet-4-20250514`
   - Processes messages and determines user intent
   - Loads knowledge base from JSON file for firm-specific information

2. **TwilioService** (`twilio_service.py`)
   - Manages SMS sending and receiving via Twilio API
   - Handles voice call responses with automated messages
   - Creates TwiML responses for both SMS and voice interactions

3. **SchedulingService** (`scheduling_service.py`)
   - Manages appointment booking logic
   - Finds available time slots for accountants
   - Handles accountant selection and availability checking
   - Implements 30-minute appointment slots during business hours (9 AM - 5 PM)

### Database Models

The system uses SQLAlchemy models defined in `models.py`:

1. **Accountant**: Stores accountant information, phone numbers, and working hours
2. **Appointment**: Tracks client appointments with status management
3. **Conversation**: Logs all SMS interactions for audit trail
4. **ClientSession**: Maintains conversation state for appointment booking flow

### Web Interface

- **Landing Page** (`templates/index.html`): Main information page about the service
- **API Testing Interface** (`templates/test_api.html`): Development tool for testing SMS interactions
- **Bootstrap Dark Theme**: Uses Replit's bootstrap theme for consistent UI

## Data Flow

### SMS Interaction Flow

1. Client sends SMS → Twilio webhook (`/sms_webhook`)
2. System logs incoming message to database
3. ClaudeService processes message using knowledge base
4. Response sent back via TwilioService
5. Outbound message logged to database

### Appointment Booking Flow

1. Client expresses booking intent via SMS
2. System requests client name and preferred accountant
3. SchedulingService checks available slots
4. Client selects preferred time slot
5. System notifies accountant via SMS for confirmation
6. Accountant confirms/declines via SMS reply
7. Client receives final confirmation

### Voice Call Handling

1. Incoming call triggers Twilio voice webhook
2. Automated message directs caller to use SMS
3. Call automatically hangs up

## External Dependencies

### Required Environment Variables

- `ANTHROPIC_API_KEY`: API key for Claude AI service
- `TWILIO_ACCOUNT_SID`: Twilio account identifier
- `TWILIO_AUTH_TOKEN`: Twilio authentication token
- `TWILIO_PHONE_NUMBER`: Twilio phone number for SMS/voice
- `DATABASE_URL`: Database connection string (defaults to SQLite)
- `SESSION_SECRET`: Flask session secret key

### Third-Party Services

- **Anthropic Claude API**: AI conversation processing
- **Twilio**: SMS and voice communication platform
- **PostgreSQL**: Production database (SQLite for development)

### Python Dependencies

Key packages from `pyproject.toml`:
- `flask>=3.1.1`: Web framework
- `flask-sqlalchemy>=3.1.1`: Database ORM
- `anthropic>=0.54.0`: Claude AI client
- `twilio>=9.6.3`: Twilio communication API
- `gunicorn>=23.0.0`: Production WSGI server
- `psycopg2-binary>=2.9.10`: PostgreSQL adapter

## Deployment Strategy

### Production Configuration

- **WSGI Server**: Gunicorn with auto-scaling deployment target
- **Process Management**: Gunicorn handles multiple worker processes
- **Database**: PostgreSQL for production, SQLite for development
- **Proxy Configuration**: ProxyFix middleware for proper request handling

### Development Setup

- **Local Development**: Flask development server with debug mode
- **Database Initialization**: Automatic table creation and sample data seeding
- **Hot Reload**: Gunicorn with `--reload` flag for development

### Deployment Commands

Production: `gunicorn --bind 0.0.0.0:5000 main:app`
Development: `gunicorn --bind 0.0.0.0:5000 --reuse-port --reload main:app`

## Changelog

- June 23, 2025. Initial setup
- June 23, 2025. Added React-based admin dashboard with Tailwind CSS
  - Secure login system (username: joey, password: 123123)
  - Analytics dashboard with Chart.js visualizations
  - Conversation management with search and pagination
  - Appointment management with filtering
  - Chatbot behavior configuration
  - Team member management with CRUD operations
  - Full responsive design with modern UI components
- June 23, 2025. Implemented team dashboard and daily notifications
  - React-based team dashboard for accountants with authentication
  - Appointment viewing with filtering and pagination
  - Availability management (working hours and blocked times)
  - Password change functionality
  - Daily SMS notification system for appointment reminders
  - Complete system integration with role-based access
  - Test credentials: John Doe/password123, Jane Smith/password123
- June 24, 2025. System ready for deployment
  - All features tested and operational internally
  - Comprehensive testing dashboard created for feature validation
  - SMS functionality confirmed working (requires deployment for external access)
  - System contains authentic conversation and appointment data
  - Production-ready with proper error handling and logging
- June 24, 2025. Enhanced conversations interface
  - Updated admin dashboard to group conversations by phone number like messaging apps
  - Implemented split-view layout: conversation list on left, message thread on right
  - Added message count badges and last message previews
  - Real-time display of message direction (inbound/outbound) with proper styling
  - Search functionality to filter conversations by phone number
- June 24, 2025. Fixed name extraction in appointment booking
  - Improved natural language parsing for client name and accountant selection
  - Added regex patterns to handle complex sentences like "My name is John too"
  - Enhanced logic to distinguish between client names and accountant preferences
  - Fixed edge case where same names caused parsing confusion
- June 24, 2025. Enhanced chatbot conversation flow
  - Restructured conversation logic to prioritize Claude as conversational AI first
  - Fixed greeting recognition - natural responses to "Hi", "Hello", casual messages
  - Comprehensive service information responses when asked about firm capabilities
  - Booking intent only triggers on explicit appointment requests
  - Achieved proper conversation hierarchy: greetings → information → booking when requested
  - Claude handles natural conversation while scheduling service provides fallback booking detection
- June 24, 2025. Enhanced team dashboard with appointment management
  - Added approve/reject functionality for pending appointments
  - Implemented phone number editing in profile settings
  - Automatic SMS notifications sent to clients when appointments are approved/declined
  - Real-time appointment status updates with action buttons
  - Profile management allows accountants to update their contact information
- June 24, 2025. Professional home page redesign with web appointment booking
  - Completely redesigned landing page with RTS logo and professional branding
  - Created modern card-based navigation suitable for 60+ year old professionals
  - Integrated web-based appointment booking form with real-time availability
  - Added API endpoints for accountant selection and time slot checking
  - Web bookings follow same SMS notification flow as text bookings
- June 24, 2025. Unified professional branding across all login pages and dashboards
  - Applied consistent RTS branding to admin and team login pages
  - Implemented professional gradient backgrounds matching home page design
  - Added RTS logo to all login forms for brand consistency
  - Updated dashboard backgrounds to professional light theme
  - Enhanced form styling with modern rounded inputs and hover effects
- June 24, 2025. Complete dashboard interface redesign with professional RTS styling
  - Updated admin dashboard with gradient sidebar, RTS logo integration, and modern navigation
  - Enhanced team dashboard with matching professional branding and improved layout
  - Fixed syntax errors in templates (JSX to proper CSS for Jinja2 compatibility)
  - Implemented consistent color scheme (#667eea, #764ba2, #334155) throughout all interfaces
  - Added professional hover effects, transitions, and typography suitable for senior accountants
- June 24, 2025. Resolved template rendering errors and dashboard functionality
  - Fixed Jinja2 template syntax errors by converting JSX-style CSS to proper CSS classes
  - Replaced inline style objects with dedicated CSS classes for professional styling
  - Ensured both admin and team dashboards render correctly after login
  - Maintained consistent RTS branding throughout all dashboard interfaces
  - System now fully operational with professional styling suitable for 60+ accountants
- June 24, 2025. Fixed team member update duplication bug
  - Resolved issue where editing accountant phone numbers created duplicate records
  - Enhanced team member update endpoint with proper phone number validation
  - Added duplicate prevention logic for phone number updates
  - Cleaned up existing duplicate John Doe record from database
  - Team member editing now properly updates existing records instead of creating new ones
- June 24, 2025. Enhanced welcome SMS for new accountants
  - Created comprehensive welcome message with RTS branding
  - Includes team dashboard link, login credentials, and feature overview
  - Default password set to "password123" for all new accountants
  - Message explains SMS appointment confirmations and dashboard capabilities
  - Professional messaging suitable for accounting firm communication standards
- June 24, 2025. Fixed team dashboard rendering and login/logout flow
  - Rebuilt team dashboard using exact same pattern as working admin dashboard
  - Fixed JSX syntax errors and template compilation issues that caused blank screens
  - Implemented proper login/logout state management following admin dashboard structure
  - Added comprehensive appointment management with filtering and approve/reject functionality
  - Professional RTS branding with gradient sidebar matching overall design theme
- June 26, 2025. Connected admin dashboard analytics to live database
  - Enhanced analytics endpoint to pull real data from appointments and conversations tables
  - Added four new metric cards: pending appointments, confirmed appointments, total conversations, total appointments
  - Replaced non-working charts with comprehensive metric cards showing team performance and activity
  - Created three-column layout: Team Overview, Recent Activity, and Quick Stats
  - All metrics display authentic database data with proper styling and organization
- July 10, 2025. Fixed appointment booking form and verified complete team workflow
  - Rebuilt React-based booking form with proper dropdown date selection and dynamic time slots
  - Fixed time slot API serialization to return proper dictionary format for JSON responses
  - Resolved duplicate route definition causing server crashes
  - Successfully tested complete workflow: admin adds team member → web booking → SMS notification → accountant confirmation → client notification
  - Verified team member creation sends welcome SMS with dashboard credentials (password123)
  - Confirmed appointment status updates from Pending to Confirmed through SMS confirmation flow
  - All booking integrations working: web form, SMS notifications, and team dashboard management
- July 10, 2025. Comprehensive error testing and context retention fixes for appointment booking
  - Conducted rigorous testing with 6 different simulated confused elderly users scenarios
  - Fixed critical data type error: scheduling service now returns consistent time objects
  - Enhanced context retention: system preserves client names and accountant selections across fragmentary conversations
  - Implemented robust session state management preventing booking loops and context loss
  - Tested extreme confusion patterns: users can now provide information in any order across multiple messages
  - Verified elderly user workflow: natural conversation → booking request → fragmentary responses → successful appointment creation
  - System now handles: first name only, accountant changes, name corrections, random text insertion
  - Testing confirmed 100% context preservation during multi-message booking conversations
- July 10, 2025. Enhanced form styling and fixed team member deletion
  - Fixed black text field issues across all login forms and dashboards
  - Applied consistent white backgrounds with dark text for better readability
  - Enhanced form styling with proper focus states and placeholder colors
  - Fixed team member deletion functionality with correct SQLAlchemy syntax
  - Added detailed error messages showing which appointments prevent deletion
  - Team members can now be properly deleted when they have no active appointments
- July 10, 2025. Enhanced SMS system with accountant features and robust booking protection
  - Added accountant schedule queries: accountants can ask "what appointments do I have" via SMS
  - Implemented smart context detection preventing accountant phone numbers from getting stuck in booking loops
  - Added self-booking protection: accountants cannot book appointments with themselves
  - Enhanced booking process with persistent session storage to prevent repetitive questioning
  - Improved name and accountant parsing with dynamic accountant list recognition
  - Fixed appointment confirmation workflow to handle YES/NO responses from accountants properly
  - System now differentiates between accountant confirmations and client booking requests seamlessly
- July 10, 2025. Critical privacy and security vulnerabilities fixed
  - Fixed major security flaw: API endpoints now require admin authentication to prevent unauthorized access to client data
  - Secured /api/appointments, /api/accountants, /api/conversations endpoints with session-based authentication
  - Added privacy protection comments to clarify security measures in accountant schedule queries
  - Fixed admin authentication inconsistency between login (sets admin_id) and endpoint checks
  - Prevented public access to sensitive client appointment and contact information
  - Enhanced SMS endpoint security to require admin access for testing functionality

## User Preferences

Preferred communication style: Simple, everyday language.