# IoT Device Management System - Backend Knowledge Transfer Documentation

## Table of Contents
1. [System Overview](#system-overview)
2. [Architecture](#architecture)
3. [Core Components](#core-components)
4. [Database Schema](#database-schema)
5. [MQTT Communication](#mqtt-communication)
6. [API Endpoints](#api-endpoints)
7. [Authentication & Security](#authentication--security)
8. [File Management & Google Drive Integration](#file-management--google-drive-integration)
9. [Campaign Management](#campaign-management)
10. [Device Management](#device-management)
11. [Testing & Monitoring](#testing--monitoring)
12. [Deployment & Configuration](#deployment--configuration)
13. [Error Handling & Logging](#error-handling--logging)
14. [Development Guidelines](#development-guidelines)

---

## System Overview

The **Catiline IoT Device Management System** is a comprehensive backend solution designed for managing IoT devices, digital advertisements, and marketing campaigns. The system enables centralized control of distributed IoT devices through MQTT communication, cloud storage integration, and real-time status monitoring.

### Key Features
- **Device Management**: Register, monitor, and control IoT devices remotely
- **Advertisement Management**: Upload, store, and distribute digital content
- **Campaign Management**: Create and deploy marketing campaigns across multiple devices
- **Real-time Communication**: MQTT-based device communication with acknowledgments
- **Cloud Storage**: Google Drive integration for file storage and sharing
- **User Authentication**: JWT-based authentication with Google OAuth support
- **Real-time Monitoring**: Device status tracking and campaign deployment monitoring

### Technology Stack
- **Backend Framework**: FastAPI (Python 3.13+)
- **Database**: PostgreSQL (Aiven Cloud)
- **Message Broker**: MQTT (HiveMQ Public Broker)
- **Authentication**: JWT + Google OAuth 2.0
- **Cloud Storage**: Google Drive API
- **ORM**: SQLAlchemy with async support
- **Package Manager**: UV (Ultra-fast Python package installer)

---

## Architecture

```
┌─────────────────┐    ┌──────────────────┐    ┌─────────────────┐
│   Frontend      │◄──►│   FastAPI        │◄──►│   PostgreSQL    │
│   (React)       │    │   Backend        │    │   Database      │
└─────────────────┘    └──────────────────┘    └─────────────────┘
                                │
                                ▼
                       ┌──────────────────┐
                       │   MQTT Broker    │
                       │   (HiveMQ)       │
                       └──────────────────┘
                                │
                                ▼
                       ┌──────────────────┐
                       │   IoT Devices    │
                       │   (Distributed)  │
                       └──────────────────┘
                                │
                                ▼
                       ┌──────────────────┐
                       │   Google Drive   │
                       │   (File Storage) │
                       └──────────────────┘
```

### Communication Flow
1. **Frontend ↔ Backend**: REST API calls over HTTP/HTTPS
2. **Backend ↔ Database**: Async SQLAlchemy ORM queries
3. **Backend ↔ MQTT Broker**: Publish/Subscribe messaging
4. **IoT Devices ↔ MQTT Broker**: Command/Response communication
5. **Backend ↔ Google Drive**: OAuth-based file operations

---

## Core Components

### 1. Main Application (`main.py`)
The central FastAPI application containing all core functionality:

- **Purpose**: Main application entry point and API definitions
- **Key Responsibilities**:
  - API endpoint definitions
  - Database models and relationships
  - MQTT service integration
  - Authentication middleware
  - Google Drive integration
  - Request/Response validation

### 2. Server Runner (`run_server.py`)
Production server launcher with environment-based configuration:

- **Purpose**: Production server startup script
- **Features**:
  - Environment variable configuration
  - Database connection validation
  - Uvicorn server configuration
  - Debug mode support

### 3. Database Utilities
- **`cleanup_database.py`**: Database maintenance and cleanup operations
- **`check_campaign_status.py`**: Campaign deployment status monitoring

### 4. Test Suite
- **`test_mqtt.py`**: MQTT broker connectivity testing
- **`test_device_simulation.py`**: Device response simulation
- **`test_api.py`**: API endpoint testing
- **`test_devices.py`**: Device management testing

---

## Database Schema

### Core Tables

#### 1. Users Table
```sql
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    email VARCHAR UNIQUE NOT NULL,
    hashed_password VARCHAR NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
```
**Purpose**: Store user authentication credentials and profile information.

#### 2. Devices Table
```sql
CREATE TABLE devices (
    id SERIAL PRIMARY KEY,
    device_id VARCHAR UNIQUE NOT NULL,        -- User-provided device identifier
    device_name VARCHAR NOT NULL,             -- Human-readable device name
    address VARCHAR NOT NULL,                 -- Physical address/location
    unique_identity VARCHAR UNIQUE NOT NULL,  -- MAC address, serial number
    description VARCHAR NOT NULL,             -- Device description
    owner_id INTEGER REFERENCES users(id),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
```
**Purpose**: Store IoT device information and ownership relationships.

#### 3. Advertisements Table
```sql
CREATE TABLE advertisements (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    title VARCHAR NOT NULL,
    description TEXT,
    category VARCHAR,
    priority VARCHAR DEFAULT 'medium',       -- high, medium, low
    tags TEXT,                              -- JSON string of tags
    google_drive_file_id VARCHAR NOT NULL,  -- Google Drive file identifier
    public_share_link VARCHAR NOT NULL,     -- Public download link
    file_size INTEGER,                      -- File size in bytes
    duration VARCHAR,                       -- Video duration
    resolution VARCHAR DEFAULT '8K',
    scheduled_start TIMESTAMP WITH TIME ZONE,
    scheduled_end TIMESTAMP WITH TIME ZONE,
    status VARCHAR DEFAULT 'active',        -- active, scheduled, paused
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
```
**Purpose**: Store advertisement content metadata and Google Drive references.

#### 4. Marketing Campaigns Table
```sql
CREATE TABLE marketing_campaigns (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    name VARCHAR NOT NULL,
    description TEXT,
    status VARCHAR DEFAULT 'draft',         -- draft, active, paused, completed, failed
    start_date TIMESTAMP WITH TIME ZONE,
    end_date TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
```
**Purpose**: Store marketing campaign definitions and lifecycle status.

#### 5. Campaign Advertisements (Junction Table)
```sql
CREATE TABLE campaign_advertisements (
    id SERIAL PRIMARY KEY,
    campaign_id INTEGER REFERENCES marketing_campaigns(id),
    advertisement_id INTEGER REFERENCES advertisements(id),
    play_type VARCHAR NOT NULL,             -- 'main' or 'scheduled'
    scheduled_start TIMESTAMP WITH TIME ZONE,
    scheduled_end TIMESTAMP WITH TIME ZONE,
    priority INTEGER DEFAULT 1,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
```
**Purpose**: Link advertisements to campaigns with scheduling information.

#### 6. Campaign Devices (Junction Table)
```sql
CREATE TABLE campaign_devices (
    id SERIAL PRIMARY KEY,
    campaign_id INTEGER REFERENCES marketing_campaigns(id),
    device_id INTEGER REFERENCES devices(id),
    deployment_status VARCHAR DEFAULT 'pending',  -- pending, deployed, failed, acknowledged
    deployed_at TIMESTAMP WITH TIME ZONE,
    last_response TEXT,                          -- JSON string of last device response
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
```
**Purpose**: Track campaign deployment status across devices.

#### 7. Device Responses Table
```sql
CREATE TABLE device_responses (
    id SERIAL PRIMARY KEY,
    device_id INTEGER REFERENCES devices(id),
    command_type VARCHAR NOT NULL,               -- scheduled, main, delete, reload, status
    response_data TEXT NOT NULL,                 -- JSON string
    campaign_id INTEGER REFERENCES marketing_campaigns(id),
    timestamp TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
```
**Purpose**: Store device command responses and acknowledgments.

#### 8. Device Tags Table
```sql
CREATE TABLE device_tags (
    id SERIAL PRIMARY KEY,
    device_id INTEGER REFERENCES devices(id),
    tag_name VARCHAR NOT NULL,
    tag_value VARCHAR NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
```
**Purpose**: Store device metadata for filtering and categorization.

#### 9. Google Drive Tokens Table
```sql
CREATE TABLE google_drive_tokens (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    access_token TEXT NOT NULL,
    refresh_token TEXT NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
```
**Purpose**: Store Google OAuth tokens for Drive API access.

---

## MQTT Communication

### MQTT Configuration
- **Broker**: HiveMQ Public Broker (`broker.hivemq.com:1883`)
- **Protocol**: MQTT v3.1.1
- **QoS Level**: 1 (At least once delivery)
- **Client ID**: `catiline_api_{random_hex}`

### Topic Structure
```
catiline/
├── devices/
│   ├── {device_id}/
│   │   ├── command     # Server → Device commands
│   │   ├── response    # Device → Server responses
│   │   └── status      # Device → Server status updates
│   └── +/
│       ├── status      # Wildcard for all device status
│       └── response    # Wildcard for all device responses
```

### Command Types

#### 1. Scheduled Command
```json
{
    "Action": "Scheduled",
    "ContentType": "video/mp4",
    "AdUrl": "https://drive.google.com/file/d/abc123/view",
    "AdName": "summer_sale_2025.mp4",
    "BookedSlots": [
        {
            "StartDate": "2025-08-15",
            "StartTime": "14:30",
            "StopDate": "2025-08-16",
            "StopTime": "09:15"
        }
    ]
}
```
**Purpose**: Schedule advertisement playback for specific time slots.

#### 2. Main Command
```json
{
    "Action": "main",
    "ContentType": "video/mp4",
    "AdUrl": "https://drive.google.com/file/d/xyz789/view",
    "FileName": "main_display.mp4"
}
```
**Purpose**: Set primary/continuous advertisement content.

#### 3. Delete Command
```json
{
    "Action": "Delete",
    "AdFileName": "old_advertisement.mp4"
}
```
**Purpose**: Remove specific advertisement file from device.

#### 4. Reload Command
```json
{
    "Action": "Reload"
}
```
**Purpose**: Request device to reload and report current file inventory.

#### 5. Device Status Command
```json
{
    "Action": "DeviceStatus"
}
```
**Purpose**: Request comprehensive device status report.

### Response Types

#### 1. Scheduled Acknowledgment
```json
{
    "Action": "AcknowledgeScheduled",
    "ContentType": "video/mp4",
    "FileName": "summer_sale_2025.mp4",
    "Status": "Downloaded"
}
```

#### 2. Main Acknowledgment
```json
{
    "Action": "AcknowledgeMain",
    "ContentType": "video/mp4",
    "FileName": "main_display.mp4",
    "Status": "Downloaded"
}
```

#### 3. Delete Acknowledgment
```json
{
    "Action": "AcknowledgeDelete",
    "AdFileName": "old_advertisement.mp4",
    "Status": "Deleted"
}
```

#### 4. Reload Response
```json
{
    "AllFiles": {
        "Main": ["main_display.mp4"],
        "Schedule": ["summer_sale_2025.mp4", "holiday_promo.mp4"]
    }
}
```

#### 5. Device Status Response
```json
{
    "Action": "DeviceStatus",
    "DeviceInfo": {
        "Uptime": "5 days, 12:34:56"
    },
    "CPU": {
        "UsagePercent": 25.5,
        "TemperatureC": 45.0
    },
    "Memory": {
        "TotalMB": 8192,
        "UsedMB": 2048,
        "FreeMB": 6144,
        "UsagePercent": 25.0
    },
    "Storage": [
        {
            "TotalGB": 500,
            "UsedGB": 125.5,
            "FreeGB": 374.5,
            "UsagePercent": 25.1
        }
    ],
    "Network": [
        {
            "Interface": "eth0",
            "IPAddress": "192.168.1.100",
            "MACAddress": "AA:BB:CC:DD:EE:FF",
            "Status": "Connected"
        }
    ],
    "GPU": {
        "TemperatureC": 35.0,
        "MemoryTotalMB": 4096,
        "MemoryUsedMB": 1024
    },
    "USBDevices": [
        {
            "ID": "1234:5678",
            "Name": "USB Storage Device"
        }
    ],
    "Peripherals": {
        "Keyboard": true,
        "Mouse": true,
        "DisplayConnected": true
    }
}
```

### MQTT Service Class Features

#### Connection Management
- **Async Connection**: Non-blocking MQTT broker connection
- **Auto-Reconnection**: Automatic reconnection on disconnection
- **Connection Testing**: Network connectivity validation
- **Timeout Handling**: Connection timeout with fallback

#### Message Handling
- **Command Publishing**: JSON command serialization and publishing
- **Response Processing**: Automatic response parsing and database storage
- **Topic Subscription**: Wildcard subscription for device monitoring
- **Error Handling**: Comprehensive error handling and logging

#### Database Integration
- **Response Storage**: Automatic storage of device responses
- **Status Updates**: Campaign deployment status updates
- **Threading Support**: Thread-safe database operations
- **Transaction Management**: Proper commit/rollback handling

---

## API Endpoints

### Authentication Endpoints

#### POST `/auth/register`
```python
# Request Body
{
    "email": "user@example.com",
    "password": "secure_password"
}

# Response
{
    "access_token": "jwt_token_here",
    "refresh_token": "refresh_token_here",
    "token_type": "bearer"
}
```
**Purpose**: Register new user account with email/password.

#### POST `/auth/login`
```python
# Request Body
{
    "email": "user@example.com",
    "password": "secure_password"
}

# Response
{
    "access_token": "jwt_token_here",
    "refresh_token": "refresh_token_here",
    "token_type": "bearer"
}
```
**Purpose**: Authenticate user and return JWT tokens.

#### POST `/auth/refresh`
```python
# Headers
Authorization: Bearer {refresh_token}

# Response
{
    "access_token": "new_jwt_token",
    "refresh_token": "new_refresh_token",
    "token_type": "bearer"
}
```
**Purpose**: Refresh expired access token using refresh token.

### Device Management Endpoints

#### GET `/devices`
```python
# Headers
Authorization: Bearer {access_token}

# Response
[
    {
        "id": 1,
        "device_id": "DEV001",
        "device_name": "Store Display #1",
        "address": "123 Main St, City",
        "unique_identity": "AA:BB:CC:DD:EE:FF",
        "description": "Main entrance display",
        "owner_id": 1,
        "created_at": "2025-08-19T10:00:00Z",
        "updated_at": "2025-08-19T10:00:00Z"
    }
]
```
**Purpose**: Retrieve all devices owned by authenticated user.

#### POST `/devices`
```python
# Headers
Authorization: Bearer {access_token}

# Request Body
{
    "device_id": "DEV002",
    "device_name": "Store Display #2",
    "address": "456 Oak Ave, City",
    "unique_identity": "FF:EE:DD:CC:BB:AA",
    "description": "Secondary display unit"
}

# Response
{
    "id": 2,
    "device_id": "DEV002",
    "device_name": "Store Display #2",
    "address": "456 Oak Ave, City",
    "unique_identity": "FF:EE:DD:CC:BB:AA",
    "description": "Secondary display unit",
    "owner_id": 1,
    "created_at": "2025-08-19T11:00:00Z",
    "updated_at": "2025-08-19T11:00:00Z"
}
```
**Purpose**: Register new IoT device.

#### PUT `/devices/{device_id}`
```python
# Headers
Authorization: Bearer {access_token}

# Request Body
{
    "device_name": "Updated Display Name",
    "address": "New Address",
    "description": "Updated description"
}
```
**Purpose**: Update device information.

#### DELETE `/devices/{device_id}`
```python
# Headers
Authorization: Bearer {access_token}

# Response
{
    "message": "Device deleted successfully"
}
```
**Purpose**: Remove device from system.

### Advertisement Management Endpoints

#### GET `/advertisements`
```python
# Headers
Authorization: Bearer {access_token}

# Response
[
    {
        "id": 1,
        "title": "Summer Sale 2025",
        "description": "Annual summer sale promotion",
        "category": "promotional",
        "priority": "high",
        "tags": "sale,summer,discount",
        "google_drive_file_id": "1abc123xyz",
        "public_share_link": "https://drive.google.com/file/d/1abc123xyz/view",
        "file_size": 52428800,
        "duration": "00:01:30",
        "resolution": "8K",
        "status": "active",
        "created_at": "2025-08-19T10:00:00Z",
        "updated_at": "2025-08-19T10:00:00Z"
    }
]
```
**Purpose**: Retrieve all advertisements owned by authenticated user.

#### POST `/advertisements/upload`
```python
# Headers
Authorization: Bearer {access_token}
Content-Type: multipart/form-data

# Form Data
file: video_file.mp4
title: "New Advertisement"
description: "Advertisement description"
category: "promotional"
priority: "medium"
tags: "tag1,tag2,tag3"

# Response
{
    "message": "Advertisement uploaded successfully",
    "advertisement": {
        "id": 2,
        "title": "New Advertisement",
        "google_drive_file_id": "1def456ghi",
        "public_share_link": "https://drive.google.com/file/d/1def456ghi/view"
    },
    "public_link": "https://drive.google.com/file/d/1def456ghi/view"
}
```
**Purpose**: Upload advertisement file to Google Drive and create database record.

### Campaign Management Endpoints

#### GET `/campaigns`
```python
# Headers
Authorization: Bearer {access_token}

# Response
[
    {
        "id": 1,
        "name": "Summer Campaign 2025",
        "description": "Q3 promotional campaign",
        "status": "active",
        "start_date": "2025-08-01T00:00:00Z",
        "end_date": "2025-08-31T23:59:59Z",
        "created_at": "2025-08-19T10:00:00Z",
        "updated_at": "2025-08-19T10:00:00Z"
    }
]
```
**Purpose**: Retrieve all marketing campaigns.

#### POST `/campaigns`
```python
# Headers
Authorization: Bearer {access_token}

# Request Body
{
    "name": "Autumn Campaign 2025",
    "description": "Q4 promotional campaign",
    "start_date": "2025-09-01T00:00:00Z",
    "end_date": "2025-11-30T23:59:59Z"
}
```
**Purpose**: Create new marketing campaign.

#### POST `/campaigns/deploy`
```python
# Headers
Authorization: Bearer {access_token}

# Request Body
{
    "campaign_id": 1,
    "device_selection": {
        "device_ids": [1, 2, 3],
        "tag_filters": {"location": "downtown"},
        "include_all": false
    },
    "advertisements": [
        {
            "advertisement_id": 1,
            "play_type": "main",
            "priority": 1
        },
        {
            "advertisement_id": 2,
            "play_type": "scheduled",
            "scheduled_start": "2025-08-20T14:00:00Z",
            "scheduled_end": "2025-08-20T18:00:00Z",
            "priority": 2
        }
    ],
    "force_redeploy": false
}

# Response
{
    "message": "Campaign deployment initiated",
    "deployment_id": "deploy_123",
    "devices_targeted": 3,
    "commands_sent": 3
}
```
**Purpose**: Deploy campaign advertisements to selected devices via MQTT.

### MQTT Command Endpoints

#### POST `/mqtt/devices/{device_id}/command/scheduled`
```python
# Headers
Authorization: Bearer {access_token}

# Request Body
{
    "ContentType": "video/mp4",
    "AdUrl": "https://drive.google.com/file/d/abc123/view",
    "AdName": "promo_video.mp4",
    "BookedSlots": [
        {
            "StartDate": "2025-08-20",
            "StartTime": "14:00",
            "StopDate": "2025-08-20",
            "StopTime": "18:00"
        }
    ]
}
```
**Purpose**: Send scheduled playback command to specific device.

#### POST `/mqtt/devices/{device_id}/command/main`
```python
# Headers
Authorization: Bearer {access_token}

# Request Body
{
    "ContentType": "video/mp4",
    "AdUrl": "https://drive.google.com/file/d/xyz789/view",
    "FileName": "main_content.mp4"
}
```
**Purpose**: Send main content command to specific device.

#### POST `/mqtt/devices/{device_id}/command/status`
```python
# Headers
Authorization: Bearer {access_token}

# Response
{
    "message": "Status command sent to device DEV001",
    "command_sent": true
}
```
**Purpose**: Request device status report.

### Google Drive Integration Endpoints

#### GET `/google/auth/url`
```python
# Headers
Authorization: Bearer {access_token}

# Response
{
    "auth_url": "https://accounts.google.com/oauth/authorize?...",
    "state": "random_state_string"
}
```
**Purpose**: Generate Google OAuth authorization URL.

#### POST `/google/auth/callback`
```python
# Headers
Authorization: Bearer {access_token}

# Request Body
{
    "code": "oauth_authorization_code",
    "state": "random_state_string"
}

# Response
{
    "message": "Google Drive connected successfully",
    "expires_at": "2025-08-19T11:00:00Z"
}
```
**Purpose**: Handle Google OAuth callback and store tokens.

---

## Authentication & Security

### JWT Token Management
- **Access Tokens**: 30-minute expiration (configurable)
- **Refresh Tokens**: 7-day expiration (configurable)
- **Algorithm**: HS256 (configurable)
- **Secret Key**: Environment variable required

### Security Features
- **Password Hashing**: Bcrypt with salt
- **CORS Protection**: Configurable allowed origins
- **Environment Variables**: Sensitive data externalized
- **Token Validation**: Middleware-based authentication
- **OAuth Integration**: Google OAuth 2.0 support

### Security Headers
```python
# CORS Configuration
origins = [
    "http://localhost:5173",  # Vite dev server
    "http://localhost:3000",  # React dev server
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

---

## File Management & Google Drive Integration

### Google Drive API Integration
- **OAuth 2.0**: Secure user authorization
- **File Upload**: Direct file upload to Google Drive
- **Public Sharing**: Automatic public link generation
- **Token Management**: Automatic token refresh
- **Metadata Extraction**: File size, duration, resolution detection

### File Upload Process
1. **Authentication**: Verify user JWT token
2. **Google Auth**: Check valid Google Drive tokens
3. **File Validation**: Validate file type and size
4. **Drive Upload**: Upload file to user's Google Drive
5. **Public Link**: Generate public download link
6. **Database Storage**: Store metadata in advertisements table
7. **Response**: Return advertisement record with links

### Supported File Types
- **Videos**: MP4, AVI, MOV, WebM
- **Images**: JPEG, PNG, GIF, WebP
- **Documents**: PDF
- **Maximum Size**: Configurable (default: 1GB)

---

## Campaign Management

### Campaign Lifecycle
1. **Draft**: Initial creation state
2. **Active**: Currently running campaign
3. **Paused**: Temporarily stopped
4. **Completed**: Successfully finished
5. **Failed**: Deployment or execution errors

### Deployment Process
1. **Device Selection**: By IDs, tags, or all devices
2. **Advertisement Linking**: Associate ads with play types
3. **Command Generation**: Create MQTT commands per device
4. **MQTT Publishing**: Send commands to devices
5. **Status Tracking**: Monitor deployment acknowledgments
6. **Database Updates**: Update campaign device status

### Device Selection Criteria
```python
{
    "device_ids": [1, 2, 3],              # Specific device IDs
    "tag_filters": {                       # Tag-based filtering
        "location": "downtown",
        "type": "display"
    },
    "include_all": false                   # Include all user devices
}
```

### Advertisement Play Types
- **Main**: Continuous/primary content display
- **Scheduled**: Time-based scheduled playback

---

## Device Management

### Device Registration
- **Device ID**: User-defined unique identifier
- **Device Name**: Human-readable name
- **Physical Address**: Device location
- **Unique Identity**: MAC address or serial number
- **Description**: Device purpose and details

### Device Status Monitoring
- **Real-time Status**: CPU, memory, storage, network
- **Hardware Information**: GPU, USB devices, peripherals
- **Uptime Tracking**: Device operational time
- **Response Logging**: Command acknowledgment history

### Device Tags
- **Flexible Metadata**: Custom key-value pairs
- **Filtering Support**: Campaign deployment filtering
- **Bulk Operations**: Tag-based device selection
- **Dynamic Updates**: Runtime tag modification

---

## Testing & Monitoring

### Test Scripts

#### 1. MQTT Connectivity Test (`test_mqtt.py`)
- **Purpose**: Validate MQTT broker connectivity and message flow
- **Features**:
  - Connection testing to HiveMQ broker
  - Topic subscription verification
  - Message publishing and receiving
  - Error handling validation

#### 2. Device Simulation (`test_device_simulation.py`)
- **Purpose**: Simulate IoT device responses for testing
- **Features**:
  - Command listening on device topics
  - Automatic response generation
  - Status update simulation
  - Acknowledgment testing

#### 3. API Testing (`test_api.py`)
- **Purpose**: Comprehensive API endpoint testing
- **Features**:
  - Authentication flow testing
  - CRUD operation validation
  - Error response verification
  - Performance testing

### Monitoring Tools

#### 1. Campaign Status Checker (`check_campaign_status.py`)
- **Purpose**: Monitor campaign deployment status
- **Features**:
  - Database status queries
  - Deployment progress tracking
  - Device response monitoring
  - Status report generation

#### 2. Database Cleanup (`cleanup_database.py`)
- **Purpose**: Database maintenance and cleanup
- **Features**:
  - Orphaned record removal
  - Data migration support
  - Testing data cleanup
  - Performance optimization

### Logging Configuration
```python
import logging

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

# MQTT logging
mqtt_logger = logging.getLogger("mqtt")
mqtt_logger.setLevel(logging.DEBUG)

# Database logging
db_logger = logging.getLogger("sqlalchemy")
db_logger.setLevel(logging.WARNING)
```

---

## Deployment & Configuration

### Environment Variables
```bash
# Database Configuration
POSTGRES_URI=postgresql+asyncpg://user:pass@host:5432/db

# JWT Configuration
SECRET_KEY=your-secret-key-here
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30
REFRESH_TOKEN_EXPIRE_DAYS=7

# Google OAuth Configuration
GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=your-client-secret
GOOGLE_REDIRECT_URI=http://localhost:5173/auth/google/callback

# MQTT Configuration
MQTT_BROKER=broker.hivemq.com
MQTT_PORT=1883
MQTT_KEEPALIVE=60
MQTT_CLIENT_ID=catiline_api_custom

# Server Configuration
API_HOST=0.0.0.0
API_PORT=8000
DEBUG=false

# CORS Configuration
ALLOWED_ORIGINS=http://localhost:5173,http://localhost:3000
```

### Production Deployment
1. **Environment Setup**: Configure all environment variables
2. **Database Migration**: Run SQLAlchemy table creation
3. **MQTT Configuration**: Verify broker connectivity
4. **Google OAuth Setup**: Configure OAuth credentials
5. **SSL/TLS**: Configure HTTPS for production
6. **Process Management**: Use supervisor or systemd
7. **Load Balancing**: Configure reverse proxy (Nginx)
8. **Monitoring**: Setup application monitoring

### Development Setup
```bash
# Install dependencies
uv install

# Copy environment file
cp .env.example .env

# Edit configuration
nano .env

# Run development server
python run_server.py
```

---

## Error Handling & Logging

### Error Categories
1. **Authentication Errors**: Invalid tokens, expired sessions
2. **Database Errors**: Connection issues, constraint violations
3. **MQTT Errors**: Broker connectivity, message delivery
4. **Google Drive Errors**: API limits, authentication issues
5. **Validation Errors**: Invalid request data, missing fields

### Error Response Format
```python
{
    "detail": "Descriptive error message",
    "error_code": "SPECIFIC_ERROR_CODE",
    "timestamp": "2025-08-19T10:00:00Z",
    "request_id": "req_123456"
}
```

### Logging Strategy
- **Structured Logging**: JSON-formatted log entries
- **Log Levels**: DEBUG, INFO, WARNING, ERROR, CRITICAL
- **Component Separation**: Different loggers for different modules
- **Performance Logging**: Request timing and database query metrics
- **Security Logging**: Authentication attempts and failures

---

## Development Guidelines

### Code Organization
- **Separation of Concerns**: Clear module responsibilities
- **Type Hints**: Comprehensive type annotations
- **Async/Await**: Proper async programming patterns
- **Error Handling**: Comprehensive exception handling
- **Documentation**: Inline comments and docstrings

### Database Best Practices
- **Async Operations**: Use async SQLAlchemy throughout
- **Connection Pooling**: Proper connection pool configuration
- **Transaction Management**: Explicit commit/rollback handling
- **Migration Strategy**: Versioned database migrations
- **Performance Optimization**: Query optimization and indexing

### MQTT Best Practices
- **Connection Management**: Proper connection lifecycle
- **Message QoS**: Appropriate QoS levels for reliability
- **Topic Design**: Hierarchical topic structure
- **Error Recovery**: Automatic reconnection and retry logic
- **Message Validation**: Comprehensive message format validation

### Security Best Practices
- **Input Validation**: Comprehensive request validation
- **SQL Injection Prevention**: Parameterized queries only
- **XSS Prevention**: Proper data sanitization
- **CSRF Protection**: Token-based CSRF protection
- **Rate Limiting**: API rate limiting implementation

### Testing Strategy
- **Unit Tests**: Individual component testing
- **Integration Tests**: End-to-end workflow testing
- **Load Testing**: Performance and scalability testing
- **Security Testing**: Vulnerability assessment
- **Mock Testing**: External service mocking

---

## Troubleshooting Guide

### Common Issues

#### 1. MQTT Connection Failures
**Symptoms**: Devices not receiving commands
**Solutions**:
- Verify broker connectivity: `telnet broker.hivemq.com 1883`
- Check firewall settings
- Validate MQTT credentials
- Review broker logs

#### 2. Database Connection Issues
**Symptoms**: 500 errors on API calls
**Solutions**:
- Verify POSTGRES_URI format
- Check database server status
- Validate connection pool settings
- Review database logs

#### 3. Google Drive API Errors
**Symptoms**: File upload failures
**Solutions**:
- Verify OAuth credentials
- Check API quotas and limits
- Validate token expiration
- Review Google Cloud Console logs

#### 4. Authentication Problems
**Symptoms**: 401 Unauthorized errors
**Solutions**:
- Verify JWT secret key
- Check token expiration
- Validate token format
- Review authentication middleware

### Debugging Commands
```bash
# Test MQTT connectivity
python test_mqtt.py

# Check database status
python check_campaign_status.py

# Test device simulation
python test_device_simulation.py

# Cleanup database
python cleanup_database.py

# Run API tests
python test_api.py
```

---

## Future Enhancements

### Planned Features
1. **Device Clustering**: Group devices for bulk operations
2. **Advanced Analytics**: Campaign performance metrics
3. **WebSocket Support**: Real-time status updates
4. **Webhook Integration**: External system notifications
5. **Content Scheduling**: Advanced scheduling algorithms
6. **Device Health Monitoring**: Predictive maintenance
7. **Multi-tenant Support**: Multiple organization support
8. **API Versioning**: Backward compatibility management

### Scalability Considerations
1. **Database Sharding**: Horizontal database scaling
2. **MQTT Clustering**: Multiple MQTT broker instances
3. **Caching Layer**: Redis for performance optimization
4. **Message Queuing**: Async task processing
5. **Load Balancing**: Multiple API server instances
6. **CDN Integration**: Content delivery optimization

---

## Conclusion

This documentation provides a comprehensive overview of the Catiline IoT Device Management System backend. The system is designed for scalability, reliability, and ease of maintenance. For IoT engineers, understanding the MQTT communication patterns, device management workflows, and campaign deployment processes is crucial for effective system operation and troubleshooting.

For additional support or questions, please refer to the codebase comments, test files, and individual module documentation.