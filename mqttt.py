#!/usr/bin/env python3
"""
Catiline IoT Device Management System - Raspberry Pi Client
===========================================================

This module implements the device-side functionality for the Catiline IoT 
Device Management System. It handles MQTT communication, file downloads,
media playback scheduling, and system monitoring.

Requirements:
- Python 3.8+
- paho-mqtt
- requests
- psutil
- schedule
- python-vlc (for media playback)
- RPi.GPIO (for Raspberry Pi hardware)

Installation:
pip install paho-mqtt requests psutil schedule python-vlc RPi.GPIO

Author: Catiline IoT Team
Version: 1.0.0
"""

import json
import os
import time
import logging
import threading
import schedule
import requests
import psutil
import vlc
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from pathlib import Path
import hashlib
import subprocess
import uuid

try:
    import paho.mqtt.client as mqtt
except ImportError:
    print("Error: paho-mqtt not installed. Run: pip install paho-mqtt")
    exit(1)

try:
    import RPi.GPIO as GPIO
except ImportError:
    print("Warning: RPi.GPIO not available. LED status indicators disabled.")
    GPIO = None

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('/home/vcs/Downloads/test_catiline_device.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class CatilineIoTDevice:
    """
    Main IoT Device class for Catiline system integration.
    
    Handles MQTT communication, file management, media playback,
    and system monitoring for Raspberry Pi devices.
    """
    
    def __init__(self, device_id: str, config_file: str = "device_config.json"):
        """
        Initialize the IoT device.
        
        Args:
            device_id (str): Unique device identifier
            config_file (str): Path to device configuration file
        """
        self.device_id = device_id
        self.config = self._load_config(config_file)
        
        # Device information
        self.unique_identity = self._get_mac_address()
        self.device_name = self.config.get('device_name', f'{device_id}')
        
        # File management
        self.storage_path = Path(self.config.get('storage_path', '/home/vcs/Desktop/catiline_media'))
        self.storage_path.mkdir(parents=True, exist_ok=True)
        
        # MQTT configuration
        self.mqtt_broker = self.config.get('mqtt_broker', 'broker.hivemq.com')
        self.mqtt_port = self.config.get('mqtt_port', 1883)
        self.mqtt_keepalive = self.config.get('mqtt_keepalive', 60)
        
        # Topics
        self.command_topic = f"catiline/devices/{self.device_id}/command"
        self.response_topic = f"catiline/devices/{self.device_id}/response"
        self.status_topic = f"catiline/devices/{self.device_id}/status"
        
        # Media player
        self.vlc_instance = vlc.Instance()
        self.media_player = self.vlc_instance.media_player_new()
        self.current_media = None
        
        # Scheduling
        self.scheduled_media = {}  # {slot_id: media_info}
        self.main_media = None
        
        # Status tracking
        self.last_heartbeat = time.time()
        self.is_playing = False
        self.current_file = None
        
        # GPIO setup for status LEDs (if available)
        self._setup_gpio()
        
        # MQTT client
        self.mqtt_client = None
        self.mqtt_connected = False
        
        # Download tracking
        self.download_progress = {}
        
        logger.info(f"Device {self.device_id} initialized with MAC: {self.unique_identity}")
    
    def _load_config(self, config_file: str) -> Dict[str, Any]:
        """Load device configuration from JSON file."""
        try:
            with open(config_file, 'r') as f:
                return json.load(f)
        except FileNotFoundError:
            logger.warning(f"Config file {config_file} not found. Using defaults.")
            return {}
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in config file: {e}")
            return {}
    
    def _get_mac_address(self) -> str:
        """Get the MAC address of the primary network interface."""
        try:
            # Get MAC address from eth0 or wlan0
            interfaces = ['eth0', 'wlan0']
            for interface in interfaces:
                try:
                    with open(f'/sys/class/net/{interface}/address', 'r') as f:
                        return f.read().strip().upper()
                except FileNotFoundError:
                    continue
            
            # Fallback to uuid-based MAC
            mac = ':'.join(['{:02x}'.format((uuid.getnode() >> elements) & 0xff) 
                           for elements in range(0,2*6,2)][::-1])
            return mac.upper()
        except Exception as e:
            logger.error(f"Error getting MAC address: {e}")
            return "00:00:00:00:00:00"
    
    def _setup_gpio(self):
        """Setup GPIO pins for status LEDs."""
        if GPIO is None:
            return
            
        try:
            GPIO.setmode(GPIO.BCM)
            GPIO.setwarnings(False)
            
            # Status LED pins
            self.status_led_pin = self.config.get('status_led_pin', 18)
            self.error_led_pin = self.config.get('error_led_pin', 19)
            
            GPIO.setup(self.status_led_pin, GPIO.OUT)
            GPIO.setup(self.error_led_pin, GPIO.OUT)
            
            # Initial state - status ON, error OFF
            GPIO.output(self.status_led_pin, GPIO.HIGH)
            GPIO.output(self.error_led_pin, GPIO.LOW)
            
            logger.info("GPIO setup completed for status LEDs")
        except Exception as e:
            logger.error(f"GPIO setup failed: {e}")
    
    def _set_status_led(self, status: bool):
        """Control status LED."""
        if GPIO is None:
            return
        try:
            GPIO.output(self.status_led_pin, GPIO.HIGH if status else GPIO.LOW)
        except:
            pass
    
    def _set_error_led(self, error: bool):
        """Control error LED."""
        if GPIO is None:
            return
        try:
            GPIO.output(self.error_led_pin, GPIO.HIGH if error else GPIO.LOW)
        except:
            pass
    
    def setup_mqtt(self):
        """Initialize and configure MQTT client."""
        try:
            client_id = f"catiline_device_{self.device_id}_{int(time.time())}"
            self.mqtt_client = mqtt.Client(client_id=client_id)
            
            # Set callbacks
            self.mqtt_client.on_connect = self._on_mqtt_connect
            self.mqtt_client.on_disconnect = self._on_mqtt_disconnect
            self.mqtt_client.on_message = self._on_mqtt_message
            
            # Connect to broker
            logger.info(f"Connecting to MQTT broker: {self.mqtt_broker}:{self.mqtt_port}")
            self.mqtt_client.connect(self.mqtt_broker, self.mqtt_port, self.mqtt_keepalive)
            
            # Start MQTT loop in background
            self.mqtt_client.loop_start()
            
            return True
        except Exception as e:
            logger.error(f"MQTT setup failed: {e}")
            self._set_error_led(True)
            return False
    
    def _on_mqtt_connect(self, client, userdata, flags, rc):
        """Handle MQTT connection event."""
        if rc == 0:
            self.mqtt_connected = True
            logger.info(f"Connected to MQTT broker with result code {rc}")
            
            # Subscribe to command topic
            client.subscribe(self.command_topic, qos=1)
            logger.info(f"Subscribed to topic: {self.command_topic}")
            
            # Send device online status
            self._send_status_update("online")
            self._set_status_led(True)
            self._set_error_led(False)
            
        else:
            self.mqtt_connected = False
            logger.error(f"Failed to connect to MQTT broker with result code {rc}")
            self._set_error_led(True)
    
    def _on_mqtt_disconnect(self, client, userdata, rc):
        """Handle MQTT disconnection event."""
        self.mqtt_connected = False
        logger.warning(f"Disconnected from MQTT broker with result code {rc}")
        self._set_status_led(False)
        
        if rc != 0:
            logger.info("Attempting to reconnect...")
            self._set_error_led(True)
    
    def _on_mqtt_message(self, client, userdata, msg):
        """Handle incoming MQTT messages."""
        try:
            topic = msg.topic
            payload = msg.payload.decode('utf-8')
            logger.info(f"Received message on topic {topic}: {payload}")
            
            # Parse JSON command
            try:
                command = json.loads(payload)
            except json.JSONDecodeError as e:
                logger.error(f"Invalid JSON command: {e}")
                self._send_error_response("Invalid JSON format")
                return
            
            # Process command based on action type
            action = command.get('Action', '').lower()
            
            if action == 'scheduled':
                self._handle_scheduled_command(command)
            elif action == 'main':
                self._handle_main_command(command)
            elif action == 'delete':
                self._handle_delete_command(command)
            elif action == 'reload':
                self._handle_reload_command(command)
            elif action == 'devicestatus':
                self._handle_status_command(command)
            else:
                logger.warning(f"Unknown command action: {action}")
                self._send_error_response(f"Unknown action: {action}")
                
        except Exception as e:
            logger.error(f"Error processing MQTT message: {e}")
            self._send_error_response(f"Message processing error: {str(e)}")
    
    def _handle_scheduled_command(self, command: Dict[str, Any]):
        """Handle scheduled advertisement command."""
        try:
            ad_url = command.get('AdUrl')
            ad_name = command.get('AdName')
            content_type = command.get('ContentType')
            booked_slots = command.get('BookedSlots', [])
            
            if not all([ad_url, ad_name, booked_slots]):
                self._send_error_response("Missing required fields for scheduled command")
                return
            
            # Download the file
            file_path = self._download_file(ad_url, ad_name)
            if not file_path:
                self._send_error_response(f"Failed to download file: {ad_name}")
                return
            
            # Schedule the media playback
            for slot in booked_slots:
                slot_id = self._generate_slot_id(slot)
                self.scheduled_media[slot_id] = {
                    'file_path': file_path,
                    'start_date': slot.get('StartDate'),
                    'start_time': slot.get('StartTime'),
                    'stop_date': slot.get('StopDate'),
                    'stop_time': slot.get('StopTime'),
                    'content_type': content_type
                }
                
                # Schedule the playback
                self._schedule_media_playback(slot_id)
            
            # Send acknowledgment
            response = {
                "Action": "AcknowledgeScheduled",
                "ContentType": content_type,
                "FileName": ad_name,
                "Status": "Downloaded"
            }
            self._send_response(response)
            
        except Exception as e:
            logger.error(f"Error handling scheduled command: {e}")
            self._send_error_response(f"Scheduled command error: {str(e)}")
    
    def _handle_main_command(self, command: Dict[str, Any]):
        """Handle main advertisement command."""
        try:
            ad_url = command.get('AdUrl')
            file_name = command.get('FileName')
            content_type = command.get('ContentType')
            
            if not all([ad_url, file_name]):
                self._send_error_response("Missing required fields for main command")
                return
            
            # Download the file
            file_path = self._download_file(ad_url, file_name)
            if not file_path:
                self._send_error_response(f"Failed to download file: {file_name}")
                return
            
            # Set as main media
            self.main_media = {
                'file_path': file_path,
                'content_type': content_type,
                'file_name': file_name
            }
            
            # Start playing main media if no scheduled content is active
            if not self._is_scheduled_active():
                self._play_media(file_path)
            
            # Send acknowledgment
            response = {
                "Action": "AcknowledgeMain",
                "ContentType": content_type,
                "FileName": file_name,
                "Status": "Downloaded"
            }
            self._send_response(response)
            
        except Exception as e:
            logger.error(f"Error handling main command: {e}")
            self._send_error_response(f"Main command error: {str(e)}")
    
    def _handle_delete_command(self, command: Dict[str, Any]):
        """Handle delete advertisement command."""
        try:
            ad_file_name = command.get('AdFileName')
            
            if not ad_file_name:
                self._send_error_response("Missing AdFileName for delete command")
                return
            
            # Find and delete the file
            file_path = self.storage_path / ad_file_name
            status = "Not Found"
            
            if file_path.exists():
                file_path.unlink()
                status = "Deleted"
                logger.info(f"Deleted file: {file_path}")
                
                # Stop playing if this was the current file
                if self.current_file == str(file_path):
                    self._stop_media()
                    # Resume main media if available
                    if self.main_media:
                        self._play_media(self.main_media['file_path'])
            
            # Remove from scheduled media if present
            for slot_id in list(self.scheduled_media.keys()):
                if self.scheduled_media[slot_id]['file_path'] == str(file_path):
                    del self.scheduled_media[slot_id]
            
            # Send acknowledgment
            response = {
                "Action": "AcknowledgeDelete",
                "AdFileName": ad_file_name,
                "Status": status
            }
            self._send_response(response)
            
        except Exception as e:
            logger.error(f"Error handling delete command: {e}")
            self._send_error_response(f"Delete command error: {str(e)}")
    
    def _handle_reload_command(self, command: Dict[str, Any]):
        """Handle reload command - report current file inventory."""
        try:
            main_files = []
            scheduled_files = []
            
            # Get main media file
            if self.main_media:
                main_files.append(Path(self.main_media['file_path']).name)
            
            # Get scheduled media files
            for slot_data in self.scheduled_media.values():
                file_name = Path(slot_data['file_path']).name
                if file_name not in scheduled_files:
                    scheduled_files.append(file_name)
            
            # Send file inventory response
            response = {
                "AllFiles": {
                    "Main": main_files,
                    "Schedule": scheduled_files
                }
            }
            self._send_response(response)
            
        except Exception as e:
            logger.error(f"Error handling reload command: {e}")
            self._send_error_response(f"Reload command error: {str(e)}")
    
    def _handle_status_command(self, command: Dict[str, Any]):
        """Handle device status command."""
        try:
            status_data = self._get_device_status()
            response = {
                "Action": "DeviceStatus",
                **status_data
            }
            self._send_response(response)
            
        except Exception as e:
            logger.error(f"Error handling status command: {e}")
            self._send_error_response(f"Status command error: {str(e)}")
    
    def _download_file(self, url: str, filename: str) -> Optional[str]:
        """
        Download file from Google Drive URL.
        
        Args:
            url (str): Google Drive share URL
            filename (str): Local filename to save as
            
        Returns:
            Optional[str]: Local file path if successful, None otherwise
        """
        try:
            # Convert Google Drive share URL to direct download URL
            if 'drive.google.com' in url:
                file_id = self._extract_drive_file_id(url)
                if file_id:
                    download_url = f"https://drive.google.com/uc?export=download&id={file_id}"
                else:
                    download_url = url
            else:
                download_url = url
            
            local_path = self.storage_path / filename
            
            logger.info(f"Downloading {filename} from {download_url}")
            
            # Download with progress tracking
            response = requests.get(download_url, stream=True, timeout=30)
            response.raise_for_status()
            
            total_size = int(response.headers.get('content-length', 0))
            downloaded_size = 0
            
            with open(local_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
                        downloaded_size += len(chunk)
                        
                        # Update progress every 1MB
                        if downloaded_size % (1024 * 1024) == 0:
                            progress = (downloaded_size / total_size * 100) if total_size > 0 else 0
                            logger.info(f"Download progress for {filename}: {progress:.1f}%")
            
            logger.info(f"Successfully downloaded {filename} ({downloaded_size} bytes)")
            return str(local_path)
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Download failed for {filename}: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error downloading {filename}: {e}")
            return None
    
    def _extract_drive_file_id(self, url: str) -> Optional[str]:
        """Extract file ID from Google Drive URL."""
        try:
            if '/file/d/' in url:
                return url.split('/file/d/')[1].split('/')[0]
            elif 'id=' in url:
                return url.split('id=')[1].split('&')[0]
            return None
        except:
            return None
    
    def _generate_slot_id(self, slot: Dict[str, str]) -> str:
        """Generate unique slot ID from slot data."""
        slot_str = f"{slot.get('StartDate')}_{slot.get('StartTime')}_{slot.get('StopDate')}_{slot.get('StopTime')}"
        return hashlib.md5(slot_str.encode()).hexdigest()
    
    def _schedule_media_playback(self, slot_id: str):
        """Schedule media playback for a specific slot."""
        try:
            slot_data = self.scheduled_media[slot_id]
            start_datetime = self._parse_datetime(
                slot_data['start_date'], 
                slot_data['start_time']
            )
            stop_datetime = self._parse_datetime(
                slot_data['stop_date'], 
                slot_data['stop_time']
            )
            
            # Schedule start
            schedule.every().day.at(start_datetime.strftime("%H:%M")).do(
                self._start_scheduled_playback, slot_id
            ).tag(f"start_{slot_id}")
            
            # Schedule stop
            schedule.every().day.at(stop_datetime.strftime("%H:%M")).do(
                self._stop_scheduled_playback, slot_id
            ).tag(f"stop_{slot_id}")
            
            logger.info(f"Scheduled playback for slot {slot_id}: {start_datetime} - {stop_datetime}")
            
        except Exception as e:
            logger.error(f"Error scheduling playback for slot {slot_id}: {e}")
    
    def _parse_datetime(self, date_str: str, time_str: str) -> datetime:
        """Parse date and time strings into datetime object."""
        try:
            date_part = datetime.strptime(date_str, "%Y-%m-%d").date()
            time_part = datetime.strptime(time_str, "%H:%M").time()
            return datetime.combine(date_part, time_part)
        except ValueError as e:
            logger.error(f"Error parsing datetime '{date_str} {time_str}': {e}")
            raise
    
    def _start_scheduled_playback(self, slot_id: str):
        """Start scheduled media playback."""
        try:
            if slot_id not in self.scheduled_media:
                logger.warning(f"Slot {slot_id} not found for scheduled playback")
                return
            
            slot_data = self.scheduled_media[slot_id]
            file_path = slot_data['file_path']
            
            logger.info(f"Starting scheduled playback: {file_path}")
            self._play_media(file_path)
            
        except Exception as e:
            logger.error(f"Error starting scheduled playback for slot {slot_id}: {e}")
    
    def _stop_scheduled_playback(self, slot_id: str):
        """Stop scheduled media playback and resume main content."""
        try:
            logger.info(f"Stopping scheduled playback for slot {slot_id}")
            
            # Stop current media
            self._stop_media()
            
            # Resume main media if available
            if self.main_media and not self._is_scheduled_active():
                self._play_media(self.main_media['file_path'])
            
        except Exception as e:
            logger.error(f"Error stopping scheduled playback for slot {slot_id}: {e}")
    
    def _is_scheduled_active(self) -> bool:
        """Check if any scheduled content should be playing now."""
        now = datetime.now()
        
        for slot_data in self.scheduled_media.values():
            start_dt = self._parse_datetime(slot_data['start_date'], slot_data['start_time'])
            stop_dt = self._parse_datetime(slot_data['stop_date'], slot_data['stop_time'])
            
            if start_dt <= now <= stop_dt:
                return True
        
        return False
    
    def _play_media(self, file_path: str):
        """Play media file using VLC."""
        try:
            if not os.path.exists(file_path):
                logger.error(f"Media file not found: {file_path}")
                return False
            
            # Stop current media
            self._stop_media()
            
            # Create and play new media
            media = self.vlc_instance.media_new(file_path)
            self.media_player.set_media(media)
            self.media_player.play()
            
            self.current_media = media
            self.current_file = file_path
            self.is_playing = True
            
            # Set loop for continuous playback
            self.media_player.set_playback_mode(vlc.PlaybackMode.loop)
            
            logger.info(f"Started playing: {file_path}")
            return True
            
        except Exception as e:
            logger.error(f"Error playing media {file_path}: {e}")
            return False
    
    def _stop_media(self):
        """Stop current media playback."""
        try:
            if self.media_player.is_playing():
                self.media_player.stop()
            
            self.is_playing = False
            self.current_file = None
            logger.info("Stopped media playback")
            
        except Exception as e:
            logger.error(f"Error stopping media: {e}")
    
    def _get_device_status(self) -> Dict[str, Any]:
        """Get comprehensive device status information."""
        try:
            # System uptime
            uptime_seconds = time.time() - psutil.boot_time()
            uptime_str = str(timedelta(seconds=int(uptime_seconds)))
            
            # CPU information
            cpu_usage = psutil.cpu_percent(interval=1)
            try:
                cpu_temp = self._get_cpu_temperature()
            except:
                cpu_temp = 0.0
            
            # Memory information
            memory = psutil.virtual_memory()
            
            # Storage information
            storage_info = []
            for partition in psutil.disk_partitions():
                try:
                    usage = psutil.disk_usage(partition.mountpoint)
                    storage_info.append({
                        "TotalGB": round(usage.total / (1024**3), 2),
                        "UsedGB": round(usage.used / (1024**3), 2),
                        "FreeGB": round(usage.free / (1024**3), 2),
                        "UsagePercent": round((usage.used / usage.total) * 100, 1)
                    })
                except:
                    continue
            
            # Network information
            network_info = []
            for interface_name, addresses in psutil.net_if_addrs().items():
                for addr in addresses:
                    if addr.family == 2:  # IPv4
                        network_info.append({
                            "Interface": interface_name,
                            "IPAddress": addr.address,
                            "MACAddress": self.unique_identity,
                            "Status": "Connected" if interface_name in psutil.net_if_stats() else "Disconnected"
                        })
                        break
            
            # GPU information (if available)
            gpu_info = {
                "TemperatureC": 0.0,
                "MemoryTotalMB": 0,
                "MemoryUsedMB": 0
            }
            
            # USB devices
            usb_devices = self._get_usb_devices()
            
            # Peripherals
            peripherals = {
                "Keyboard": self._check_peripheral("keyboard"),
                "Mouse": self._check_peripheral("mouse"),
                "DisplayConnected": self._check_display_connected()
            }
            
            return {
                "DeviceInfo": {
                    "Uptime": uptime_str,
                    "DeviceID": self.device_id,
                    "MACAddress": self.unique_identity
                },
                "CPU": {
                    "UsagePercent": cpu_usage,
                    "TemperatureC": cpu_temp
                },
                "Memory": {
                    "TotalMB": round(memory.total / (1024**2)),
                    "UsedMB": round(memory.used / (1024**2)),
                    "FreeMB": round(memory.available / (1024**2)),
                    "UsagePercent": memory.percent
                },
                "Storage": storage_info,
                "Network": network_info,
                "GPU": gpu_info,
                "USBDevices": usb_devices,
                "Peripherals": peripherals,
                "MediaStatus": {
                    "IsPlaying": self.is_playing,
                    "CurrentFile": Path(self.current_file).name if self.current_file else None,
                    "MainMediaLoaded": self.main_media is not None,
                    "ScheduledSlotsActive": len(self.scheduled_media)
                }
            }
            
        except Exception as e:
            logger.error(f"Error getting device status: {e}")
            return {"Error": str(e)}
    
    def _get_cpu_temperature(self) -> float:
        """Get CPU temperature on Raspberry Pi."""
        try:
            with open('/sys/class/thermal/thermal_zone0/temp', 'r') as f:
                temp = int(f.read()) / 1000.0
                return temp
        except:
            # Try alternative method
            try:
                result = subprocess.run(['vcgencmd', 'measure_temp'], 
                                      capture_output=True, text=True)
                if result.returncode == 0:
                    temp_str = result.stdout.strip().replace('temp=', '').replace("'C", '')
                    return float(temp_str)
            except:
                pass
            return 0.0
    
    def _get_usb_devices(self) -> List[Dict[str, str]]:
        """Get list of connected USB devices."""
        usb_devices = []
        try:
            result = subprocess.run(['lsusb'], capture_output=True, text=True)
            if result.returncode == 0:
                for line in result.stdout.strip().split('\n'):
                    if 'ID' in line:
                        parts = line.split()
                        if len(parts) >= 6:
                            device_id = parts[5]
                            device_name = ' '.join(parts[6:]) if len(parts) > 6 else "Unknown Device"
                            usb_devices.append({
                                "ID": device_id,
                                "Name": device_name
                            })
        except:
            pass
        return usb_devices
    
    def _check_peripheral(self, peripheral_type: str) -> bool:
        """Check if specific peripheral is connected."""
        try:
            if peripheral_type == "keyboard":
                return os.path.exists('/dev/input/by-path') and \
                       any('kbd' in f for f in os.listdir('/dev/input/by-path'))
            elif peripheral_type == "mouse":
                return os.path.exists('/dev/input/by-path') and \
                       any('mouse' in f for f in os.listdir('/dev/input/by-path'))
            return False
        except:
            return False
    
    def _check_display_connected(self) -> bool:
        """Check if display is connected."""
        try:
            result = subprocess.run(['tvservice', '-s'], capture_output=True, text=True)
            return 'HDMI' in result.stdout or 'DVI' in result.stdout
        except:
            # Fallback method
            try:
                return os.path.exists('/sys/class/drm/card0')
            except:
                return False
    
    def _send_response(self, response_data: Dict[str, Any]):
        """Send response message to server via MQTT."""
        try:
            if not self.mqtt_connected:
                logger.error("Cannot send response: MQTT not connected")
                return False
            
            response_json = json.dumps(response_data)
            result = self.mqtt_client.publish(
                self.response_topic, 
                response_json, 
                qos=1
            )
            
            if result.rc == mqtt.MQTT_ERR_SUCCESS:
                logger.info(f"Response sent: {response_json}")
                return True
            else:
                logger.error(f"Failed to send response: {result.rc}")
                return False
                
        except Exception as e:
            logger.error(f"Error sending response: {e}")
            return False
    
    def _send_error_response(self, error_message: str):
        """Send error response to server."""
        error_response = {
            "Action": "Error",
            "Message": error_message,
            "Timestamp": datetime.now().isoformat(),
            "DeviceID": self.device_id
        }
        self._send_response(error_response)
    
    def _send_status_update(self, status: str):
        """Send status update to server."""
        try:
            status_data = {
                "DeviceID": self.device_id,
                "Status": status,
                "Timestamp": datetime.now().isoformat(),
                "IsPlaying": self.is_playing,
                "CurrentFile": Path(self.current_file).name if self.current_file else None
            }
            
            status_json = json.dumps(status_data)
            result = self.mqtt_client.publish(
                self.status_topic, 
                status_json, 
                qos=1
            )
            
            if result.rc == mqtt.MQTT_ERR_SUCCESS:
                logger.debug(f"Status update sent: {status}")
            else:
                logger.error(f"Failed to send status update: {result.rc}")
                
        except Exception as e:
            logger.error(f"Error sending status update: {e}")
    
    def _heartbeat_loop(self):
        """Send periodic heartbeat messages."""
        while True:
            try:
                if self.mqtt_connected:
                    self._send_status_update("heartbeat")
                    self.last_heartbeat = time.time()
                
                time.sleep(30)  # Heartbeat every 30 seconds
                
            except Exception as e:
                logger.error(f"Error in heartbeat loop: {e}")
                time.sleep(5)
    
    def _schedule_loop(self):
        """Run scheduled tasks loop."""
        while True:
            try:
                schedule.run_pending()
                time.sleep(1)
            except Exception as e:
                logger.error(f"Error in schedule loop: {e}")
                time.sleep(5)
    
    def _media_monitor_loop(self):
        """Monitor media playback and handle completion."""
        while True:
            try:
                if self.is_playing and self.media_player:
                    state = self.media_player.get_state()
                    
                    # Handle media completion
                    if state == vlc.State.Ended:
                        logger.info("Media playback ended")
                        
                        # If scheduled content ended, resume main content
                        if not self._is_scheduled_active() and self.main_media:
                            self._play_media(self.main_media['file_path'])
                        else:
                            self.is_playing = False
                    
                    # Handle media errors
                    elif state == vlc.State.Error:
                        logger.error("Media playback error detected")
                        self.is_playing = False
                        self._set_error_led(True)
                
                time.sleep(2)
                
            except Exception as e:
                logger.error(f"Error in media monitor loop: {e}")
                time.sleep(5)
    
    def _cleanup_old_files(self):
        """Clean up old media files to manage storage."""
        try:
            max_storage_gb = self.config.get('max_storage_gb', 10)
            
            # Get current storage usage
            storage_usage = psutil.disk_usage(str(self.storage_path))
            used_gb = storage_usage.used / (1024**3)
            
            if used_gb > max_storage_gb:
                logger.info("Storage limit exceeded, cleaning up old files")
                
                # Get all files sorted by modification time
                files = []
                for file_path in self.storage_path.iterdir():
                    if file_path.is_file():
                        files.append((file_path.stat().st_mtime, file_path))
                
                files.sort()  # Oldest first
                
                # Delete oldest files until under limit
                for mtime, file_path in files:
                    if used_gb <= max_storage_gb * 0.8:  # Keep 20% buffer
                        break
                    
                    # Don't delete currently playing file
                    if str(file_path) == self.current_file:
                        continue
                    
                    # Don't delete main media
                    if self.main_media and str(file_path) == self.main_media['file_path']:
                        continue
                    
                    # Don't delete scheduled media files
                    if any(str(file_path) == slot['file_path'] 
                           for slot in self.scheduled_media.values()):
                        continue
                    
                    try:
                        file_size = file_path.stat().st_size / (1024**3)
                        file_path.unlink()
                        used_gb -= file_size
                        logger.info(f"Deleted old file: {file_path}")
                    except Exception as e:
                        logger.error(f"Error deleting file {file_path}: {e}")
                        
        except Exception as e:
            logger.error(f"Error in cleanup_old_files: {e}")
    
    def _system_health_check(self):
        """Perform system health checks."""
        try:
            # Check disk space
            storage_usage = psutil.disk_usage('/')
            free_percent = (storage_usage.free / storage_usage.total) * 100
            
            if free_percent < 10:
                logger.warning(f"Low disk space: {free_percent:.1f}% free")
                self._cleanup_old_files()
            
            # Check memory usage
            memory = psutil.virtual_memory()
            if memory.percent > 90:
                logger.warning(f"High memory usage: {memory.percent}%")
            
            # Check CPU temperature
            cpu_temp = self._get_cpu_temperature()
            if cpu_temp > 80:
                logger.warning(f"High CPU temperature: {cpu_temp}°C")
            
            # Check MQTT connection
            if not self.mqtt_connected:
                logger.warning("MQTT connection lost, attempting reconnection")
                self.setup_mqtt()
            
        except Exception as e:
            logger.error(f"Error in system health check: {e}")
    
    def start_background_services(self):
        """Start all background service threads."""
        try:
            # Heartbeat thread
            heartbeat_thread = threading.Thread(
                target=self._heartbeat_loop, 
                daemon=True, 
                name="HeartbeatThread"
            )
            heartbeat_thread.start()
            logger.info("Started heartbeat thread")
            
            # Schedule thread
            schedule_thread = threading.Thread(
                target=self._schedule_loop, 
                daemon=True, 
                name="ScheduleThread"
            )
            schedule_thread.start()
            logger.info("Started schedule thread")
            
            # Media monitor thread
            media_thread = threading.Thread(
                target=self._media_monitor_loop, 
                daemon=True, 
                name="MediaMonitorThread"
            )
            media_thread.start()
            logger.info("Started media monitor thread")
            
            # Health check schedule
            schedule.every(5).minutes.do(self._system_health_check)
            schedule.every(1).hours.do(self._cleanup_old_files)
            
            logger.info("All background services started successfully")
            
        except Exception as e:
            logger.error(f"Error starting background services: {e}")
    
    def run(self):
        """Main device execution loop."""
        try:
            logger.info(f"Starting Catiline IoT Device: {self.device_id}")
            
            # Setup MQTT connection
            if not self.setup_mqtt():
                logger.error("Failed to setup MQTT connection")
                return False
            
            # Start background services
            self.start_background_services()
            
            # Wait for MQTT connection
            timeout = 10
            while not self.mqtt_connected and timeout > 0:
                time.sleep(1)
                timeout -= 1
            
            if not self.mqtt_connected:
                logger.error("MQTT connection timeout")
                return False
            
            # Send initial device registration
            self._send_device_registration()
            
            # Main loop
            logger.info("Device is running. Press Ctrl+C to stop.")
            try:
                while True:
                    time.sleep(1)
                    
            except KeyboardInterrupt:
                logger.info("Shutdown signal received")
                self._shutdown()
                
        except Exception as e:
            logger.error(f"Error in main run loop: {e}")
            self._set_error_led(True)
            return False
    
    def _send_device_registration(self):
        """Send device registration information to server."""
        try:
            registration_data = {
                "Action": "DeviceRegistration",
                "DeviceID": self.device_id,
                "DeviceName": self.device_name,
                "UniqueIdentity": self.unique_identity,
                "Capabilities": {
                    "VideoPlayback": True,
                    "ImageDisplay": True,
                    "AudioPlayback": True,
                    "ScheduledPlayback": True,
                    "RemoteControl": True
                },
                "Status": "Online",
                "Timestamp": datetime.now().isoformat()
            }
            
            self._send_response(registration_data)
            logger.info("Device registration sent")
            
        except Exception as e:
            logger.error(f"Error sending device registration: {e}")
    
    def _shutdown(self):
        """Graceful shutdown procedure."""
        try:
            logger.info("Initiating graceful shutdown...")
            
            # Send offline status
            if self.mqtt_connected:
                self._send_status_update("offline")
                time.sleep(1)  # Allow message to be sent
            
            # Stop media playback
            self._stop_media()
            
            # Clear schedules
            schedule.clear()
            
            # Disconnect MQTT
            if self.mqtt_client:
                self.mqtt_client.loop_stop()
                self.mqtt_client.disconnect()
            
            # Cleanup GPIO
            if GPIO:
                GPIO.cleanup()
            
            logger.info("Shutdown completed")
            
        except Exception as e:
            logger.error(f"Error during shutdown: {e}")


class DeviceConfigManager:
    """Manage device configuration and settings."""
    
    @staticmethod
    def create_default_config(config_file: str = "device_config.json"):
        """Create default configuration file."""
        default_config = {
            "device_name": "RaspberryPi_Display",
            "storage_path": "/home/pi/catiline_media",
            "max_storage_gb": 30,
            "mqtt_broker": "broker.hivemq.com",
            "mqtt_port": 1883,
            "mqtt_keepalive": 60,
            "status_led_pin": 18,
            "error_led_pin": 19,
            "auto_start_main": True,
            "log_level": "INFO",
            "heartbeat_interval": 30,
            "health_check_interval": 300
        }
        
        try:
            with open(config_file, 'w') as f:
                json.dump(default_config, f, indent=4)
            print(f"Default configuration created: {config_file}")
            return True
        except Exception as e:
            print(f"Error creating config file: {e}")
            return False


def main():
    """Main entry point for the device application."""
    import sys
    import argparse
    
    parser = argparse.ArgumentParser(description='Catiline IoT Device Client')
    parser.add_argument('--device-id', required=True, 
                       help='Unique device identifier')
    parser.add_argument('--config', default='device_config.json',
                       help='Configuration file path')
    parser.add_argument('--create-config', action='store_true',
                       help='Create default configuration file and exit')
    parser.add_argument('--test-mqtt', action='store_true',
                       help='Test MQTT connectivity and exit')
    parser.add_argument('--debug', action='store_true',
                       help='Enable debug logging')
    
    args = parser.parse_args()
    
    # Set debug logging if requested
    if args.debug:
        logging.getLogger().setLevel(logging.DEBUG)
    
    # Create default config if requested
    if args.create_config:
        DeviceConfigManager.create_default_config(args.config)
        return
    
    # Test MQTT if requested
    if args.test_mqtt:
        test_mqtt_connection(args.config)
        return
    
    # Create and run device
    try:
        device = CatilineIoTDevice(args.device_id, args.config)
        success = device.run()
        sys.exit(0 if success else 1)
        
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        sys.exit(1)


def test_mqtt_connection(config_file: str = "device_config.json"):
    """Test MQTT broker connectivity."""
    print("Testing MQTT connectivity...")
    
    try:
        # Load config
        try:
            with open(config_file, 'r') as f:
                config = json.load(f)
        except:
            config = {}
        
        broker = config.get('mqtt_broker', 'broker.hivemq.com')
        port = config.get('mqtt_port', 1883)
        
        # Test connection
        client = mqtt.Client(client_id=f"test_client_{int(time.time())}")
        
        def on_connect(client, userdata, flags, rc):
            if rc == 0:
                print(f"✓ Successfully connected to {broker}:{port}")
                client.publish("catiline/test", "connectivity_test", qos=1)
            else:
                print(f"✗ Connection failed with code {rc}")
        
        def on_message(client, userdata, msg):
            print(f"✓ Message received: {msg.topic} - {msg.payload.decode()}")
        
        client.on_connect = on_connect
        client.on_message = on_message
        
        # Subscribe to test topic
        client.subscribe("catiline/test", qos=1)
        
        print(f"Connecting to {broker}:{port}...")
        client.connect(broker, port, 60)
        
        # Run for a few seconds
        client.loop_start()
        time.sleep(5)
        client.loop_stop()
        client.disconnect()
        
        print("MQTT connectivity test completed")
        
    except Exception as e:
        print(f"✗ MQTT test failed: {e}")


class MediaPlayer:
    """Enhanced media player with advanced features."""
    
    def __init__(self, device_id: str):
        self.device_id = device_id
        self.vlc_instance = vlc.Instance([
            '--intf', 'dummy',
            '--extraintf', 'http',
            '--http-password', 'vlcremote',
            '--fullscreen',
            '--no-video-title-show',
            '--quiet'
        ])
        self.player = self.vlc_instance.media_player_new()
        self.playlist = []
        self.current_index = 0
        
    def play_file(self, file_path: str, loop: bool = True):
        """Play media file with optional looping."""
        try:
            if not os.path.exists(file_path):
                logger.error(f"Media file not found: {file_path}")
                return False
            
            media = self.vlc_instance.media_new(file_path)
            self.player.set_media(media)
            
            if loop:
                # Set repeat mode for looping
                media.add_option("input-repeat=-1")
            
            self.player.play()
            logger.info(f"Playing media: {file_path}")
            return True
            
        except Exception as e:
            logger.error(f"Error playing media: {e}")
            return False
    
    def stop(self):
        """Stop media playback."""
        try:
            self.player.stop()
            logger.info("Media playback stopped")
        except Exception as e:
            logger.error(f"Error stopping media: {e}")
    
    def set_volume(self, volume: int):
        """Set playback volume (0-100)."""
        try:
            self.player.audio_set_volume(max(0, min(100, volume)))
        except Exception as e:
            logger.error(f"Error setting volume: {e}")
    
    def get_playback_info(self) -> Dict[str, Any]:
        """Get current playback information."""
        try:
            return {
                "is_playing": self.player.is_playing(),
                "state": str(self.player.get_state()),
                "position": self.player.get_position(),
                "length": self.player.get_length(),
                "volume": self.player.audio_get_volume()
            }
        except Exception as e:
            logger.error(f"Error getting playback info: {e}")
            return {}


class SystemMonitor:
    """System monitoring and health checking."""
    
    @staticmethod
    def get_system_info() -> Dict[str, Any]:
        """Get comprehensive system information."""
        try:
            # Boot time and uptime
            boot_time = psutil.boot_time()
            uptime_seconds = time.time() - boot_time
            
            # CPU information
            cpu_percent = psutil.cpu_percent(interval=1)
            cpu_freq = psutil.cpu_freq()
            
            # Memory information
            memory = psutil.virtual_memory()
            swap = psutil.swap_memory()
            
            # Disk information
            disk_usage = psutil.disk_usage('/')
            
            # Network statistics
            net_io = psutil.net_io_counters()
            
            # Process count
            process_count = len(psutil.pids())
            
            # Load average
            load_avg = os.getloadavg() if hasattr(os, 'getloadavg') else (0, 0, 0)
            
            return {
                "uptime_seconds": int(uptime_seconds),
                "uptime_string": str(timedelta(seconds=int(uptime_seconds))),
                "cpu": {
                    "usage_percent": cpu_percent,
                    "frequency_mhz": cpu_freq.current if cpu_freq else 0,
                    "core_count": psutil.cpu_count(),
                    "load_average": list(load_avg)
                },
                "memory": {
                    "total_mb": round(memory.total / (1024**2)),
                    "used_mb": round(memory.used / (1024**2)),
                    "free_mb": round(memory.available / (1024**2)),
                    "usage_percent": memory.percent,
                    "swap_used_mb": round(swap.used / (1024**2)),
                    "swap_total_mb": round(swap.total / (1024**2))
                },
                "disk": {
                    "total_gb": round(disk_usage.total / (1024**3), 2),
                    "used_gb": round(disk_usage.used / (1024**3), 2),
                    "free_gb": round(disk_usage.free / (1024**3), 2),
                    "usage_percent": round((disk_usage.used / disk_usage.total) * 100, 1)
                },
                "network": {
                    "bytes_sent": net_io.bytes_sent,
                    "bytes_recv": net_io.bytes_recv,
                    "packets_sent": net_io.packets_sent,
                    "packets_recv": net_io.packets_recv
                },
                "processes": process_count,
                "timestamp": datetime.now().isoformat()
            }
            
        except Exception as e:
            logger.error(f"Error getting system info: {e}")
            return {"error": str(e)}


class WatchdogService:
    """Watchdog service for automatic recovery."""
    
    def __init__(self, device: CatilineIoTDevice):
        self.device = device
        self.running = True
        self.check_interval = 30  # seconds
        
    def start(self):
        """Start watchdog monitoring."""
        thread = threading.Thread(target=self._monitor_loop, daemon=True)
        thread.start()
        logger.info("Watchdog service started")
    
    def _monitor_loop(self):
        """Main watchdog monitoring loop."""
        while self.running:
            try:
                # Check MQTT connection
                if not self.device.mqtt_connected:
                    logger.warning("Watchdog: MQTT connection lost, attempting recovery")
                    self.device.setup_mqtt()
                
                # Check media playback health
                if self.device.is_playing:
                    state = self.device.media_player.get_state()
                    if state == vlc.State.Error:
                        logger.warning("Watchdog: Media playback error, attempting recovery")
                        if self.device.main_media:
                            self.device._play_media(self.device.main_media['file_path'])
                
                # Check system resources
                memory = psutil.virtual_memory()
                if memory.percent > 95:
                    logger.warning("Watchdog: Critical memory usage, triggering cleanup")
                    self.device._cleanup_old_files()
                
                time.sleep(self.check_interval)
                
            except Exception as e:
                logger.error(f"Watchdog error: {e}")
                time.sleep(5)
    
    def stop(self):
        """Stop watchdog service."""
        self.running = False


# Device startup script
if __name__ == "__main__":
    main()


# Installation script (save as install.sh)
"""
#!/bin/bash
# Catiline IoT Device Installation Script for Raspberry Pi

echo "Installing Catiline IoT Device Software..."

# Update system
sudo apt update && sudo apt upgrade -y

# Install required system packages
sudo apt install -y python3-pip python3-venv vlc python3-vlc

# Install Python packages
pip3 install paho-mqtt requests psutil schedule python-vlc RPi.GPIO

# Create application directory
sudo mkdir -p /opt/catiline
sudo chown pi:pi /opt/catiline

# Copy device script
cp catiline_device.py /opt/catiline/
cp device_config.json /opt/catiline/ 2>/dev/null || true

# Create systemd service
sudo tee /etc/systemd/system/catiline-device.service > /dev/null <<EOF
[Unit]
Description=Catiline IoT Device Service
After=network.target
Wants=network.target

[Service]
Type=simple
User=pi
WorkingDirectory=/opt/catiline
ExecStart=/usr/bin/python3 /opt/catiline/catiline_device.py --device-id DEVICE_001
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF

# Enable and start service
sudo systemctl daemon-reload
sudo systemctl enable catiline-device.service

echo "Installation completed!"
echo "Configure your device ID in /etc/systemd/system/catiline-device.service"
echo "Start the service with: sudo systemctl start catiline-device.service"
echo "Check logs with: journalctl -u catiline-device.service -f"
"""

# Configuration file template (save as device_config.json)
"""
{
    "device_name": "RaspberryPi_Display_001",
    "storage_path": "/home/pi/catiline_media",
    "max_storage_gb": 10,
    "mqtt_broker": "broker.hivemq.com",
    "mqtt_port": 1883,
    "mqtt_keepalive": 60,
    "status_led_pin": 18,
    "error_led_pin": 19,
    "auto_start_main": true,
    "log_level": "INFO",
    "heartbeat_interval": 30,
    "health_check_interval": 300,
    "volume_level": 80,
    "display_timeout": 0,
    "auto_cleanup_enabled": true,
    "max_download_retries": 3,
    "download_timeout": 300
}
"""